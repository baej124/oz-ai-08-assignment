"""리포트 주소와 작업자(SPEC 5.1 U10, 12장): 외부 전송을 끈 기본 상태에서도 리포트가 나온다."""

import json
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.config import Settings, get_settings
from app.modules.consent.service import DOCUMENT_VERSIONS
from app.modules.reports.llm import LlmClient
from app.workers.main import generate_report

from .conftest import Client, email, new_key
from .test_sessions import open_set, rep


async def _finished(c: Client, stop: str | None = None) -> str:
    sid, set_id = await open_set(c)
    reps = [rep(1, cues=["trunk_lean"]), rep(2, result="partial", peak=55, cues=["trunk_lean"])]
    r = await c.post(
        f"/sets/{set_id}/reps:batch", {"reps": reps}, headers={"Idempotency-Key": new_key()}
    )
    assert r.status_code == 200, r.text
    if stop:
        r = await c.post(f"/sessions/{sid}/stop", {"reason": stop})
    else:
        r = await c.post(f"/sessions/{sid}/complete")
    assert r.status_code == 200, r.text
    return sid


def _row(owner_engine: Engine, sid: str) -> Any:
    with owner_engine.connect() as c:
        return c.execute(
            text(
                "SELECT id, status, source, fallback_reason, prompt_version, org_id "
                "FROM reports WHERE session_id = :s"
            ),
            {"s": sid},
        ).one()


@pytest.fixture
def llm(monkeypatch: pytest.MonkeyPatch) -> Iterator[Settings]:
    """외부 LLM을 켠 설정(가짜 주소와 시험용 키). 기관 허용과 동의는 시험이 정한다."""
    s = get_settings()
    monkeypatch.setattr(s, "llm_mode", "external")
    monkeypatch.setattr(s, "llm_base_url", "https://llm.invalid/v1")
    monkeypatch.setattr(s, "llm_model", "test-model")
    monkeypatch.setattr(s, "llm_api_key", SecretStr("test-key-not-real"))
    yield s


def _org_llm(owner_engine: Engine, org_id: Any, on: bool) -> None:
    with owner_engine.begin() as c:
        c.execute(
            text("UPDATE organizations SET external_llm_enabled = :on WHERE id = :o"),
            {"on": on, "o": org_id},
        )


async def test_template_report_when_llm_off(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    c = await make_client(email("member1", "a"))
    sid = await _finished(c)
    assert (await c.get(f"/sessions/{sid}/report")).status_code == 404

    r = await c.post(f"/sessions/{sid}/report")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "done" and body["source"] == "template" and body["model"] is None
    assert body["content"]["headline"] == "스쿼트 2회를 마쳤어요"
    assert body["content"]["to_practice"][0]["based_on"] == "trunk_lean"
    row = _row(owner_engine, sid)
    assert (row.source, row.fallback_reason, row.prompt_version) == ("template", "llm_off", None)

    # 다시 요청해도 새로 만들지 않는다
    again = await c.post(f"/sessions/{sid}/report")
    assert again.status_code == 200 and again.json() == body
    assert (await c.get(f"/sessions/{sid}/report")).json() == body


async def test_pain_stop_gets_fixed_text(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, llm: Settings
) -> None:
    _org_llm(owner_engine, demo["a"].org_id, True)
    try:
        c = await make_client(email("member1", "a"))
        sid = await _finished(c, stop="pain")
        body = (await c.post(f"/sessions/{sid}/report")).json()
        assert body["source"] == "fixed" and "의사와 상담" in body["content"]["measurement_note"]
        assert _row(owner_engine, sid).fallback_reason == "pain_stop"
    finally:
        _org_llm(owner_engine, demo["a"].org_id, False)


async def test_open_session_and_other_people(make_client: Any, demo: dict[str, Any]) -> None:
    c = await make_client(email("member1", "a"))
    sid, _ = await open_set(c)
    r = await c.post(f"/sessions/{sid}/report")
    assert r.status_code == 409 and r.json()["code"] == "session_open"
    await c.post(f"/sessions/{sid}/complete")

    for who in (email("member2", "a"), email("coach", "a"), email("member1", "b")):
        other = await make_client(who)
        assert (await other.post(f"/sessions/{sid}/report")).status_code == 404
        assert (await other.get(f"/sessions/{sid}/report")).status_code == 404


async def test_external_needs_org_and_consent_and_key(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, llm: Settings, monkeypatch: Any
) -> None:
    c = await make_client(email("member1", "a"))
    # 기관이 허용하지 않음(기본값)
    sid = await _finished(c)
    assert (await c.post(f"/sessions/{sid}/report")).json()["source"] == "template"
    assert _row(owner_engine, sid).fallback_reason == "org_disabled"

    _org_llm(owner_engine, demo["a"].org_id, True)
    try:
        # 회원이 외부 전송에 동의하지 않음
        await c.request("DELETE", "/me/consents/external_llm")
        sid = await _finished(c)
        await c.post(f"/sessions/{sid}/report")
        assert _row(owner_engine, sid).fallback_reason == "no_consent"

        # 동의했지만 키가 없음
        r = await c.post(
            "/me/consents/external_llm", {"document_version": DOCUMENT_VERSIONS["external_llm"]}
        )
        assert r.status_code in (200, 201), r.text
        monkeypatch.setattr(llm, "llm_api_key", None)
        sid = await _finished(c)
        await c.post(f"/sessions/{sid}/report")
        assert _row(owner_engine, sid).fallback_reason == "no_api_key"
    finally:
        _org_llm(owner_engine, demo["a"].org_id, False)
        await c.request("DELETE", "/me/consents/external_llm")


async def test_queued_report_runs_in_worker(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, llm: Settings, monkeypatch: Any
) -> None:
    seen: list[list[dict[str, str]]] = []

    async def fake_complete(self: LlmClient, messages: list[dict[str, str]]) -> str:
        seen.append(messages)
        facts = json.loads(messages[1]["content"])
        e = facts["exercises"][0]
        return json.dumps(
            {
                "headline": f"{e['name']} {e['counted']}회를 해냈어요",
                "did_well": [f"목표 범위까지 간 반복이 {e['reached_target_range']}회예요."],
                "to_practice": [
                    {"exercise_id": "squat", "tip": "가슴을 펴 보세요.", "based_on": "trunk_lean"}
                ],
                "measurement_note": "카메라로 추정한 값이에요.",
            },
            ensure_ascii=False,
        )

    monkeypatch.setattr(LlmClient, "complete", fake_complete)
    _org_llm(owner_engine, demo["a"].org_id, True)
    c = await make_client(email("member1", "a"))
    try:
        await c.post(
            "/me/consents/external_llm", {"document_version": DOCUMENT_VERSIONS["external_llm"]}
        )
        sid = await _finished(c)
        r = await c.post(f"/sessions/{sid}/report")
        assert r.status_code == 202, r.text
        assert r.json()["status"] == "queued" and r.json()["content"] is None
        row = _row(owner_engine, sid)

        # 작업자(대기열에 들어간 작업을 직접 실행)
        out = await generate_report({"job_try": 1}, str(row.org_id), c.me["id"], str(row.id))
        assert out == "llm"
        body = (await c.get(f"/sessions/{sid}/report")).json()
        assert (
            body["status"] == "done" and body["source"] == "llm" and body["model"] == "test-model"
        )
        assert body["content"]["headline"] == "스쿼트 2회를 해냈어요"
        assert _row(owner_engine, sid).prompt_version == "report-v1"
        # LLM 입력에 이름·이메일·id가 없다
        sent = json.dumps(seen[0], ensure_ascii=False)
        for secret in ("시연", "@", sid, c.me["id"], str(row.org_id)):
            assert secret not in sent

        # 이미 끝난 리포트는 다시 만들지 않는다
        assert (
            await generate_report({"job_try": 1}, str(row.org_id), c.me["id"], str(row.id))
        ) == "skipped"
    finally:
        _org_llm(owner_engine, demo["a"].org_id, False)
        await c.request("DELETE", "/me/consents/external_llm")


async def test_worker_rechecks_consent_and_survives_errors(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, llm: Settings, monkeypatch: Any
) -> None:
    calls: list[int] = []

    async def broken(self: LlmClient, messages: list[dict[str, str]]) -> str:
        calls.append(1)
        raise RuntimeError("unexpected")

    monkeypatch.setattr(LlmClient, "complete", broken)
    _org_llm(owner_engine, demo["a"].org_id, True)
    c = await make_client(email("member1", "a"))
    try:
        await c.post(
            "/me/consents/external_llm", {"document_version": DOCUMENT_VERSIONS["external_llm"]}
        )
        sid1 = await _finished(c)
        sid2 = await _finished(c)
        await c.post(f"/sessions/{sid1}/report")
        await c.post(f"/sessions/{sid2}/report")
        r1, r2 = _row(owner_engine, sid1), _row(owner_engine, sid2)
        assert r1.status == r2.status == "queued"

        # 예상하지 못한 오류 → 템플릿
        assert await generate_report({}, str(r1.org_id), c.me["id"], str(r1.id)) == "template"
        assert _row(owner_engine, sid1).fallback_reason == "worker_error"

        # 요청 뒤 동의를 철회하면 LLM을 부르지 않는다
        await c.request("DELETE", "/me/consents/external_llm")
        calls.clear()
        assert await generate_report({}, str(r2.org_id), c.me["id"], str(r2.id)) == "template"
        assert calls == [] and _row(owner_engine, sid2).fallback_reason == "no_consent"
    finally:
        _org_llm(owner_engine, demo["a"].org_id, False)


async def test_stale_and_queue_unavailable_fall_back(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, llm: Settings, monkeypatch: Any
) -> None:
    _org_llm(owner_engine, demo["a"].org_id, True)
    c = await make_client(email("member1", "a"))
    try:
        await c.post(
            "/me/consents/external_llm", {"document_version": DOCUMENT_VERSIONS["external_llm"]}
        )
        # 작업자가 멈춰 오래 기다리면 GET이 템플릿으로 끝낸다
        sid = await _finished(c)
        assert (await c.post(f"/sessions/{sid}/report")).json()["status"] == "queued"
        with owner_engine.begin() as conn:
            conn.execute(
                text("UPDATE reports SET created_at = now() - :d WHERE session_id = :s"),
                {"d": timedelta(minutes=5), "s": sid},
            )
        body = (await c.get(f"/sessions/{sid}/report")).json()
        assert body["status"] == "done" and body["source"] == "template"
        assert _row(owner_engine, sid).fallback_reason == "stale"

        # 대기열(Redis)에 닿지 못하면 바로 템플릿
        monkeypatch.setattr(llm, "redis_url", "redis://127.0.0.1:1/0")
        sid = await _finished(c)
        body = (await c.post(f"/sessions/{sid}/report")).json()
        assert body["status"] == "done" and body["source"] == "template"
        assert _row(owner_engine, sid).fallback_reason == "queue_unavailable"
    finally:
        _org_llm(owner_engine, demo["a"].org_id, False)
        await c.request("DELETE", "/me/consents/external_llm")


async def test_worker_gives_up_on_missing_report(demo: dict[str, Any]) -> None:
    org = str(demo["a"].org_id)
    user = str(demo["a"].users["member1"])
    assert await generate_report({"job_try": 5}, org, user, str(uuid.uuid4())) == "missing"
