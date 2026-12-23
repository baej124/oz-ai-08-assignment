"""fleet: 상태 전이, 명령 수락·거절, 배터리 자동 귀환, 시간 맞춤 (PLAN P5)."""

from __future__ import annotations

import threading

import pytest

from fleet.main import Fleet, build_robots, parse_tokens
from fleet.robot import Robot
from fleet.scenario import Scenario, load_scenario
from shared import messages as msg
from shared.paths import ROOT

SCENARIO = ROOT / "scenarios" / "warehouse.json"


@pytest.fixture(scope="module")
def scenario() -> Scenario:
    return load_scenario(SCENARIO)


def make_robot(scenario: Scenario, index: int = 0, **battery) -> Robot:
    spec = scenario.robots[index]
    if battery:
        spec = spec.model_copy(update=battery)
    return Robot(
        spec=spec,
        world=scenario.map,
        dock=scenario.dock(spec.dock_slot),
        fault=scenario.fault_for(spec.id),
        seed=index,
    )


def run(robot: Robot, seconds: float) -> list:
    out = []
    for _ in range(int(round(seconds / 0.02))):
        robot.step()
        out.extend(robot.drain())
    return out


def cmd(action: str, target=None, cid: str = "c1") -> msg.Command:
    return msg.Command(command_id=cid, action=action, target=target)


def test_scenario_valid(scenario: Scenario) -> None:
    assert len(scenario.robots) == 4
    assert len(scenario.map.docks) == 4
    assert {f.robot_id for f in scenario.faults} <= {r.id for r in scenario.robots}


def test_scenario_rejects_outside_patrol(scenario: Scenario) -> None:
    data = scenario.model_dump()
    data["robots"][0]["patrol"][0] = [50.0, 3.0]
    with pytest.raises(ValueError, match="지도 밖"):
        Scenario.model_validate(data)


def test_telemetry_every_five_frames(scenario: Scenario) -> None:
    r = make_robot(scenario)
    tels = [r.step() for _ in range(10)]
    got = [t for t in tels if t is not None]
    assert [t.seq for t in got] == [1, 2]
    t = got[0]
    assert len(t.samples.t) == 5 and len(t.samples.q[0]) == 12
    assert len(t.samples.contact[0]) == 4
    assert t.mode == "patrolling"
    parsed = msg.parse_device_message(msg.dump(t))
    assert isinstance(parsed, msg.Telemetry)


def test_patrol_moves_toward_first_waypoint(scenario: Scenario) -> None:
    r = make_robot(scenario)
    x0 = r.sim.pose()[0]
    run(r, 4.0)
    assert r.sim.pose()[0] > x0 + 1.0
    assert r.mode == "patrolling"


def test_stop_and_resume(scenario: Scenario) -> None:
    r = make_robot(scenario)
    run(r, 3.0)
    assert r.handle_command(cmd("stop")).status == "accepted"
    events = run(r, 2.5)
    assert r.mode == "stopped"
    assert any(isinstance(e, msg.ModeChanged) and e.to == "stopped" for e in events)
    assert abs(r.nav.command[0]) < 1e-9
    res = r.handle_command(cmd("resume", cid="c2"))
    assert res.status == "accepted" and r.mode == "patrolling"


def test_resume_rejected_while_patrolling(scenario: Scenario) -> None:
    r = make_robot(scenario)
    res = r.handle_command(cmd("resume"))
    assert res.status == "rejected" and res.reason == "invalid_state"


def test_goto_out_of_bounds_rejected(scenario: Scenario) -> None:
    r = make_robot(scenario)
    res = r.handle_command(cmd("goto", (30.0, 5.0)))
    assert res.status == "rejected" and res.reason == "out_of_bounds"
    res = r.handle_command(cmd("goto", None, cid="c2"))
    assert res.reason == "bad_target"


def test_goto_completes_then_idle(scenario: Scenario) -> None:
    r = make_robot(scenario)
    x, y, _ = r.sim.pose()
    assert r.handle_command(cmd("goto", (x + 2.0, y), cid="g1")).status == "accepted"
    assert r.mode == "moving"
    events = run(r, 8.0)
    assert r.mode == "idle"
    done = [e for e in events if isinstance(e, msg.CommandResult) and e.status == "completed"]
    assert [e.command_id for e in done] == ["g1"]


def test_battery_low_returns_to_dock_and_charges(scenario: Scenario) -> None:
    dock = scenario.dock(scenario.robots[1].dock_slot)
    from fleet.scenario import StartPose

    start = StartPose(x=dock.x + 1.5, y=dock.y, yaw=3.14159)
    spec = scenario.robots[1].model_copy(update={"battery": 9.0, "start": start})
    r = Robot(spec=spec, world=scenario.map, dock=dock, fault=scenario.fault_for(spec.id), seed=1)
    events = run(r, 0.2)
    assert r.mode == "returning"
    assert any(isinstance(e, msg.ModeChanged) and e.reason == "battery_low" for e in events)
    run(r, 6.0)
    assert r.mode == "charging"
    pct = r.battery.percent
    run(r, 1.0)
    assert r.battery.percent > pct
    r.battery.percent = 100.0
    run(r, 0.1)
    assert r.mode == "patrolling"


def test_charging_rejects_moves(scenario: Scenario) -> None:
    r = make_robot(scenario)
    r.mode = "charging"
    assert r.handle_command(cmd("goto", (5.0, 5.0))).reason == "charging"
    assert r.handle_command(cmd("return_to_dock")).reason == "charging"
    assert r.handle_command(cmd("stop")).status == "accepted"


def test_fallen_rejects_all_but_reset(scenario: Scenario) -> None:
    r = make_robot(scenario)
    r.mode = "fallen"
    for a in ("stop", "resume", "return_to_dock"):
        assert r.handle_command(cmd(a)).reason == "fallen"
    assert r.handle_command(cmd("reset")).status == "accepted"
    assert r.mode == "patrolling" and r.t == 0.0


def test_scenario_fault_injected_on_time(scenario: Scenario) -> None:
    spec = scenario.robots[2].model_copy()
    from sim.faults import FaultSpec

    fault = FaultSpec("motor_weak", 0.5, onset_t=0.5, joint="FL_calf")
    r = Robot(
        spec=spec, world=scenario.map, dock=scenario.dock(spec.dock_slot), fault=fault, seed=2
    )
    run(r, 1.0)
    assert r.fault_injected_t == pytest.approx(0.5)
    r.handle_command(cmd("reset"))
    assert r.fault_injected_t is None and not r.walker.injector.active


def test_realtime_pacing(scenario: Scenario) -> None:
    fleet = Fleet(build_robots(scenario))
    count = {"tel": 0}

    def sink(rid, m):
        if isinstance(m, msg.Telemetry):
            count["tel"] += 1

    import time

    t0 = time.perf_counter()
    fleet.run_realtime(sink, threading.Event(), seconds=1.0)
    wall = time.perf_counter() - t0
    assert 0.9 < wall < 1.3
    assert count["tel"] == 4 * 10
    assert all(abs(r.t - 1.0) < 1e-6 for r in fleet.robots.values())


def test_commands_through_fleet_inbox(scenario: Scenario) -> None:
    fleet = Fleet(build_robots(scenario))
    out = []
    fleet.submit("go1-b", cmd("stop", cid="s1"))
    fleet.tick(lambda rid, m: out.append((rid, m)))
    res = [m for rid, m in out if isinstance(m, msg.CommandResult)]
    assert res and res[0].command_id == "s1" and res[0].status == "accepted"
    assert fleet.robots["go1-b"].mode == "stopped"


def test_parse_tokens() -> None:
    assert parse_tokens("a:1, b:2") == {"a": "1", "b": "2"}
    with pytest.raises(ValueError):
        parse_tokens("a1")
