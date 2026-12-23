"""관제 상태의 중심: 로봇 연결, 추론, 판정, 명령, 로그, 대시보드 전송 (SPEC 8, 9).

모든 메서드는 서버의 asyncio 루프 한 곳에서 불린다. DB는 SQLite에 동기로 쓴다
(로봇 4대, 1초에 몇 번 정도라 충분하다).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import ValidationError
from sqlmodel import Session, delete, select

from api import db
from api.auth import Principal
from api.services import wording
from api.services.inference import FrameBuffer, Monitor
from api.services.judge import BATTERY_LOW_PCT, Event, Judge, pick_alert
from fleet.scenario import RobotSpec, Scenario
from shared import messages as msg

log = logging.getLogger("api.hub")

TRAIL_MAX_S = 600.0
TRAIL_STEP_S = 0.2
TELEMETRY_SAVE_S = 1.0
TELEMETRY_KEEP = timedelta(hours=24)
CLIENT_QUEUE_MAX = 300


def iso(dt: datetime | None) -> str | None:
    """ISO 8601 (UTC)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat(timespec="milliseconds")


def log_json(row: db.Log) -> dict:
    """로그 한 줄을 JSON으로."""
    return {
        "id": row.id,
        "robot_id": row.robot_id,
        "kind": row.kind,
        "level": row.level,
        "message": row.message,
        "data": json.loads(row.data_json) if row.data_json else None,
        "created_at": iso(row.created_at),
    }


def command_json(row: db.Command, username: str | None = None) -> dict:
    """명령 한 건을 JSON으로."""
    return {
        "id": row.id,
        "robot_id": row.robot_id,
        "user_id": row.user_id,
        "username": username,
        "action": row.action,
        "target": json.loads(row.target_json) if row.target_json else None,
        "status": row.status,
        "reason": row.reason,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def anomaly_json(row: db.Anomaly) -> dict:
    """이상 이벤트 한 건을 JSON으로."""
    return {
        "id": row.id,
        "robot_id": row.robot_id,
        "opened_at": iso(row.opened_at),
        "closed_at": iso(row.closed_at),
        "peak_anomaly": row.peak_anomaly,
        "peak_fall_prob": row.peak_fall_prob,
        "fault_class": row.fault_class,
        "fault_confidence": row.fault_confidence,
        "suspect_joint": row.suspect_joint,
        "evidence": json.loads(row.evidence_json) if row.evidence_json else None,
        "fell": row.fell,
    }


@dataclass
class RobotState:
    """로봇 한 대의 서버 쪽 상태."""

    spec: RobotSpec
    judge: Judge
    buffer: FrameBuffer = field(default_factory=FrameBuffer)
    ws: Any = None  # 장치 WebSocket
    last_seen: float | None = None  # time.monotonic()
    telemetry: msg.Telemetry | None = None
    received_ms: float = 0.0  # 텔레메트리를 받은 시각 (epoch ms)
    new_data: bool = False
    offline: bool = True
    ai: dict | None = None
    trail: deque = field(default_factory=lambda: deque(maxlen=int(TRAIL_MAX_S / TRAIL_STEP_S)))
    last_trail_wall: float = 0.0
    last_saved_t: float = -1e9
    battery_low: bool = False
    event_db_id: int | None = None

    @property
    def name(self) -> str:
        """화면 이름 (A호)."""
        return self.spec.name

    @property
    def letter(self) -> str:
        """지도에 적는 글자 (A)."""
        return self.spec.name[:1]


@dataclass(eq=False)
class Client:
    """대시보드 연결 하나."""

    principal: Principal
    queue: asyncio.Queue
    subscribed: str | None = None


@dataclass
class Pending:
    """응답을 기다리는 명령."""

    robot_id: str
    action: str
    target: tuple[float, float] | None
    username: str
    timer: asyncio.TimerHandle | None = None


class HubError(Exception):
    """API 오류로 바꿔 보낼 예외."""

    def __init__(self, status: int, code: str, message: str) -> None:
        """상태 코드, 오류 코드, 사람이 읽을 문장."""
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class Hub:
    """관제 상태."""

    def __init__(
        self,
        scenario: Scenario,
        engine,
        monitor: Monitor | None,
        command_timeout_s: float = 3.0,
        offline_after_s: float = 2.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        """시나리오, DB 엔진, 모델로 만든다. 모델이 없으면 AI 판정 없이 동작한다."""
        self.scenario = scenario
        self.engine = engine
        self.monitor = monitor
        self.command_timeout_s = command_timeout_s
        self.offline_after_s = offline_after_s
        self.clock = clock
        thr = monitor.thresholds if monitor else {"anomaly": float("inf"), "fall": float("inf")}
        self.thresholds = thr
        self.robots: dict[str, RobotState] = {
            r.id: RobotState(
                spec=r,
                judge=Judge(
                    thr["anomaly"],
                    thr["fall"],
                    int(thr.get("anomaly_consecutive", 3)),
                    int(thr.get("fall_consecutive", 2)),
                ),
            )
            for r in scenario.robots
        }
        self.clients: set[Client] = set()
        self.pending: dict[str, Pending] = {}
        self.infer_ms: deque[float] = deque(maxlen=3000)
        self._tasks: list[asyncio.Task] = []
        with Session(engine) as s:
            for r in scenario.robots:
                if s.get(db.Robot, r.id) is None:
                    s.add(db.Robot(id=r.id, name=r.name, dock_slot=r.dock_slot))
            s.commit()

    # ------------------------------------------------------------- 생명 주기

    def start(self) -> None:
        """주기 작업을 시작한다."""
        loop = asyncio.get_running_loop()
        self._tasks = [
            loop.create_task(self._every(0.1, self.infer_tick)),
            loop.create_task(self._every(0.2, self.fleet_tick)),
            loop.create_task(self._every(0.5, self.watchdog_tick)),
            loop.create_task(self._every(600.0, self.retention_tick)),
        ]
        self.add_log(None, "system", "info", "서버를 시작했습니다")

    async def stop(self) -> None:
        """주기 작업을 멈춘다."""
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        for p in self.pending.values():
            if p.timer:
                p.timer.cancel()

    async def _every(self, period: float, fn: Callable[[], None]) -> None:
        nxt = time.perf_counter()
        while True:
            nxt += period
            try:
                fn()
            except Exception:  # noqa: BLE001 - 주기 작업 하나가 실패해도 서버는 계속 돈다
                log.exception("주기 작업 %s 실패", fn.__name__)
            await asyncio.sleep(max(0.0, nxt - time.perf_counter()))

    # ------------------------------------------------------------------ 로그

    def add_log(
        self,
        robot_id: str | None,
        kind: str,
        level: str,
        message: str,
        data: dict | None = None,
    ) -> dict:
        """로그를 저장하고 화면에 보낸다."""
        with Session(self.engine) as s:
            row = db.Log(
                robot_id=robot_id,
                kind=kind,
                level=level,
                message=message,
                data_json=json.dumps(data, ensure_ascii=False) if data else None,
            )
            s.add(row)
            s.commit()
            s.refresh(row)
            out = log_json(row)
        self.broadcast({"type": "log", "log": out})
        return out

    # ------------------------------------------------------------ 대시보드

    def add_client(self, principal: Principal) -> Client:
        """대시보드 연결을 등록한다."""
        c = Client(principal=principal, queue=asyncio.Queue(maxsize=CLIENT_QUEUE_MAX))
        self.clients.add(c)
        return c

    def remove_client(self, c: Client) -> None:
        """대시보드 연결을 지운다."""
        self.clients.discard(c)

    def _put(self, c: Client, item: dict) -> None:
        if c.queue.full():  # 느린 화면은 오래된 메시지를 버린다
            try:
                c.queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        c.queue.put_nowait(item)

    def broadcast(self, item: dict) -> None:
        """모든 화면에 보낸다."""
        for c in list(self.clients):
            self._put(c, item)

    # ----------------------------------------------------------- 장치 연결

    def device_connected(self, robot_id: str, ws: Any) -> None:
        """장치가 연결됐다. 같은 로봇의 이전 연결은 대체한다."""
        st = self.robots[robot_id]
        st.ws = ws
        st.last_seen = self.clock()
        st.buffer.clear()
        if st.offline:
            st.offline = False
            self.add_log(robot_id, "connection", "info", wording.connected(st.name))

    def device_disconnected(self, robot_id: str, ws: Any) -> None:
        """장치 연결이 끊겼다. 끊김 판정은 감시 주기가 한다."""
        st = self.robots[robot_id]
        if st.ws is ws:
            st.ws = None

    def handle_device_text(self, robot_id: str, raw: str) -> None:
        """장치가 보낸 메시지 하나를 처리한다.

        Raises:
            ValidationError: 형식이 틀릴 때.
        """
        m = msg.parse_device_message(raw)
        st = self.robots[robot_id]
        st.last_seen = self.clock()
        if st.offline:
            st.offline = False
            self.add_log(robot_id, "connection", "info", wording.connected(st.name))
        if isinstance(m, msg.Telemetry):
            self._on_telemetry(st, m)
        elif isinstance(m, msg.CommandResult):
            self._on_command_result(st, m)
        elif isinstance(m, msg.ModeChanged):
            if m.reason == "reset":
                self._reset_robot(st)
                return
            entry = wording.mode_changed(st.name, m.from_, m.to, m.reason)
            if entry:
                kind, level, text = entry
                self.add_log(robot_id, kind, level, text, {"from": m.from_, "to": m.to})
        elif isinstance(m, msg.Fallen):
            pass  # mode_changed(fallen)로 로그를 남긴다

    def _on_telemetry(self, st: RobotState, m: msg.Telemetry) -> None:
        prev = st.telemetry
        if prev is not None and m.t + 1e-6 < prev.t:  # 시연 초기화로 시각이 처음으로 돌아감
            self._reset_robot(st)
        st.telemetry = m
        st.received_ms = time.time() * 1000
        try:
            st.buffer.push(m.samples.model_dump())
        except (KeyError, ValueError) as e:
            log.warning("%s 센서 값 형식 오류: %s", st.spec.id, e)
            return
        st.new_data = True
        wall = self.clock()
        if wall - st.last_trail_wall >= TRAIL_STEP_S - 1e-3:
            st.last_trail_wall = wall
            st.trail.append((time.time(), round(m.pose.x, 2), round(m.pose.y, 2)))
        low = m.battery.percent < BATTERY_LOW_PCT
        if low and not st.battery_low and m.mode != "charging":
            self.add_log(
                st.spec.id,
                "battery",
                "warning",
                wording.battery_low(st.name, m.battery.percent),
                {"percent": m.battery.percent},
            )
        st.battery_low = low
        if m.t - st.last_saved_t >= TELEMETRY_SAVE_S - 1e-6:
            st.last_saved_t = m.t
            with Session(self.engine) as s:
                s.add(
                    db.Telemetry(
                        robot_id=st.spec.id,
                        t=m.t,
                        x=m.pose.x,
                        y=m.pose.y,
                        yaw=m.pose.yaw,
                        battery=m.battery.percent,
                        mode=m.mode,
                    )
                )
                s.commit()

    def _reset_robot(self, st: RobotState) -> None:
        if st.judge.event is not None:
            ev = st.judge.disconnect(st.telemetry.t if st.telemetry else 0.0)
            if ev is not None:
                self._event_closed(st, ev)
        st.judge.reset()
        st.buffer.clear()
        st.trail.clear()
        st.ai = None
        st.last_saved_t = -1e9
        st.battery_low = False

    # ------------------------------------------------------------------ 명령

    async def send_command(
        self, user: Principal, robot_id: str, action: str, target: tuple[float, float] | None
    ) -> dict:
        """로봇에 명령을 보낸다. 결과는 ``command_update``로 알린다.

        Raises:
            HubError: 로봇이 없거나 연결돼 있지 않거나 명령이 잘못됐을 때.
        """
        st = self.robots.get(robot_id)
        if st is None:
            raise HubError(404, "robot_not_found", "그런 로봇이 없습니다.")
        if action not in ("stop", "resume", "return_to_dock", "goto"):
            raise HubError(422, "bad_action", "알 수 없는 명령입니다.")
        if action == "goto":
            if target is None:
                raise HubError(422, "bad_target", "목적지 좌표가 필요합니다.")
            if not self.scenario.map.contains(*target):
                raise HubError(422, "out_of_bounds", "목적지가 지도 밖입니다.")
        if st.ws is None or st.offline:
            raise HubError(409, "robot_offline", f"{st.name}가 연결돼 있지 않습니다.")
        cid = uuid.uuid4().hex[:12]
        with Session(self.engine) as s:
            row = db.Command(
                id=cid,
                robot_id=robot_id,
                user_id=user.user_id,
                action=action,
                target_json=json.dumps(list(target)) if target else None,
                status="pending",
            )
            s.add(row)
            s.commit()
            s.refresh(row)
            out = command_json(row, user.username)
        loop = asyncio.get_running_loop()
        p = Pending(robot_id, action, target, user.username)
        p.timer = loop.call_later(self.command_timeout_s, self._command_timeout, cid)
        self.pending[cid] = p
        wire = msg.Command(command_id=cid, action=action, target=target)
        try:
            await st.ws.send_text(msg.dump(wire))
        except Exception as e:  # noqa: BLE001 - 보내다 끊기면 응답 없음으로 처리된다
            log.warning("%s 명령 전송 실패: %s", robot_id, e)
        self.broadcast({"type": "command_update", "command": out})
        return out

    def _update_command(self, cid: str, status: str, reason: str | None) -> dict | None:
        with Session(self.engine) as s:
            row = s.get(db.Command, cid)
            if row is None:
                return None
            row.status = status
            row.reason = reason
            row.updated_at = db.utcnow()
            s.add(row)
            s.commit()
            s.refresh(row)
            p = self.pending.get(cid)
            out = command_json(row, p.username if p else None)
        self.broadcast({"type": "command_update", "command": out})
        return out

    def _command_timeout(self, cid: str) -> None:
        p = self.pending.get(cid)
        if p is None:
            return
        self._update_command(cid, "timeout", None)
        self.pending.pop(cid, None)
        st = self.robots[p.robot_id]
        self.add_log(p.robot_id, "command", "warning", wording.command_timeout(st.name))

    def _on_command_result(self, st: RobotState, m: msg.CommandResult) -> None:
        p = self.pending.get(m.command_id)
        if m.status in ("accepted", "rejected") and p is not None and p.timer:
            p.timer.cancel()
            p.timer = None
        out = self._update_command(m.command_id, m.status, m.reason)
        if out is None:
            return
        rid = st.spec.id
        if m.status == "accepted":
            if p is not None and p.action in ("goto", "return_to_dock"):
                pass  # 도착할 때까지 기다린다
            else:
                self.pending.pop(m.command_id, None)
            if p is not None:
                text = wording.command_accepted(p.username, st.name, p.action, p.target)
                self.add_log(rid, "command", "info", text, {"command_id": m.command_id})
        elif m.status == "rejected":
            self.pending.pop(m.command_id, None)
            self.add_log(
                rid,
                "command",
                "warning",
                wording.command_rejected(st.name, m.reason),
                {"command_id": m.command_id, "reason": m.reason},
            )
        elif m.status == "completed":
            self.pending.pop(m.command_id, None)
            action = out["action"]
            self.add_log(rid, "command", "info", wording.command_completed(st.name, action))

    async def demo_reset(self, user: Principal) -> int:
        """연결된 로봇마다 ``reset``을 보낸다. 보낸 로봇 수를 돌려준다."""
        sent = 0
        for rid, st in self.robots.items():
            self._reset_robot(st)
            if st.ws is not None:
                wire = msg.Command(command_id=uuid.uuid4().hex[:12], action="reset")
                try:
                    await st.ws.send_text(msg.dump(wire))
                    sent += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("%s 초기화 전송 실패: %s", rid, e)
        self.add_log(None, "system", "info", f"{user.username}이 시연을 초기화했습니다")
        return sent

    # ------------------------------------------------------------- 주기 작업

    def infer_tick(self) -> None:
        """새 데이터가 온 로봇을 묶어 추론하고 판정한다 (0.1초마다)."""
        fresh = [st for st in self.robots.values() if st.new_data and st.telemetry]
        if not fresh:
            return
        windows = {
            st.spec.id: st.buffer.window()
            for st in fresh
            if st.buffer.ready and st.telemetry.mode not in ("charging", "fallen")
        }
        t0 = time.perf_counter()
        results = self.monitor.infer(windows) if (self.monitor and windows) else {}
        if windows:
            self.infer_ms.append((time.perf_counter() - t0) * 1000)
        for st in fresh:
            st.new_data = False
            tel = st.telemetry
            res = results.get(st.spec.id)
            st.ai = res.to_json(self.thresholds) if res else None
            out = st.judge.update(tel.t, res, tel.mode)
            if out.opened:
                self._event_opened(st, out.opened)
            if out.classified:
                self._event_classified(st, out.classified)
            if out.closed:
                self._event_closed(st, out.closed)
            self._send_detail(st)

    def _send_detail(self, st: RobotState) -> None:
        subs = [c for c in self.clients if c.subscribed == st.spec.id]
        if not subs or st.telemetry is None:
            return
        tel = st.telemetry
        item = {
            "type": "detail",
            "robot_id": st.spec.id,
            "t": tel.t,
            "received_ms": st.received_ms,
            "samples": {"t": tel.samples.t, "contact": tel.samples.contact, "tau": tel.samples.tau},
            "ai": st.ai,
            "ready": st.buffer.ready,
            "event": self._event_brief(st),
        }
        for c in subs:
            self._put(c, item)

    def _event_brief(self, st: RobotState) -> dict | None:
        ev = st.judge.event
        if ev is None:
            return None
        return {
            "id": st.event_db_id,
            "opened_t": ev.opened_at,
            "fault_class": ev.fault_class,
            "fault_confidence": ev.fault_confidence,
            "suspect_joint": ev.suspect_joint,
            "fault_probs": {k: round(v, 4) for k, v in ev.mean_fault_probs().items()},
        }

    def _event_opened(self, st: RobotState, ev: Event) -> None:
        with Session(self.engine) as s:
            row = db.Anomaly(robot_id=st.spec.id)
            s.add(row)
            s.commit()
            s.refresh(row)
            st.event_db_id = row.id
        level, text = wording.anomaly_opened(st.name, st.judge.fall_risk)
        self.add_log(st.spec.id, "anomaly", level, text, {"anomaly_id": st.event_db_id})

    def _save_event(self, st: RobotState, ev: Event, closed: bool) -> dict | None:
        if st.event_db_id is None:
            return None
        with Session(self.engine) as s:
            row = s.get(db.Anomaly, st.event_db_id)
            if row is None:
                return None
            row.peak_anomaly = ev.peak_anomaly
            row.peak_fall_prob = ev.peak_fall_prob
            row.fault_class = ev.fault_class
            row.fault_confidence = ev.fault_confidence
            row.suspect_joint = ev.suspect_joint
            row.evidence_json = json.dumps(ev.evidence(), ensure_ascii=False)
            if closed:
                row.closed_at = db.utcnow()
                row.fell = ev.fell
            s.add(row)
            s.commit()
            s.refresh(row)
            return anomaly_json(row)

    def _event_classified(self, st: RobotState, ev: Event) -> None:
        self._save_event(st, ev, closed=False)
        text = wording.anomaly_classified(
            st.name, ev.fault_class or "unknown", ev.suspect_joint, ev.fault_confidence
        )
        self.add_log(st.spec.id, "anomaly", "warning", text, {"anomaly_id": st.event_db_id})

    def _event_closed(self, st: RobotState, ev: Event) -> None:
        self._save_event(st, ev, closed=True)
        dur = (ev.closed_at or ev.opened_at) - ev.opened_at
        self.add_log(
            st.spec.id,
            "anomaly",
            "info",
            wording.anomaly_closed(st.name, dur),
            {"anomaly_id": st.event_db_id},
        )
        st.event_db_id = None

    def watchdog_tick(self) -> None:
        """2초 넘게 데이터가 없으면 연결 끊김으로 본다."""
        now = self.clock()
        for rid, st in self.robots.items():
            if st.offline or st.last_seen is None:
                continue
            if now - st.last_seen > self.offline_after_s:
                st.offline = True
                ev = st.judge.disconnect(st.telemetry.t if st.telemetry else 0.0)
                if ev is not None:
                    self._event_closed(st, ev)
                st.buffer.clear()
                st.ai = None
                self.add_log(rid, "connection", "danger", wording.offline(st.name))

    def retention_tick(self) -> None:
        """24시간이 지난 텔레메트리를 지운다."""
        cutoff = db.utcnow() - TELEMETRY_KEEP
        with Session(self.engine) as s:
            s.exec(delete(db.Telemetry).where(db.Telemetry.created_at < cutoff))
            s.commit()

    def fleet_tick(self) -> None:
        """모든 화면에 로봇 목록을 보낸다 (0.2초마다)."""
        if self.clients:
            self.broadcast(self.fleet_message())

    # ------------------------------------------------------------------ 조회

    def robot_summary(self, st: RobotState) -> dict:
        """로봇 한 대의 최신 상태."""
        tel = st.telemetry
        now = self.clock()
        age = None if st.last_seen is None else round(now - st.last_seen, 2)
        anomaly = st.judge.anomaly
        fall_risk = st.judge.fall_risk
        pct = tel.battery.percent if tel else None
        mode = tel.mode if tel else None
        alert = pick_alert(
            offline=st.offline,
            mode=mode or "",
            fall_risk=fall_risk,
            anomaly=anomaly,
            battery_pct=pct,
            ready=st.buffer.ready,
        )
        dock = self.scenario.dock(st.spec.dock_slot)
        return {
            "id": st.spec.id,
            "name": st.name,
            "letter": st.letter,
            "dock": {"slot": dock.slot, "x": dock.x, "y": dock.y},
            "connected": not st.offline,
            "last_seen_s": age,
            "t": tel.t if tel else None,
            "pose": tel.pose.model_dump() if tel else None,
            "velocity": tel.velocity.model_dump() if tel else None,
            "mode": mode,
            "task": tel.task.model_dump() if tel else None,
            "battery": tel.battery.model_dump() if tel else None,
            "alert": alert,
            "alerts": {
                "offline": st.offline,
                "fallen": mode == "fallen",
                "fall_risk": fall_risk,
                "anomaly": anomaly,
                "battery_low": pct is not None and pct < BATTERY_LOW_PCT,
                "warming_up": not st.buffer.ready,
            },
            "ai": (
                {"anomaly_score": st.ai["anomaly_score"], "fall_prob": st.ai["fall_prob"]}
                if st.ai
                else None
            ),
            "event": self._event_brief(st),
            "received_ms": st.received_ms,
        }

    def fleet_message(self) -> dict:
        """``fleet`` 메시지."""
        return {
            "type": "fleet",
            "server_ms": time.time() * 1000,
            "robots": [self.robot_summary(st) for st in self.robots.values()],
        }

    def robot_detail(self, robot_id: str) -> dict:
        """로봇 상세: 최신 상태와 AI 결과."""
        st = self.robots.get(robot_id)
        if st is None:
            raise HubError(404, "robot_not_found", "그런 로봇이 없습니다.")
        out = self.robot_summary(st)
        out["ai_full"] = st.ai
        out["patrol"] = [list(p) for p in st.spec.patrol]
        return out

    def trail(self, robot_id: str, seconds: float) -> list[list[float]]:
        """최근 ``seconds``초의 자취 [[x, y], ...]."""
        st = self.robots.get(robot_id)
        if st is None:
            raise HubError(404, "robot_not_found", "그런 로봇이 없습니다.")
        cutoff = time.time() - min(max(seconds, 0.0), TRAIL_MAX_S)
        return [[x, y] for (w, x, y) in st.trail if w >= cutoff]

    def map_info(self) -> dict:
        """지도, 충전소, 순찰 경로."""
        m = self.scenario.map
        return {
            "width": m.width,
            "height": m.height,
            "docks": [d.model_dump() for d in m.docks],
            "robots": [
                {
                    "id": r.id,
                    "name": r.name,
                    "letter": r.name[:1],
                    "dock_slot": r.dock_slot,
                    "patrol": [list(p) for p in r.patrol],
                    "start": r.start.model_dump(),
                }
                for r in self.scenario.robots
            ],
        }

    def health(self) -> dict:
        """모델·DB 상태와 연결된 로봇 수."""
        try:
            with Session(self.engine) as s:
                s.exec(select(db.Robot).limit(1)).first()
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        ms = sorted(self.infer_ms)
        p95 = ms[int(0.95 * (len(ms) - 1))] if ms else None
        return {
            "status": "ok" if db_ok and self.monitor else "degraded",
            "model": self.monitor is not None,
            "db": db_ok,
            "robots_connected": sum(not st.offline for st in self.robots.values()),
            "robots_total": len(self.robots),
            "dashboards": len(self.clients),
            "inference_p95_ms": None if p95 is None else round(p95, 2),
        }


__all__ = ["Hub", "HubError", "ValidationError"]
