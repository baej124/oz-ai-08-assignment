"""로봇 1대: 동작 상태 기계, 이동 제어, 배터리, 고장 (SPEC 8.1, 8.3).

물리와 정책은 ``sim.rollout.Walker``를 그대로 쓴다. 학습 데이터와 같은 코드로 센서 값을
만들어야 서버의 AI 판정이 학습 때와 같은 입력을 받는다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from fleet.scenario import Dock, MapSpec, RobotSpec
from shared import channels as ch
from shared import messages as msg
from sim.battery import Battery, BatteryParams
from sim.faults import FaultSpec
from sim.navigation import Navigator
from sim.rollout import Go1Sim, Walker

#: 텔레메트리 한 번에 담는 제어 주기 수 (0.1초).
FRAMES_PER_TELEMETRY = 5
#: 순찰 경유지에 도착한 뒤 멈추는 시간 (초).
PATROL_PAUSE_S = 2.0
#: 숫자를 줄여 보내는 소수 자릿수.
DECIMALS = 4

_SAMPLE_KEYS = ("q", "dq", "tau", "q_target", "gyro", "gravity", "command")


@dataclass
class _Plan:
    """정지·충전 뒤 돌아갈 작업."""

    kind: str  # "patrol" | "goto" | "dock" | "none"
    target: tuple[float, float] | None = None


class Robot:
    """로봇 한 대. ``step``을 제어 주기(0.02초)마다 부른다."""

    def __init__(
        self,
        spec: RobotSpec,
        world: MapSpec,
        dock: Dock,
        fault: FaultSpec,
        seed: int,
        battery_params: BatteryParams | None = None,
        sim: Go1Sim | None = None,
    ) -> None:
        """로봇을 만들고 시작 위치에 놓는다.

        Args:
            spec: 시나리오의 로봇 설정.
            world: 지도.
            dock: 이 로봇의 충전소.
            fault: 정해진 시각에 넣을 고장 (없으면 정상).
            seed: 센서 노이즈 시드.
            battery_params: 배터리 설정.
            sim: 시뮬레이터. 고장이 모델을 바꾸므로 로봇마다 따로 둔다.
        """
        self.spec = spec
        self.world = world
        self.dock = dock
        self.fault = fault
        self.seed = seed
        self.battery_params = battery_params or BatteryParams()
        self.sim = sim or Go1Sim()
        self.outbox: list[msg.CommandResult | msg.ModeChanged | msg.Fallen] = []
        self.reset()

    @property
    def id(self) -> str:
        """로봇 id."""
        return self.spec.id

    # ----------------------------------------------------------------- 초기화

    def reset(self) -> None:
        """시작 위치, 배터리, 시각, 고장 예약을 처음으로 되돌린다."""
        if getattr(self, "walker", None) is not None:
            self.walker.injector.restore()
        s = self.spec
        self.sim.place(s.start.x, s.start.y, s.start.yaw)
        self.walker = Walker(self.sim, self.fault, np.random.default_rng(self.seed))
        self.battery = Battery(self.battery_params, percent=s.battery)
        self.nav = Navigator()
        self.t = 0.0
        self.seq = 0
        self.frame = 0
        self.mode: str = "patrolling"
        self.patrol_index = 0
        self._pause_until: float | None = None
        self._goto: tuple[float, float] | None = None
        self._resume_plan = _Plan("none")
        self._after_charge = _Plan("patrol")
        self._pending: str | None = None  # 도착하면 completed를 보낼 명령
        self._rows: list[dict] = []
        self._fallen_sent = False
        self.fault_injected_t: float | None = None
        self.nav.set_goal(*s.patrol[0])

    # ------------------------------------------------------------------ 상태

    def _set_mode(self, to: str, reason: str) -> None:
        if to == self.mode:
            return
        self.outbox.append(
            msg.ModeChanged(t=round(self.t, 2), from_=self.mode, to=to, reason=reason)
        )
        self.mode = to
        self._pause_until = None
        if to == "patrolling":
            self.nav.set_goal(*self.spec.patrol[self.patrol_index])
        elif to == "moving" and self._goto is not None:
            self.nav.set_goal(*self._goto)
        elif to == "returning":
            self.nav.set_goal(self.dock.x, self.dock.y)
        else:
            self.nav.clear()

    def _current_plan(self) -> _Plan:
        if self.mode == "patrolling":
            return _Plan("patrol")
        if self.mode == "moving":
            return _Plan("goto", self._goto)
        if self.mode in ("returning", "charging"):
            return _Plan("dock")
        return _Plan("none")

    def _start_plan(self, plan: _Plan, reason: str) -> None:
        if plan.kind == "goto" and plan.target is not None:
            self._goto = plan.target
            self._set_mode("moving", reason)
        elif plan.kind == "dock":
            self._set_mode("returning", reason)
        else:
            self._set_mode("patrolling", reason)

    def task(self) -> msg.Task:
        """현재 작업."""
        if self.mode == "patrolling":
            return msg.Task(kind="patrol", waypoint=self.patrol_index)
        if self.mode == "moving" and self._goto is not None:
            return msg.Task(kind="goto", target=self._goto)
        if self.mode in ("returning", "charging"):
            return msg.Task(kind="dock", target=(self.dock.x, self.dock.y))
        return msg.Task(kind="none")

    # ------------------------------------------------------------------ 명령

    def handle_command(self, cmd: msg.Command) -> msg.CommandResult:
        """명령을 처리하고 결과를 ``outbox``에도 넣는다 (SPEC 8.3).

        Args:
            cmd: 서버가 보낸 명령.

        Returns:
            ``accepted`` 또는 ``rejected``.
        """
        result = self._handle(cmd)
        self.outbox.append(result)
        return result

    def _handle(self, cmd: msg.Command) -> msg.CommandResult:
        def reject(reason: str) -> msg.CommandResult:
            return msg.CommandResult(command_id=cmd.command_id, status="rejected", reason=reason)

        ok = msg.CommandResult(command_id=cmd.command_id, status="accepted")
        a, mode = cmd.action, self.mode
        if a == "reset":
            self.reset()
            self.outbox.append(
                msg.ModeChanged(t=0.0, from_=self.mode, to=self.mode, reason="reset")
            )
            return ok
        if mode == "fallen":
            return reject("fallen")
        if a == "stop":
            if mode != "stopped":
                self._resume_plan = self._current_plan()
                self._pending = None
                self._set_mode("stopped", "command")
            return ok
        if a == "resume":
            if mode == "charging":
                return reject("charging")
            if mode not in ("stopped", "idle"):
                return reject("invalid_state")
            plan = self._resume_plan if mode == "stopped" else _Plan("patrol")
            self._resume_plan = _Plan("none")
            self._start_plan(plan, "command")
            return ok
        if mode == "charging":
            return reject("charging")
        if a == "return_to_dock":
            if mode != "returning":
                self._after_charge = self._current_plan()
                if self._after_charge.kind in ("dock", "none"):
                    self._after_charge = _Plan("none")
                self._set_mode("returning", "command")
            self._pending = cmd.command_id
            return ok
        if a == "goto":
            if cmd.target is None:
                return reject("bad_target")
            x, y = cmd.target
            if not (math.isfinite(x) and math.isfinite(y)):
                return reject("bad_target")
            if not self.world.contains(x, y):
                return reject("out_of_bounds")
            self._goto = (float(x), float(y))
            self.nav.set_goal(*self._goto)
            self._set_mode("moving", "command")
            self._pending = cmd.command_id
            return ok
        return reject("invalid_state")

    def _complete_pending(self) -> None:
        if self._pending is not None:
            self.outbox.append(msg.CommandResult(command_id=self._pending, status="completed"))
            self._pending = None

    # ------------------------------------------------------------------ 주기

    def _update_mode(self) -> None:
        pose = self.sim.pose()
        if self.mode != "fallen" and self.sim.is_fallen():
            self._pending = None
            self._set_mode("fallen", "fallen")
            if not self._fallen_sent:
                self.outbox.append(msg.Fallen(t=round(self.t, 2)))
                self._fallen_sent = True
            return
        b = self.battery
        if b.empty and self.mode not in ("charging", "fallen", "stopped"):
            self._resume_plan = _Plan("dock")
            self._set_mode("stopped", "battery_empty")
            return
        if b.needs_return and self.mode in ("patrolling", "moving", "idle"):
            self._after_charge = self._current_plan()
            if self._after_charge.kind == "none":
                self._after_charge = _Plan("patrol")
            self._set_mode("returning", "battery_low")

        self.nav.step(pose, 0.0)  # 도착 여부만 갱신
        if self.mode == "patrolling":
            if self._pause_until is None and self.nav.arrived:
                self._pause_until = self.t + PATROL_PAUSE_S
            if self._pause_until is not None and self.t >= self._pause_until:
                self._pause_until = None
                self.patrol_index = (self.patrol_index + 1) % len(self.spec.patrol)
                self.nav.set_goal(*self.spec.patrol[self.patrol_index])
        elif self.mode == "moving" and self.nav.arrived:
            self._complete_pending()
            self._set_mode("idle", "arrived")
        elif self.mode == "returning" and self.nav.arrived:
            self._complete_pending()
            self._set_mode("charging", "arrived")
        elif self.mode == "charging" and b.percent >= 100.0:
            plan, self._after_charge = self._after_charge, _Plan("patrol")
            if plan.kind == "none":
                self._set_mode("idle", "charged")
            else:
                self._start_plan(plan, "charged")

    def step(self) -> msg.Telemetry | None:
        """제어 주기 하나를 진행한다.

        Returns:
            5주기마다 텔레메트리, 그 외에는 None.
        """
        if self.walker.inject(self.t):
            self.fault_injected_t = self.t
        self._update_mode()
        if self.mode == "fallen":
            cmd = np.zeros(3)
        else:
            cmd = np.asarray(self.nav.step(self.sim.pose(), ch.CTRL_DT), dtype=np.float64)
        row = self.walker.observe(self.t, cmd)
        self.walker.advance()
        self.battery.update(float(row["mech_power"]), ch.CTRL_DT, charging=self.mode == "charging")
        self._rows.append(row)
        self.t = round(self.t + ch.CTRL_DT, 6)
        self.frame += 1
        if len(self._rows) < FRAMES_PER_TELEMETRY:
            return None
        rows, self._rows = self._rows, []
        return self._telemetry(rows)

    def _telemetry(self, rows: list[dict]) -> msg.Telemetry:
        last = rows[-1]
        x, y, yaw = last["pose"]

        def arr(key: str) -> list[list[float]]:
            return np.round(np.stack([r[key] for r in rows]), DECIMALS).tolist()

        samples = msg.Samples(
            t=[round(float(r["t"]), 2) for r in rows],
            contact=[[int(v) for v in ch.to_display_order(r["contact"], True)] for r in rows],
            **{k: arr(k) for k in _SAMPLE_KEYS},
        )
        left = self.battery.time_left_s()
        self.seq += 1
        return msg.Telemetry(
            seq=self.seq,
            t=round(float(last["t"]), 2),
            pose=msg.Pose(x=round(x, 3), y=round(y, 3), yaw=round(yaw, 3)),
            velocity=msg.Velocity(
                vx=round(float(last["linvel_true"][0]), 3),
                wz=round(float(last["gyro_true"][2]), 3),
            ),
            mode=self.mode,
            task=self.task(),
            battery=msg.BatteryInfo(
                percent=round(self.battery.percent, 2),
                power_w=round(self.battery.power_w, 1),
                time_left_s=None
                if self.mode == "charging" or not math.isfinite(left)
                else round(left, 1),
            ),
            samples=samples,
        )

    def drain(self) -> list[msg.CommandResult | msg.ModeChanged | msg.Fallen]:
        """쌓인 이벤트 메시지를 꺼낸다."""
        out, self.outbox = self.outbox, []
        return out
