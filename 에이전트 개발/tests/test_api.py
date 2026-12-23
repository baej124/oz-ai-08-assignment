"""API 통합: 명령 왕복, 응답 없음, 연결 끊김, 이상 이벤트, 로그 필터 (PLAN P6)."""

from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from api import db
from api.main import create_app
from api.services.hub import Hub
from api.services.inference import Monitor
from fleet.main import build_robots
from fleet.scenario import load_scenario
from shared import messages as msg
from shared.paths import ROOT
from sim.faults import FaultSpec
from tests.conftest import ADMIN_PW, TOKENS, VIEWER_PW

SCENARIO = ROOT / "scenarios" / "warehouse.json"


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings)) as c:
        yield c


def token(client, user="admin", pw=ADMIN_PW) -> dict:
    t = client.post("/api/auth/login", json={"username": user, "password": pw}).json()
    return {"Authorization": f"Bearer {t['access_token']}"}


def device(client, rid="go1-a"):
    return client.websocket_connect(
        f"/ws/device/{rid}", headers={"Authorization": f"Bearer {TOKENS[rid]}"}
    )


def telemetry(rid="go1-a", n=1):
    scenario = load_scenario(SCENARIO)
    robot = next(r for r in build_robots(scenario) if r.id == rid)
    out = []
    while len(out) < n:
        tel = robot.step()
        if tel is not None:
            out.append(msg.dump(tel))
    return out


def wait_for(fn, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("시간 안에 조건을 만족하지 않았다")


def test_health_and_map(client) -> None:
    h = client.get("/api/health").json()
    assert h["model"] is True and h["db"] is True and h["robots_total"] == 4
    m = client.get("/api/map", headers=token(client)).json()
    assert m["width"] == 24.0 and len(m["docks"]) == 4 and len(m["robots"]) == 4


def test_command_round_trip(client) -> None:
    hdr = token(client)
    with device(client) as dev:
        dev.send_text(telemetry()[0])
        wait_for(lambda: client.get("/api/robots/go1-a", headers=hdr).json()["connected"])
        r = client.post("/api/robots/go1-a/commands", json={"action": "stop"}, headers=hdr)
        assert r.status_code == 202
        cid = r.json()["id"]
        assert r.json()["status"] == "pending"
        wire = json.loads(dev.receive_text())
        assert wire == {"type": "command", "command_id": cid, "action": "stop", "target": None}
        dev.send_text(msg.dump(msg.CommandResult(command_id=cid, status="accepted")))

        def accepted():
            items = client.get("/api/commands?robot_id=go1-a", headers=hdr).json()["items"]
            return items and items[0]["status"] == "accepted" and items[0]

        item = wait_for(accepted)
        assert item["username"] == "admin"
        logs = client.get("/api/logs?kind=command", headers=hdr).json()["items"]
        assert logs[0]["message"] == "admin이 A호를 정지시켰습니다"


def test_command_rejected_and_timeout(client) -> None:
    hdr = token(client)
    with device(client, "go1-b") as dev:
        dev.send_text(telemetry("go1-b")[0])
        wait_for(lambda: client.get("/api/robots/go1-b", headers=hdr).json()["connected"])
        cid = client.post(
            "/api/robots/go1-b/commands", json={"action": "resume"}, headers=hdr
        ).json()["id"]
        json.loads(dev.receive_text())
        result = msg.CommandResult(command_id=cid, status="rejected", reason="invalid_state")
        dev.send_text(msg.dump(result))
        wait_for(
            lambda: (
                client.get("/api/commands", headers=hdr).json()["items"][0]["status"] == "rejected"
            )
        )
        cid2 = client.post(
            "/api/robots/go1-b/commands", json={"action": "stop"}, headers=hdr
        ).json()["id"]
        dev.receive_text()  # 응답하지 않는다
        for _ in range(8):  # 연결 끊김으로 보이지 않도록 텔레메트리는 계속 보낸다
            dev.send_text(telemetry("go1-b")[0])
            time.sleep(0.1)

        def timed_out():
            items = client.get("/api/commands", headers=hdr).json()["items"]
            return next((i for i in items if i["id"] == cid2 and i["status"] == "timeout"), None)

        wait_for(timed_out)
        msgs = [x["message"] for x in client.get("/api/logs", headers=hdr).json()["items"]]
        assert any("거절했습니다: 지금 상태에서는" in m for m in msgs)
        assert any("3초 안에 응답하지 않았습니다" in m for m in msgs)


def test_command_validation(client) -> None:
    hdr = token(client)
    r = client.post("/api/robots/go1-a/commands", json={"action": "goto"}, headers=hdr)
    assert r.status_code == 422 and r.json()["error"]["code"] == "bad_target"
    r = client.post(
        "/api/robots/go1-a/commands", json={"action": "goto", "target": [99, 1]}, headers=hdr
    )
    assert r.json()["error"]["code"] == "out_of_bounds"
    r = client.post("/api/robots/go1-a/commands", json={"action": "fly"}, headers=hdr)
    assert r.status_code == 422 and r.json()["error"]["code"] == "validation_error"
    r = client.post("/api/robots/go1-a/commands", json={"action": "stop"}, headers=hdr)
    assert r.status_code == 409 and r.json()["error"]["code"] == "robot_offline"
    r = client.post("/api/robots/nope/commands", json={"action": "stop"}, headers=hdr)
    assert r.status_code == 404


def test_disconnect_logged(client) -> None:
    hdr = token(client, "viewer", VIEWER_PW)
    with device(client, "go1-c") as dev:
        dev.send_text(telemetry("go1-c")[0])
        wait_for(lambda: client.get("/api/robots/go1-c", headers=hdr).json()["connected"])

    def offline_log():
        items = client.get("/api/logs?kind=connection&robot_id=go1-c", headers=hdr).json()["items"]
        return next((i for i in items if i["level"] == "danger"), None)

    item = wait_for(offline_log)
    assert "2초 넘게 오지 않습니다" in item["message"]
    r = client.get("/api/robots/go1-c", headers=hdr).json()
    assert r["connected"] is False and r["alert"] == "offline"
    assert r["pose"] is not None  # 마지막 위치를 유지한다


def test_dashboard_ws_fleet_and_detail(client) -> None:
    hdr = token(client)
    tok = hdr["Authorization"][7:]
    with client.websocket_connect("/ws/dashboard") as ws:
        ws.send_json({"type": "auth", "token": tok})
        assert ws.receive_json()["type"] == "hello"
        assert ws.receive_json()["type"] == "fleet"
        ws.send_json({"type": "subscribe", "robot_id": "go1-d"})
        with device(client, "go1-d") as dev:
            for t in telemetry("go1-d", 3):
                dev.send_text(t)
            got = set()
            for _ in range(60):
                m = ws.receive_json()
                got.add(m["type"])
                if m["type"] == "detail":
                    assert m["robot_id"] == "go1-d" and len(m["samples"]["contact"]) == 5
                if {"fleet", "detail", "log"} <= got:
                    break
            assert {"fleet", "detail", "log"} <= got


def test_logs_filter_and_cursor(client) -> None:
    hub: Hub = client.app.state.hub
    for i in range(7):
        hub.add_log("go1-a", "battery", "warning", f"배터리 {i}")
    hub.add_log("go1-b", "mode", "info", "다른 로봇")
    hdr = token(client)
    r = client.get("/api/logs?robot_id=go1-a&kind=battery&limit=5", headers=hdr).json()
    assert [x["message"] for x in r["items"]] == [f"배터리 {i}" for i in (6, 5, 4, 3, 2)]
    assert r["next_cursor"] is not None
    r2 = client.get(
        f"/api/logs?robot_id=go1-a&kind=battery&limit=5&cursor={r['next_cursor']}", headers=hdr
    ).json()
    assert [x["message"] for x in r2["items"]] == ["배터리 1", "배터리 0"]
    assert r2["next_cursor"] is None
    r3 = client.get("/api/logs?level=info&kind=mode", headers=hdr).json()
    assert [x["message"] for x in r3["items"]] == ["다른 로봇"]


def test_metrics(client) -> None:
    m = client.get("/api/metrics", headers=token(client)).json()
    assert m["metrics"]["classification"]["macro_f1"] > 0.8
    assert "anomaly" in m["thresholds"]


def test_anomaly_event_from_real_fault(tmp_path) -> None:
    """실제 고장 텔레메트리를 허브에 넣으면 이상 이벤트가 열리고 분류된다."""
    scenario = load_scenario(SCENARIO)
    engine = db.make_engine(f"sqlite:///{(tmp_path / 'a.db').as_posix()}")
    hub = Hub(scenario, engine, Monitor())
    robot = next(r for r in build_robots(scenario) if r.id == "go1-c")
    robot.fault = FaultSpec("motor_weak", 0.6, onset_t=3.0, joint="FL_calf")
    robot.reset()
    hub.device_connected("go1-c", object())
    for _ in range(int(6.0 / 0.02)):
        tel = robot.step()
        for m in robot.drain():
            hub.handle_device_text("go1-c", msg.dump(m))
        if tel is not None:
            hub.handle_device_text("go1-c", msg.dump(tel))
            hub.infer_tick()
    with Session(engine) as s:
        rows = s.exec(select(db.Anomaly)).all()
        logs = s.exec(select(db.Log).where(db.Log.kind == "anomaly")).all()
    assert rows, "이상 이벤트가 열리지 않았다"
    assert rows[0].fault_class == "motor_weak" and rows[0].suspect_joint == "FL_calf"
    texts = [lg.message for lg in logs]
    assert "C호에서 이상을 감지했습니다" in texts
    assert any("모터 약화 가능성이 가장 높습니다 (앞왼쪽 무릎 의심" in t for t in texts)
    ev = json.loads(rows[0].evidence_json)
    assert ev["top_channels"] and ev["fault_probs"]["motor_weak"] > 0.5
