"""로봇 4대를 실시간으로 돌리고 장치 WebSocket으로 API와 통신한다 (SPEC 5, 9.3).

물리는 별도 스레드에서 50 Hz로 돈다 (Windows의 asyncio 타이머는 해상도가 거칠다).
네트워크는 asyncio로 처리하며, 로봇마다 연결 하나를 두고 끊기면 1, 2, 4, 8초 간격으로
다시 연결한다.

실행:
    python -m fleet.main --scenario scenarios/warehouse.json --dry-run --seconds 120
    python -m fleet.main --scenario scenarios/warehouse.json --api ws://localhost:8000
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import queue
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from fleet.robot import Robot
from fleet.scenario import Scenario, load_scenario
from shared import channels as ch
from shared import messages as msg
from sim.battery import BatteryParams

log = logging.getLogger("fleet")

#: 이만큼 뒤처지면 따라잡지 않고 시계를 다시 맞춘다 (초).
MAX_LAG_S = 0.25
RECONNECT_DELAYS = (1, 2, 4, 8)
OUT_QUEUE_MAX = 100

Outgoing = msg.Telemetry | msg.CommandResult | msg.ModeChanged | msg.Fallen
Sink = Callable[[str, Outgoing], None]


def build_robots(scenario: Scenario, battery_speedup: float = 5.0) -> list[Robot]:
    """시나리오로 로봇들을 만든다."""
    params = BatteryParams(speedup=battery_speedup)
    return [
        Robot(
            spec=r,
            world=scenario.map,
            dock=scenario.dock(r.dock_slot),
            fault=scenario.fault_for(r.id),
            seed=scenario.seed * 100 + i,
            battery_params=params,
        )
        for i, r in enumerate(scenario.robots)
    ]


class Fleet:
    """로봇 여러 대를 같은 시계로 진행한다."""

    def __init__(self, robots: list[Robot]) -> None:
        """로봇 목록으로 만든다."""
        self.robots = {r.id: r for r in robots}
        self.inbox: queue.SimpleQueue[tuple[str, msg.Command]] = queue.SimpleQueue()
        self.tick_latency_ms: list[float] = []
        self.tick_compute_ms: list[float] = []
        self.resyncs = 0

    def submit(self, robot_id: str, cmd: msg.Command) -> None:
        """다른 스레드에서 명령을 넣는다. 다음 주기에 처리한다."""
        self.inbox.put((robot_id, cmd))

    def tick(self, sink: Sink) -> None:
        """모든 로봇을 한 제어 주기 진행하고 나갈 메시지를 ``sink``로 넘긴다."""
        while True:
            try:
                rid, cmd = self.inbox.get_nowait()
            except queue.Empty:
                break
            robot = self.robots.get(rid)
            if robot is not None:
                robot.handle_command(cmd)
        for robot in self.robots.values():
            tel = robot.step()
            for m in robot.drain():
                sink(robot.id, m)
            if tel is not None:
                sink(robot.id, tel)

    def run_realtime(self, sink: Sink, stop: threading.Event, seconds: float | None) -> None:
        """실제 시각에 맞춰 ``tick``을 반복한다.

        주기마다 (정해진 시각 → 계산 끝) 지연을 기록한다. 많이 뒤처지면 시계를 다시
        맞추고 ``resyncs``를 늘린다.
        """
        dt = ch.CTRL_DT
        start = time.perf_counter()
        k = 0
        while not stop.is_set():
            if seconds is not None and k * dt >= seconds:
                break
            due = start + k * dt
            now = time.perf_counter()
            if due - now > 0:
                time.sleep(due - now)
            t0 = time.perf_counter()
            self.tick(sink)
            t1 = time.perf_counter()
            self.tick_compute_ms.append((t1 - t0) * 1000)
            self.tick_latency_ms.append((t1 - due) * 1000)
            k += 1
            if t1 - (start + k * dt) > MAX_LAG_S:
                self.resyncs += 1
                start = t1 - k * dt

    def latency_report(self) -> dict[str, float]:
        """제어 주기 지연 통계 (ms)."""
        lat = np.asarray(self.tick_latency_ms or [0.0])
        comp = np.asarray(self.tick_compute_ms or [0.0])
        return {
            "ticks": len(self.tick_latency_ms),
            "latency_p50_ms": float(np.percentile(lat, 50)),
            "latency_p95_ms": float(np.percentile(lat, 95)),
            "latency_max_ms": float(lat.max()),
            "compute_p95_ms": float(np.percentile(comp, 95)),
            "resyncs": self.resyncs,
        }


def parse_tokens(raw: str) -> dict[str, str]:
    """``DEVICE_TOKENS`` (``id:token,id:token``)을 사전으로 바꾼다."""
    out: dict[str, str] = {}
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        rid, sep, token = part.partition(":")
        if not sep or not token:
            raise ValueError("DEVICE_TOKENS 형식은 id:token,id:token 이다")
        out[rid.strip()] = token.strip()
    return out


# ---------------------------------------------------------------------------
# dry-run: 서버 없이 실행
# ---------------------------------------------------------------------------


def dry_run(fleet: Fleet, seconds: float, record: Path | None) -> dict:
    """서버 없이 실시간으로 돌리며 10초마다 상태를 출력한다."""
    events: list[str] = []
    rec = record.open("w", encoding="utf-8") if record else None
    last_print = [0.0]

    def sink(rid: str, m: Outgoing) -> None:
        if rec is not None:
            rec.write(json.dumps({"robot_id": rid, **json.loads(msg.dump(m))}) + "\n")
        if isinstance(m, msg.ModeChanged):
            events.append(f"t={m.t:6.2f} {rid} {m.from_} → {m.to} ({m.reason})")
        elif isinstance(m, msg.Fallen):
            events.append(f"t={m.t:6.2f} {rid} 넘어짐")
        elif isinstance(m, msg.Telemetry) and rid == next(iter(fleet.robots)):
            if m.t - last_print[0] >= 10.0 - 1e-6:
                last_print[0] = m.t
                print_status(fleet)

    stop = threading.Event()
    injected: dict[str, float] = {}
    try:
        fleet.run_realtime(sink, stop, seconds)
    finally:
        if rec is not None:
            rec.close()
    for r in fleet.robots.values():
        if r.fault_injected_t is not None:
            injected[r.id] = r.fault_injected_t
    print("\n상태 변화")
    for e in events:
        print("  " + e)
    print("\n고장 주입")
    for r in fleet.robots.values():
        if r.fault.is_fault:
            got = injected.get(r.id)
            got_s = "주입 안 됨" if got is None else f"t={got:.2f}s"
            print(f"  {r.id} {r.fault.kind} 예정 {r.fault.onset_t:.2f}s → {got_s}")
    rep = fleet.latency_report()
    print("\n제어 주기 지연")
    for k, v in rep.items():
        print(f"  {k}: {v:.2f}" if isinstance(v, float) else f"  {k}: {v}")
    return {"latency": rep, "injected": injected, "events": events}


def print_status(fleet: Fleet) -> None:
    """로봇별 위치·상태·배터리를 한 줄씩 출력한다."""
    for r in fleet.robots.values():
        x, y, yaw = r.sim.pose()
        print(
            f"t={r.t:6.1f} {r.id} ({x:5.1f}, {y:5.1f}) {r.mode:<10} "
            f"배터리 {r.battery.percent:5.1f}% 경유지 {r.patrol_index}"
        )
    print()


# ---------------------------------------------------------------------------
# 서버 연결
# ---------------------------------------------------------------------------


async def device_link(
    api: str,
    robot_id: str,
    token: str,
    out: asyncio.Queue[str],
    fleet: Fleet,
    stop: asyncio.Event,
) -> None:
    """로봇 하나의 장치 WebSocket. 끊기면 다시 연결한다."""
    import websockets

    url = f"{api.rstrip('/')}/ws/device/{robot_id}"
    attempt = 0
    while not stop.is_set():
        try:
            async with websockets.connect(
                url,
                additional_headers={"Authorization": f"Bearer {token}"},
                max_size=2**20,
                open_timeout=5,
            ) as ws:
                log.info("%s 연결됨", robot_id)
                attempt = 0
                while not out.empty():  # 끊긴 동안 쌓인 오래된 메시지는 버린다
                    out.get_nowait()

                async def send_loop(ws=ws) -> None:
                    while True:
                        await ws.send(await out.get())

                async def recv_loop(ws=ws) -> None:
                    async for raw in ws:
                        try:
                            data = json.loads(raw)
                            if data.get("type") == "command":
                                fleet.submit(robot_id, msg.Command.model_validate(data))
                        except (ValueError, TypeError) as e:
                            log.warning("%s 잘못된 메시지: %s", robot_id, e)

                tasks = [asyncio.create_task(send_loop()), asyncio.create_task(recv_loop())]
                stopper = asyncio.create_task(stop.wait())
                done, pending = await asyncio.wait(
                    [*tasks, stopper], return_when=asyncio.FIRST_COMPLETED
                )
                for t in pending:
                    t.cancel()
                for t in done:
                    if t is not stopper and t.exception() is not None:
                        raise t.exception()  # type: ignore[misc]
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001 - 어떤 이유로 끊겨도 다시 연결한다
            delay = RECONNECT_DELAYS[min(attempt, len(RECONNECT_DELAYS) - 1)]
            attempt += 1
            log.warning("%s 연결 끊김 (%s), %d초 뒤 다시 연결", robot_id, type(e).__name__, delay)
            try:
                await asyncio.wait_for(stop.wait(), timeout=delay)
            except TimeoutError:
                pass


async def online(fleet: Fleet, api: str, tokens: dict[str, str], seconds: float | None) -> dict:
    """API에 연결해 실행한다."""
    loop = asyncio.get_running_loop()
    queues: dict[str, asyncio.Queue[str]] = {
        rid: asyncio.Queue(maxsize=OUT_QUEUE_MAX) for rid in fleet.robots
    }

    def push(rid: str, text: str) -> None:
        q = queues[rid]
        if q.full():
            q.get_nowait()
        q.put_nowait(text)

    def sink(rid: str, m: Outgoing) -> None:
        loop.call_soon_threadsafe(push, rid, msg.dump(m))

    missing = [rid for rid in fleet.robots if rid not in tokens]
    if missing:
        raise SystemExit(f"DEVICE_TOKENS에 토큰이 없다: {', '.join(missing)}")
    stop_async = asyncio.Event()
    stop_thread = threading.Event()
    links = [
        asyncio.create_task(device_link(api, rid, tokens[rid], queues[rid], fleet, stop_async))
        for rid in fleet.robots
    ]
    try:
        await asyncio.to_thread(fleet.run_realtime, sink, stop_thread, seconds)
    finally:
        stop_thread.set()
        stop_async.set()
        await asyncio.gather(*links, return_exceptions=True)
    return {"latency": fleet.latency_report()}


def main(argv: list[str] | None = None) -> int:
    """명령줄 진입점."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--scenario", default=os.environ.get("SCENARIO", "scenarios/warehouse.json"))
    ap.add_argument("--api", default=os.environ.get("API_WS_URL", "ws://localhost:8000"))
    ap.add_argument("--dry-run", action="store_true", help="서버 없이 실행")
    ap.add_argument("--seconds", type=float, default=None, help="실행 시간 (없으면 계속)")
    ap.add_argument("--no-faults", action="store_true", help="시나리오 고장을 빼고 실행")
    ap.add_argument("--record", type=Path, default=None, help="dry-run 메시지를 JSONL로 저장")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")

    scenario = load_scenario(args.scenario)
    if args.no_faults:
        scenario = scenario.without_faults()
    speedup = float(os.environ.get("BATTERY_SPEEDUP", "5"))
    fleet = Fleet(build_robots(scenario, speedup))
    log.info("로봇 %d대, 배터리 배속 %.1f", len(fleet.robots), speedup)

    if args.dry_run:
        dry_run(fleet, args.seconds or 120.0, args.record)
        return 0
    tokens = parse_tokens(os.environ.get("DEVICE_TOKENS", ""))
    try:
        rep = asyncio.run(online(fleet, args.api, tokens, args.seconds))
    except KeyboardInterrupt:
        return 0
    log.info("종료: %s", rep["latency"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
