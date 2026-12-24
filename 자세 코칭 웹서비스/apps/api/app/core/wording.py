"""금지 표현 목록과 검사 함수.

SPEC 2장(의료 표방 금지)과 DESIGN 9장(평가하는 말 금지)의 용어다. 화면 문구, 음성, 운동 정의,
LLM 출력, 코치 메모가 모두 이 함수 하나로 검사받는다. 목록을 바꾸면 문서도 함께 고친다.
"""

import re
from dataclasses import dataclass

# 의료 표방 (SPEC 2장)
MEDICAL_TERMS: tuple[str, ...] = ("진단", "치료", "처방", "재활", "회복률", "환자")
# 평가하는 말 (DESIGN 9장)
JUDGEMENT_TERMS: tuple[str, ...] = ("비정상", "정상", "개선율", "실패", "틀림", "틀렸", "오답")

FORBIDDEN_TERMS: tuple[str, ...] = MEDICAL_TERMS + JUDGEMENT_TERMS

# 법적으로 꼭 필요한 안내문은 예외로 둔다. 지금은 없다.
ALLOWED_PHRASES: tuple[str, ...] = ()

_PATTERN = re.compile(
    "|".join(re.escape(t) for t in sorted(FORBIDDEN_TERMS, key=len, reverse=True))
)


@dataclass(frozen=True)
class Finding:
    term: str
    start: int


def find_forbidden(text: str) -> list[Finding]:
    """text 안의 금지 표현을 앞에서부터 찾는다."""
    masked = text
    for phrase in ALLOWED_PHRASES:
        masked = masked.replace(phrase, " " * len(phrase))
    return [Finding(m.group(0), m.start()) for m in _PATTERN.finditer(masked)]
