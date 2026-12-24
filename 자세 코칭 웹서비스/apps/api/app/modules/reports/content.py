"""리포트 형식(SPEC 12장)과 템플릿·고정 문구.

템플릿은 LLM이 없거나 응답이 거부돼도 늘 나오는 기본 리포트다. 사실 묶음의 숫자와 운동 정의의 안내
문장만
쓴다.
회원 화면 말투("~해요")를 따른다.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PracticeTip(Strict):
    exercise_id: str = Field(min_length=1, max_length=50)
    tip: str = Field(min_length=1, max_length=120)
    based_on: str = Field(min_length=1, max_length=50, description="근거가 된 안내 id")


class ReportContent(Strict):
    headline: str = Field(min_length=1, max_length=80)
    did_well: list[str] = Field(max_length=3)
    to_practice: list[PracticeTip] = Field(max_length=3)
    measurement_note: str = Field(min_length=1, max_length=200)


MEASUREMENT_LIMIT = "카메라로 추정한 값이라 실제 움직임과 다를 수 있어요."

# 통증으로 중지한 세션: LLM을 부르지 않고 상담을 권한다(SPEC 12장).
PAIN_REPORT = ReportContent(
    headline="운동 중에 아파서 멈춘 기록이에요",
    did_well=["아플 때 바로 멈춘 것은 좋은 선택이에요."],
    to_practice=[],
    measurement_note=(
        "통증이 계속되거나 심해지면 운동을 쉬고 의사와 상담하세요. "
        "이 서비스는 의료기기가 아니며 통증의 원인을 알 수 없어요."
    ),
)


def template_report(facts: dict[str, Any]) -> ReportContent:
    exercises: list[dict[str, Any]] = facts["exercises"]
    if not exercises:
        return ReportContent(
            headline="기록된 반복이 없어요",
            did_well=[],
            to_practice=[],
            measurement_note=(
                f"몸 전체가 화면에 보이는지 확인한 뒤 다시 해 보세요. {MEASUREMENT_LIMIT}"
            ),
        )
    if len(exercises) == 1:
        e = exercises[0]
        headline = f"{e['name']} {e['counted']}회를 마쳤어요"
    else:
        headline = f"{facts['exercise_count']}가지 운동, 모두 {facts['total_counted']}회를 마쳤어요"

    did_well: list[str] = []
    for e in exercises:
        if e["reached_target_range"] > 0:
            did_well.append(
                f"{e['name']}: 목표 범위까지 간 반복이 {e['reached_target_range']}회예요."
            )
        if e["trend"] == "지난번보다 늘었음":
            did_well.append(f"{e['name']}: 지난번보다 움직임 범위가 늘었어요.")
    if not did_well:
        did_well.append("끝까지 운동 기록을 남겼어요.")

    to_practice = [
        PracticeTip(
            exercise_id=e["exercise_id"],
            tip=(
                f"“{e['cues'][0]['text']}” 안내가 {e['cues'][0]['count']}번 나왔어요. "
                "다음에는 이 점을 신경 써 보세요."
            ),
            based_on=e["cues"][0]["id"],
        )
        for e in exercises
        if e["cues"]
    ]

    unmeasured = [e for e in exercises if e["unmeasured"] > 0]
    if unmeasured:
        parts = ", ".join(f"{e['name']} {e['unmeasured']}회" for e in unmeasured)
        note = (
            f"{parts}는 몸이 가려지거나 화면을 벗어나 세지 못했어요. 카메라 위치를 확인해 주세요."
        )
    elif all(e["quality"] == "좋음" for e in exercises):
        note = "측정 품질이 좋았어요."
    else:
        note = "측정이 흔들린 반복이 있었어요. 밝은 곳에서 몸 전체가 보이게 해 주세요."
    return ReportContent(
        headline=headline,
        did_well=did_well[:3],
        to_practice=to_practice[:3],
        measurement_note=f"{note} {MEASUREMENT_LIMIT}",
    )
