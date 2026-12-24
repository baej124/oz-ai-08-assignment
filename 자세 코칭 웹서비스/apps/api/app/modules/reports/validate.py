"""LLM 리포트 안전장치(SPEC 12장): 형식, 숫자, 표현, 근거 확인. 하나라도 걸리면 거부한다."""

import json
import re
from typing import Any

from pydantic import ValidationError

from app.core.wording import find_forbidden
from app.modules.reports.content import ReportContent
from app.modules.reports.facts import numbers_in, text_numbers


class ReportRejected(Exception):
    """거부 이유 code는 저장하고 지표로 센다(템플릿 대체 사유)."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# 운동량(횟수·세트·시간·강도·빈도)을 늘리라는 권유. 측정값 요약을 넘어서는 운동 지시가 되므로
# 막는다.
_VOLUME_UP = re.compile(
    r"(횟수|세트|운동량|시간|무게|강도|반복|빈도)\S{0,2}\s*(조금\s*)?(더\s*)?(늘려|늘리|늘이|올려|올리|추가)"
    r"|더\s*많이|더\s*자주|더\s*오래|한\s*세트\s*더|\d+\s*(회|세트|분)\s*더|매일\s*(하|해)"
)
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _texts(c: ReportContent) -> list[str]:
    return [c.headline, *c.did_well, *(t.tip for t in c.to_practice), c.measurement_note]


def parse(raw: str) -> ReportContent:
    m = _FENCE.match(raw)
    body = m.group(1) if m else raw
    try:
        data = json.loads(body)
    except json.JSONDecodeError as e:
        raise ReportRejected("invalid_json", str(e)) from e
    try:
        return ReportContent.model_validate(data)
    except ValidationError as e:
        raise ReportRejected("schema", str(e.errors()[:3])) from e


def check(content: ReportContent, facts: dict[str, Any]) -> ReportContent:
    """사실 묶음 기준으로 리포트를 확인한다. 템플릿에도 같은 확인을 시험에서 돌린다."""
    allowed = numbers_in(facts)
    for text in _texts(content):
        unknown = [n for n in text_numbers(text) if n not in allowed]
        if unknown:
            raise ReportRejected("unknown_number", f"{unknown} in {text!r}")
        found = find_forbidden(text)
        if found:
            raise ReportRejected("forbidden_terms", ",".join(sorted({f.term for f in found})))
        if _VOLUME_UP.search(text):
            raise ReportRejected("volume_increase", text)

    cues = {e["exercise_id"]: {c["id"] for c in e["cues"]} for e in facts["exercises"]}
    for t in content.to_practice:
        if t.exercise_id not in cues:
            raise ReportRejected("unknown_exercise", t.exercise_id)
        if t.based_on not in cues[t.exercise_id]:
            raise ReportRejected("unknown_cue", f"{t.exercise_id}/{t.based_on}")
    return content


def validate(raw: str, facts: dict[str, Any]) -> ReportContent:
    return check(parse(raw), facts)
