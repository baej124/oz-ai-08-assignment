"""이동 제어기 테스트 (SPEC 6.2)."""

import math

import numpy as np
import pytest

from sim.navigation import Navigator, NavParams, RouteFollower, random_route, wrap_angle

DT = 0.02


def run_kinematic(nav_or_follower, pose=(0.0, 0.0, 0.0), seconds=30.0, follower=False):
    """명령을 그대로 따르는 이상적인 로봇으로 적분한다 (정책 없이 제어기만 확인)."""
    x, y, yaw = pose
    cmds = []
    for k in range(int(seconds / DT)):
        t = k * DT
        if follower:
            vx, _, wz = nav_or_follower(t, (x, y, yaw), DT)
        else:
            vx, _, wz = nav_or_follower.step((x, y, yaw), DT)
        cmds.append((vx, wz))
        x += vx * math.cos(yaw) * DT
        y += vx * math.sin(yaw) * DT
        yaw = wrap_angle(yaw + wz * DT)
    return (x, y, yaw), np.array(cmds)


def test_wrap_angle():
    assert wrap_angle(3 * math.pi) == pytest.approx(-math.pi)
    assert wrap_angle(-0.5) == pytest.approx(-0.5)


def test_arrives_at_goal_ahead():
    nav = Navigator()
    nav.set_goal(5.0, 0.0)
    (x, y, _), cmds = run_kinematic(nav, seconds=15)
    assert nav.arrived
    assert math.hypot(x - 5.0, y) < 0.45  # 도착 0.3 m + 감속 거리
    assert cmds[-1, 0] == pytest.approx(0.0)


def test_turns_in_place_when_goal_behind():
    nav = Navigator()
    nav.set_goal(-3.0, 0.0)
    vx, _, wz = nav.desired((0.0, 0.0, 0.0))
    assert vx == 0.0 and abs(wz) == pytest.approx(0.5)
    (x, y, _), _ = run_kinematic(nav, seconds=20)
    assert nav.arrived and math.hypot(x + 3.0, y) < 0.45


def test_turn_hysteresis():
    nav = Navigator()
    nav.set_goal(10.0, 0.0)
    nav._turning = True
    # 45°는 들어갈 때(60°)와 나올 때(30°) 기준 사이라 계속 돈다
    assert nav.desired((0.0, 0.0, math.radians(45)))[0] == 0.0
    assert nav.desired((0.0, 0.0, math.radians(20)))[0] > 0.0


def test_command_ranges_and_rate_limit():
    p = NavParams()
    nav = Navigator(p)
    nav.set_goal(8.0, 6.0)
    _, cmds = run_kinematic(nav, seconds=20)
    vx, wz = cmds[:, 0], cmds[:, 1]
    assert vx.max() <= p.vx_max + 1e-9 and vx.min() >= 0.0
    assert np.abs(wz).max() <= p.wz_max + 1e-9
    assert np.abs(np.diff(vx)).max() <= p.ax_max * DT + 1e-9
    assert np.abs(np.diff(wz)).max() <= p.aw_max * DT + 1e-9
    # 걸을 때의 목표 속도는 0.4 미만으로 내려가지 않는다 (작은 명령에 정책 반응이 약함)
    nav2 = Navigator(p)
    nav2.set_goal(0.5, 0.0)
    assert nav2.desired((0.0, 0.0, 0.0))[0] == pytest.approx(p.vx_min)


def test_clear_stops():
    nav = Navigator()
    nav.set_goal(10.0, 0.0)
    run_kinematic(nav, seconds=3)
    nav.clear()
    _, cmds = run_kinematic(nav, seconds=2)
    assert cmds[-1].tolist() == [0.0, 0.0]


def test_route_follower_order_pauses_and_stops():
    route = [(3.0, 0.0), (3.0, 3.0), (0.0, 3.0)]
    f = RouteFollower(route, pauses=[2.0, 0.0, 0.0], stops=[(1.0, 2.5)])
    _, cmds = run_kinematic(f, seconds=60, follower=True)
    assert [i for i, _ in f.reached] == [0, 1, 2]
    assert f.done
    # 감속 제한(1 m/s²) 때문에 서는 데 최대 1초. 정지 구간 끝 무렵에는 명령이 0
    k = int(2.4 / DT)
    assert cmds[k].tolist() == [0.0, 0.0]
    # 첫 도착 후 2초 멈춤: 도착 1초 뒤 명령 0
    t0 = f.reached[0][1]
    assert cmds[int((t0 + 1.0) / DT)].tolist() == [0.0, 0.0]
    assert f.reached[1][1] - t0 > 2.0


def test_route_loop():
    f = RouteFollower([(2.0, 0.0), (0.0, 0.0)], loop=True)
    run_kinematic(f, seconds=60, follower=True)
    assert len(f.reached) > 2 and not f.done


def test_random_route_spec_ranges():
    rng = np.random.default_rng(0)
    for _ in range(100):
        pts, pauses = random_route(rng)
        assert 2 <= len(pts) <= 4 and len(pauses) == len(pts)
        prev = (0.0, 0.0)
        for p in pts:
            assert 1.5 - 1e-3 <= math.dist(prev, p) <= 3.0 + 1e-3
            prev = p
        # 첫 경유지는 정면 ±45° 안
        assert abs(math.atan2(pts[0][1], pts[0][0])) <= math.pi / 4 + 1e-3
        assert all(0.0 <= s <= 3.0 for s in pauses)


def test_policy_follows_route():
    pytest.importorskip("mujoco")
    from sim.rollout import EpisodeConfig, Go1Sim

    f = RouteFollower([(2.0, 0.0), (2.0, 2.0)], stops=[(9.0, 11.0)])
    log = Go1Sim().run(EpisodeConfig(seed=0, controller=f, duration=14.0))
    assert not log.fell
    assert [i for i, _ in f.reached][:2] == [0, 1]
    a = log.arrays
    m = (a["t"] >= 10.0) & (a["t"] < 11.0)
    if f.reached[-1][1] > 9.0:  # 정지 구간에 아직 이동 중이었다면
        assert np.abs(a["linvel_true"][m, :2]).max() < 0.1
    assert a["pose"].shape == (log.n_frames, 3)
