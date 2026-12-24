"""리포트의 근거: 세션 측정값만 모은 사실 묶음(SPEC 12장 입력).

이름, 이메일, 세션·사용자 id, 가명 id, 코치 메모 같은 자유 입력은 넣지 않는다(SPEC 11.4).
LLM 입력과 템플릿, 숫자 검증이 모두 이 묶음 하나를 쓴다.
"""

import re
from typing import Any

from app.core.exercises import load_exercises

QUALITY_TEXT = {"good": "좋음", "fair": "보통", "low": "낮음"}
# 최근 추이 판정(이전 세션 대비 움직임 범위). first: 비교할 이전 기록이 없음
TREND_TEXT = {
    "up": "지난번보다 늘었음",
    "down": "지난번보다 줄었음",
    "similar": "지난번과 비슷함",
    "not_comparable": "비교할 수 없음",
    "first": "첫 기록",
}
STOP_TEXT = {"tired": "힘들어서 멈춤", "pain": "아파서 멈춤", "other": "다른 일로 멈춤"}


def _quality(reps: list[dict[str, Any]]) -> str:
    """측정 품질(회원 결과 화면 qualityOf와 같은 규칙)"""
    if not reps:
        return "low"
    unmeasured = sum(1 for r in reps if r["result"] == "unmeasured")
    qs = [r["quality"] for r in reps if r["result"] != "unmeasured" and r["quality"] is not None]
    mean = sum(qs) / len(qs) if qs else 0.0
    if unmeasured == 0 and mean >= 0.8:
        return "good"
    if unmeasured / len(reps) <= 0.2 and mean >= 0.6:
        return "fair"
    return "low"


def build_facts(detail: dict[str, Any], trend_points: list[dict[str, Any]]) -> dict[str, Any]:
    """session_detail()과 그 회원의 추이 점들로 사실 묶음을 만든다."""
    infos = load_exercises()
    by_ex: dict[str, dict[str, Any]] = {}
    for st in detail["sets"]:
        if not st["reps"]:
            continue  # 연결이 끊겼다 이어지며 생긴 빈 세트
        g = by_ex.setdefault(st["exercise_id"], {"sets": 0, "targets": [], "reps": []})
        g["sets"] += 1
        if st["target"] is not None:
            g["targets"].append(st["target"])
        g["reps"].extend(st["reps"])

    trend_of = {
        t["exercise_id"]: t["change"] for t in trend_points if t["session_id"] == detail["id"]
    }
    exercises: list[dict[str, Any]] = []
    for ex_id, g in by_ex.items():
        info = infos.get(ex_id)
        reps = g["reps"]
        cue_counts: dict[str, int] = {}
        for r in reps:
            for c in r["cues"]:
                cue_counts[c] = cue_counts.get(c, 0) + 1
        full = sum(1 for r in reps if r["result"] == "full")
        partial = sum(1 for r in reps if r["result"] == "partial")
        change = trend_of.get(ex_id, "first")
        exercises.append(
            {
                "exercise_id": ex_id,
                "name": info.name if info else ex_id,
                "sets": g["sets"],
                "target_reps_per_set": sorted(set(g["targets"])),
                "counted": full + partial,
                "reached_target_range": full,
                "partial": partial,
                "unmeasured": sum(1 for r in reps if r["result"] == "unmeasured"),
                "quality": QUALITY_TEXT[_quality(reps)],
                "cues": [
                    {"id": c, "text": info.cue_text(c) if info else c, "count": n}
                    for c, n in sorted(cue_counts.items(), key=lambda kv: (-kv[1], kv[0]))
                ],
                "trend": TREND_TEXT.get(change, TREND_TEXT["not_comparable"]),
            }
        )
    return {
        "status": "중지" if detail["status"] == "stopped" else "마침",
        "stop_reason": STOP_TEXT.get(detail["stop_reason"] or ""),
        "total_counted": sum(e["counted"] for e in exercises),
        "exercise_count": len(exercises),
        "exercises": exercises,
    }


_NUMBER = re.compile(r"\d+(?:\.\d+)?")


def numbers_in(value: Any) -> set[str]:
    """사실 묶음에 들어 있는 모든 숫자(값과 문장 속 숫자). 리포트는 이 숫자만 쓸 수 있다."""
    found: set[str] = set()
    if isinstance(value, bool):
        return found
    if isinstance(value, int | float):
        found.add(_canon(str(value)))
    elif isinstance(value, str):
        found.update(_canon(m) for m in _NUMBER.findall(value))
    elif isinstance(value, dict):
        for v in value.values():
            found |= numbers_in(v)
    elif isinstance(value, list | tuple):
        for v in value:
            found |= numbers_in(v)
    return found


def _canon(s: str) -> str:
    """'10', '10.0'을 같은 숫자로 본다"""
    f = float(s)
    return str(int(f)) if f.is_integer() else str(f)


def text_numbers(text: str) -> list[str]:
    return [_canon(m) for m in _NUMBER.findall(text)]
