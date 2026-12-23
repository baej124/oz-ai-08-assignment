"""목적지 → 속도 명령 변환 (SPEC 6.2).

경로 계획 없이 목적지를 향해 직선으로 간다. 방향 차이가 크면 제자리에서 돈다.

실행:
    python -m sim.navigation --check
"""

from __future__ import annotations

import argparse
import math
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

import numpy as np

Pose = tuple[float, float, float]  # x, y, yaw
Command = tuple[float, float, float]  # vx, vy, wz


def wrap_angle(a: float) -> float:
    """각도를 [-pi, pi) 범위로 맞춘다."""
    return (a + math.pi) % (2 * math.pi) - math.pi


@dataclass(frozen=True)
class NavParams:
    """이동 제어기 설정 (SPEC 6.2)."""

    arrive_dist: float = 0.3
    turn_enter: float = math.radians(60)
    turn_exit: float = math.radians(30)
    vx_min: float = 0.4
    vx_max: float = 1.0
    slow_dist: float = 2.0
    k_yaw: float = 1.5
    wz_max: float = 0.5
    turn_wz: float = 0.5
    ax_max: float = 1.0  # m/s²
    aw_max: float = 2.0  # rad/s²


class Navigator:
    """목적지 하나를 향해 가는 속도 명령을 만든다.

    ``step``을 제어 주기마다 부르면 변화 제한이 적용된 명령을 돌려준다.
    목적지가 없거나 도착했으면 명령은 0으로 줄어든다.
    """

    def __init__(self, params: NavParams | None = None) -> None:
        """제어기를 만든다.

        Args:
            params: 설정. None이면 기본값.
        """
        self.p = params or NavParams()
        self.goal: tuple[float, float] | None = None
        self.arrived = False
        self._turning = False
        self._vx = 0.0
        self._wz = 0.0

    @property
    def command(self) -> Command:
        """마지막으로 낸 명령."""
        return (self._vx, 0.0, self._wz)

    def set_goal(self, x: float, y: float) -> None:
        """새 목적지를 정한다."""
        self.goal = (float(x), float(y))
        self.arrived = False
        self._turning = False

    def clear(self) -> None:
        """목적지를 지운다. 이후 명령은 0으로 줄어든다 (정지)."""
        self.goal = None
        self._turning = False

    def desired(self, pose: Pose) -> Command:
        """변화 제한 전의 목표 명령.

        Args:
            pose: 현재 위치와 방향 (x, y, yaw).

        Returns:
            (vx, 0, wz).
        """
        p = self.p
        if self.goal is None or self.arrived:
            return (0.0, 0.0, 0.0)
        dx, dy = self.goal[0] - pose[0], self.goal[1] - pose[1]
        dist = math.hypot(dx, dy)
        if dist < p.arrive_dist:
            self.arrived = True
            self._turning = False
            return (0.0, 0.0, 0.0)
        err = wrap_angle(math.atan2(dy, dx) - pose[2])
        if self._turning and abs(err) < p.turn_exit:
            self._turning = False
        elif not self._turning and abs(err) > p.turn_enter:
            self._turning = True
        if self._turning:
            return (0.0, 0.0, math.copysign(p.turn_wz, err))
        vx = min(p.vx_max, max(p.vx_min, p.vx_max * dist / p.slow_dist))
        wz = max(-p.wz_max, min(p.wz_max, p.k_yaw * err))
        return (vx, 0.0, wz)

    def step(self, pose: Pose, dt: float) -> Command:
        """제어 주기 한 번의 명령을 만든다.

        Args:
            pose: 현재 위치와 방향.
            dt: 제어 주기 (초).

        Returns:
            변화 제한을 적용한 (vx, 0, wz).
        """
        vx_d, _, wz_d = self.desired(pose)
        self._vx = _approach(self._vx, vx_d, self.p.ax_max * dt)
        self._wz = _approach(self._wz, wz_d, self.p.aw_max * dt)
        return self.command


def _approach(cur: float, target: float, max_delta: float) -> float:
    if abs(target - cur) <= max_delta:
        return target
    return cur + math.copysign(max_delta, target - cur)


@dataclass
class RouteFollower:
    """경유지를 차례로 가고, 도착할 때마다 정해진 시간만큼 멈춘다.

    ``rollout``의 제어기 콜백으로 쓴다: ``follower(t, pose) -> command``.

    Attributes:
        waypoints: 경유지 목록 [(x, y), ...].
        pauses: 경유지마다 도착 후 멈출 시간 (초). 짧으면 0으로 채운다.
        loop: 마지막 경유지 다음에 처음으로 돌아갈지 여부.
        stops: 관리자 정지처럼 강제로 멈출 구간 [(시작, 끝), ...] (초).
        reached: 도착 기록 [(경유지 번호, 시각), ...].
    """

    waypoints: list[tuple[float, float]]
    pauses: list[float] = field(default_factory=list)
    loop: bool = False
    stops: list[tuple[float, float]] = field(default_factory=list)
    params: NavParams | None = None
    reached: list[tuple[int, float]] = field(default_factory=list)

    def __post_init__(self) -> None:
        """내부 상태를 만든다."""
        self.nav = Navigator(self.params)
        self._index = 0
        self._pause_until: float | None = None
        self._done = not self.waypoints
        if self.waypoints:
            self.nav.set_goal(*self.waypoints[0])

    @property
    def done(self) -> bool:
        """모든 경유지에 도착했으면 True (loop가 아닐 때)."""
        return self._done

    def __call__(self, t: float, pose: Pose, dt: float) -> Command:
        """시각 ``t``의 속도 명령.

        Args:
            t: 시각 (초).
            pose: 현재 위치와 방향.
            dt: 제어 주기 (초).

        Returns:
            (vx, vy, wz).
        """
        if any(a <= t < b for a, b in self.stops):
            saved = self.nav.goal
            self.nav.clear()
            cmd = self.nav.step(pose, dt)
            self.nav.goal = saved
            return cmd
        if self._pause_until is not None and t >= self._pause_until:
            self._pause_until = None
            self._advance()
        if not self._done and self._pause_until is None and self.nav.goal is not None:
            self.nav.step(pose, 0.0)  # 도착 여부만 갱신
            if self.nav.arrived:
                self.reached.append((self._index, t))
                pause = self.pauses[self._index] if self._index < len(self.pauses) else 0.0
                self._pause_until = t + pause
        return self.nav.step(pose, dt)

    def _advance(self) -> None:
        self._index += 1
        if self._index >= len(self.waypoints):
            if not self.loop:
                self._done = True
                self.nav.clear()
                return
            self._index = 0
        self.nav.set_goal(*self.waypoints[self._index])


def square_route(side: float = 3.0) -> list[tuple[float, float]]:
    """원점에서 시작하는 정사각형 경로 (반시계 방향)."""
    return [(side, 0.0), (side, side), (0.0, side), (0.0, 0.0)]


def random_route(rng: np.random.Generator) -> tuple[list[tuple[float, float]], list[float]]:
    """학습 데이터 v2용 무작위 경로 (SPEC 6.5).

    원점(정면 = +x)에서 출발해 2~4개 경유지를 1.5~3 m 간격으로 둔다. 첫 경유지는
    정면 ±45° 안, 이후 방향 전환은 ±135° 안이다. 경유지마다 0~3초 멈춘다.

    Args:
        rng: 난수 생성기.

    Returns:
        (경유지 목록, 멈춤 시간 목록).
    """
    n = int(rng.integers(2, 5))
    x = y = 0.0
    heading = 0.0
    pts, pauses = [], []
    for i in range(n):
        r = float(rng.uniform(1.5, 3.0))
        limit = math.pi / 4 if i == 0 else 3 * math.pi / 4
        heading = wrap_angle(heading + float(rng.uniform(-limit, limit)))
        x, y = x + r * math.cos(heading), y + r * math.sin(heading)
        pts.append((round(x, 3), round(y, 3)))
        pauses.append(float(rng.uniform(0.0, 3.0)))
    return pts, pauses


# ---------------------------------------------------------------------------
# --check: 사각형 경로를 정상 20회 돌며 도착 순서, 정지, 낙상을 확인
# ---------------------------------------------------------------------------

CHECK_STOP = (6.0, 9.0)  # 이 구간에 정지 명령
CHECK_DURATION = 40.0


def _check_one(seed: int) -> dict:
    from sim.rollout import EpisodeConfig, Go1Sim

    follower = RouteFollower(square_route(3.0), stops=[CHECK_STOP])
    log = Go1Sim().run(EpisodeConfig(seed=seed, controller=follower, duration=CHECK_DURATION))
    a = log.arrays
    t = a["t"]
    # 정지 명령 1초 뒤부터 끝까지의 몸통 수평 속도 (참값)
    m = (t >= CHECK_STOP[0] + 1.0) & (t < CHECK_STOP[1])
    stop_speed = float(np.abs(a["linvel_true"][m, :2]).max()) if m.any() else math.nan
    order = [i for i, _ in follower.reached]
    return {
        "seed": seed,
        "fell": log.fell,
        "order_ok": order == [0, 1, 2, 3],
        "finish_t": follower.reached[-1][1] if len(follower.reached) == 4 else None,
        "stop_speed": stop_speed,
        "path_m": float(np.sum(np.hypot(*np.diff(a["pose"][:, :2], axis=0).T))),
    }


def run_check(runs: int, workers: int) -> int:
    """사각형 경로 확인을 실행하고 표로 출력한다.

    Returns:
        완료 조건을 모두 만족하면 0, 아니면 1.
    """
    t0 = time.perf_counter()
    with ProcessPoolExecutor(max_workers=workers) as ex:
        rows = list(ex.map(_check_one, range(runs)))
    print(
        f"\n한 변 3 m 사각형, {CHECK_STOP[0]:.0f}~{CHECK_STOP[1]:.0f}초 정지 명령, "
        f"정상 {runs}회 ({time.perf_counter() - t0:.1f}초)\n"
    )
    print("| 시드 | 넘어짐 | 4지점 순서대로 도착 | 완주 시각 | 정지 중 최대 속도 | 이동 거리 |")
    print("|---|---|---|---|---|---|")
    for r in rows:
        fin = f"{r['finish_t']:.1f}초" if r["finish_t"] is not None else "-"
        fell = "예" if r["fell"] else "아니오"
        order = "예" if r["order_ok"] else "아니오"
        print(
            f"| {r['seed']} | {fell} | {order} | {fin} "
            f"| {r['stop_speed']:.3f} m/s | {r['path_m']:.1f} m |"
        )
    ok_fall = sum(not r["fell"] for r in rows)
    ok_order = sum(r["order_ok"] for r in rows)
    ok_stop = sum(r["stop_speed"] < 0.1 for r in rows)
    checks = [
        (f"넘어지지 않음 {ok_fall}/{runs}", ok_fall == runs),
        (f"4지점 순서대로 도착 {ok_order}/{runs}", ok_order == runs),
        (f"정지 명령 1초 뒤 수평 속도 0.1 m/s 미만 {ok_stop}/{runs}", ok_stop == runs),
    ]
    print("\n완료 조건")
    for text, ok in checks:
        print(f"- [{'통과' if ok else '실패'}] {text}")
    return 0 if all(ok for _, ok in checks) else 1


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="이동 제어기 확인")
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args(argv)
    if args.check:
        return run_check(args.runs, args.workers)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
