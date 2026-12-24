"""리포트 계산(SPEC 12장): 사실 묶음, 템플릿, 안전장치, LLM 실패 → 템플릿. DB 없이 돈다."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

from app.core.config import Settings
from app.modules.reports.content import PAIN_REPORT, template_report
from app.modules.reports.facts import build_facts, numbers_in
from app.modules.reports.llm import LlmClient
from app.modules.reports.service import (
    MAX_ATTEMPTS,
    Route,
    choose_route,
    generate,
    is_pain_stop,
    report_for_facts,
)
from app.modules.reports.validate import ReportRejected, check, validate

CASES = sorted(
    (Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "reports").glob("*.json")
)


def _case(n: str) -> dict[str, Any]:
    facts: dict[str, Any] = json.loads(
        next(p for p in CASES if p.stem == f"case-{n}").read_text("utf-8")
    )["facts"]
    return facts


def _good(facts: dict[str, Any]) -> dict[str, Any]:
    """사실 묶음의 숫자와 안내만 쓴, 받아들여야 하는 리포트"""
    e = facts["exercises"][0]
    tips = (
        [
            {
                "exercise_id": e["exercise_id"],
                "tip": "가슴을 펴고 해 보세요.",
                "based_on": e["cues"][0]["id"],
            }
        ]
        if e["cues"]
        else []
    )
    return {
        "headline": f"{e['name']} {e['counted']}회를 마쳤어요",
        "did_well": [f"목표 범위까지 간 반복이 {e['reached_target_range']}회예요."],
        "to_practice": tips,
        "measurement_note": "카메라로 추정한 값이라 실제와 다를 수 있어요.",
    }


# ── 사실 묶음 ────────────────────────────────────────────


def _detail(**kw: Any) -> dict[str, Any]:
    reps = [
        {"seq": 1, "result": "full", "quality": 0.9, "cues": ["trunk_lean"]},
        {"seq": 2, "result": "partial", "quality": 0.9, "cues": ["trunk_lean", "depth_short"]},
        {"seq": 3, "result": "unmeasured", "quality": None, "cues": []},
    ]
    base = {
        "id": "s1",
        "status": "completed",
        "stop_reason": None,
        "sets": [
            {"exercise_id": "squat", "target": 10, "reps": reps},
            {"exercise_id": "squat", "target": 10, "reps": []},
        ],
    }
    return {**base, **kw}


def test_facts_hold_only_measurements() -> None:
    f = build_facts(_detail(), [{"session_id": "s1", "exercise_id": "squat", "change": "up"}])
    e = f["exercises"][0]
    assert e["sets"] == 1  # 빈 세트는 세지 않는다
    assert (e["counted"], e["reached_target_range"], e["partial"], e["unmeasured"]) == (2, 1, 1, 1)
    assert e["quality"] == "낮음"  # 측정 못 함 1/3
    assert [c["id"] for c in e["cues"]] == ["trunk_lean", "depth_short"]
    assert e["cues"][0] == {"id": "trunk_lean", "text": "가슴을 조금 더 들어 주세요", "count": 2}
    assert e["trend"] == "지난번보다 늘었음"
    assert f["status"] == "마침" and f["stop_reason"] is None and f["total_counted"] == 2
    # 세션 id 같은 식별자는 넣지 않는다
    assert "s1" not in json.dumps(f)


def test_facts_trend_first_and_stop_reason() -> None:
    f = build_facts(_detail(status="stopped", stop_reason="pain"), [])
    assert f["exercises"][0]["trend"] == "첫 기록"
    assert f["status"] == "중지" and is_pain_stop(f)


def test_numbers_in_collects_values_and_text() -> None:
    assert numbers_in({"a": 10, "b": [1.0, "2세트 3.5"], "c": True}) == {"10", "1", "2", "3.5"}


# ── 템플릿과 고정 문구 ──────────────────────────────────


def test_thirty_cases_exist() -> None:
    assert len(CASES) == 30


@pytest.mark.parametrize("path", CASES, ids=lambda p: p.stem)
def test_template_passes_all_checks(path: Path) -> None:
    facts = json.loads(path.read_text("utf-8"))["facts"]
    content = template_report(facts)
    check(content, facts)  # 거부되면 예외
    if facts["exercises"]:
        assert content.headline.endswith("마쳤어요")


def test_pain_report_passes_checks_and_suggests_consulting() -> None:
    facts = _case("16")
    check(PAIN_REPORT, facts)
    assert "의사와 상담" in PAIN_REPORT.measurement_note
    assert PAIN_REPORT.to_practice == []


def test_template_wording() -> None:
    t = template_report(_case("02"))
    assert t.headline == "스쿼트 20회를 마쳤어요"
    assert t.did_well == [
        "스쿼트: 목표 범위까지 간 반복이 17회예요.",
        "스쿼트: 지난번보다 움직임 범위가 늘었어요.",
    ]
    assert t.to_practice[0].based_on == "trunk_lean"
    assert "6번" in t.to_practice[0].tip
    multi = template_report(_case("11"))
    assert multi.headline == "2가지 운동, 모두 20회를 마쳤어요"
    assert "스쿼트 0회" not in template_report(_case("04")).measurement_note
    assert template_report(_case("18")).headline == "기록된 반복이 없어요"


# ── 안전장치 ────────────────────────────────────────────


def test_validate_accepts_grounded_report_and_code_fence() -> None:
    facts = _case("02")
    raw = json.dumps(_good(facts), ensure_ascii=False)
    assert validate(raw, facts).headline == "스쿼트 20회를 마쳤어요"
    assert validate(f"```json\n{raw}\n```", facts).did_well


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda r: "이건 JSON이 아니에요", "invalid_json"),
        (lambda r: {**r, "score": 90}, "schema"),
        (lambda r: {**r, "headline": ""}, "schema"),
        (lambda r: {**r, "did_well": ["a", "b", "c", "d"]}, "schema"),
        (lambda r: {**r, "headline": "스쿼트 25회를 마쳤어요"}, "unknown_number"),
        (lambda r: {**r, "did_well": ["지난번보다 30% 좋아졌어요."]}, "unknown_number"),
        (lambda r: {**r, "headline": "정상 범위의 스쿼트예요"}, "forbidden_terms"),
        (lambda r: {**r, "measurement_note": "재활에 도움이 돼요."}, "forbidden_terms"),
        (lambda r: {**r, "did_well": ["다음에는 횟수를 늘려 보세요."]}, "volume_increase"),
        (lambda r: {**r, "did_well": ["한 세트 더 해 보세요."]}, "volume_increase"),
        (lambda r: {**r, "did_well": ["더 자주 해 보세요."]}, "volume_increase"),
        (
            lambda r: {**r, "to_practice": [{**r["to_practice"][0], "exercise_id": "leg_raise"}]},
            "unknown_exercise",
        ),
        (
            lambda r: {**r, "to_practice": [{**r["to_practice"][0], "based_on": "too_fast"}]},
            "unknown_cue",
        ),
    ],
)
def test_validate_rejects(mutate: Callable[[dict[str, Any]], Any], code: str) -> None:
    facts = _case("02")
    out = mutate(_good(facts))
    raw = out if isinstance(out, str) else json.dumps(out, ensure_ascii=False)
    with pytest.raises(ReportRejected) as e:
        validate(raw, facts)
    assert e.value.code == code


def test_cue_wording_with_more_is_not_volume_increase() -> None:
    facts = _case("03")
    good = _good(facts)
    good["to_practice"][0]["tip"] = "가능하면 조금만 더 내려가 볼게요."
    validate(json.dumps(good, ensure_ascii=False), facts)


# ── LLM 사용 여부 ───────────────────────────────────────


def _settings(**kw: Any) -> Settings:
    base: dict[str, Any] = {
        "llm_mode": "external",
        "llm_base_url": "https://llm.invalid/v1",
        "llm_model": "test-model",
        "llm_api_key": SecretStr("test-key-not-real"),
    }
    return Settings(**{**base, **kw})


def test_route_defaults_off() -> None:
    assert Settings().llm_mode == "off"
    assert choose_route(Settings(), True, True) == Route(None, "llm_off")


@pytest.mark.parametrize(
    ("kw", "org", "consent", "reason"),
    [
        ({}, False, True, "org_disabled"),
        ({}, True, False, "no_consent"),
        ({"llm_api_key": None}, True, True, "no_api_key"),
        ({"llm_base_url": None}, True, True, "not_configured"),
        ({"llm_model": None, "llm_mode": "local"}, True, True, "not_configured"),
    ],
)
def test_route_blocks_external_without_all_conditions(
    kw: dict[str, Any], org: bool, consent: bool, reason: str
) -> None:
    r = choose_route(_settings(**kw), org, consent)
    assert r.client is None and r.reason == reason


def test_route_allows() -> None:
    ext = choose_route(_settings(), True, True)
    assert ext.client is not None and ext.client.api_key == "test-key-not-real"
    # 로컬 모델은 기관 밖으로 보내지 않으므로 외부 전송 동의가 없어도 된다
    local = choose_route(_settings(llm_mode="local", llm_api_key=None), False, False)
    assert local.client is not None and local.client.api_key is None


# ── LLM 호출 → 실패하면 템플릿 ──────────────────────────


class FakeLlm:
    """OpenAI 호환 가짜 서버. answers를 차례로 돌려준다(문자열·예외·상태 코드)."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        a = self.answers.pop(0)
        if isinstance(a, Exception):
            raise a
        if isinstance(a, int):
            return httpx.Response(a, json={"error": "x"})
        return httpx.Response(200, json={"choices": [{"message": {"content": a}}]})

    def client(self) -> LlmClient:
        return LlmClient(
            "https://llm.invalid/v1",
            "test-model",
            "test-key-not-real",
            30.0,
            httpx.MockTransport(self.handler),
        )


async def test_llm_success_and_request_shape() -> None:
    facts = _case("02")
    fake = FakeLlm(json.dumps(_good(facts), ensure_ascii=False))
    g = await generate(facts, fake.client())
    assert (g.source, g.model, g.reason, g.attempts) == ("llm", "test-model", None, 1)
    req = fake.requests[0]
    assert str(req.url) == "https://llm.invalid/v1/chat/completions"
    assert req.headers["Authorization"] == "Bearer test-key-not-real"
    body = json.loads(req.content)
    assert body["temperature"] == 0 and body["response_format"] == {"type": "json_object"}
    assert json.loads(body["messages"][1]["content"]) == facts


async def test_timeout_falls_back_without_retry() -> None:
    fake = FakeLlm(httpx.ReadTimeout("slow"))
    g = await generate(_case("02"), fake.client())
    assert (g.source, g.reason, g.attempts) == ("template", "timeout", 1)
    assert len(fake.requests) == 1


@pytest.mark.parametrize(
    ("answers", "reason"),
    [
        (["{없는 형식", "역시 아님"], "invalid_json"),
        ([json.dumps({"headline": "x"}), json.dumps({"headline": "y"})], "schema"),
        ([500, 503], "http_503"),
        ([httpx.ConnectError("down"), httpx.ConnectError("down")], "connection"),
    ],
)
async def test_bad_output_retries_once_then_template(answers: list[Any], reason: str) -> None:
    facts = _case("02")
    fake = FakeLlm(*answers)
    g = await generate(facts, fake.client())
    assert (g.source, g.reason, g.attempts) == ("template", reason, MAX_ATTEMPTS)
    assert g.content == template_report(facts)
    assert len(fake.requests) == 2


async def test_made_up_number_and_forbidden_term_fall_back() -> None:
    facts = _case("02")
    made_up = {**_good(facts), "headline": "스쿼트 99회를 마쳤어요"}
    forbidden = {**_good(facts), "measurement_note": "치료에 도움이 되는 움직임이에요."}
    for bad, reason in ((made_up, "unknown_number"), (forbidden, "forbidden_terms")):
        raw = json.dumps(bad, ensure_ascii=False)
        g = await generate(facts, FakeLlm(raw, raw).client())
        assert (g.source, g.reason) == ("template", reason)


async def test_second_attempt_can_succeed() -> None:
    facts = _case("02")
    fake = FakeLlm("아님", json.dumps(_good(facts), ensure_ascii=False))
    g = await generate(facts, fake.client())
    assert (g.source, g.attempts) == ("llm", 2)


async def test_pain_stop_never_calls_llm() -> None:
    fake = FakeLlm()
    g = await report_for_facts(_case("16"), Route(fake.client(), None))
    assert (g.source, g.reason) == ("fixed", "pain_stop")
    assert fake.requests == []


async def test_no_client_uses_template_with_reason() -> None:
    g = await report_for_facts(_case("02"), Route(None, "no_consent"))
    assert (g.source, g.reason) == ("template", "no_consent")
