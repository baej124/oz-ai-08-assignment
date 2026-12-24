import pytest

from app.core.wording import FORBIDDEN_TERMS, find_forbidden


@pytest.mark.parametrize("term", FORBIDDEN_TERMS)
def test_every_term_is_detected(term: str) -> None:
    assert [f.term for f in find_forbidden(f"오늘은 {term} 이야기")] == [term]


def test_longest_term_wins() -> None:
    assert [f.term for f in find_forbidden("비정상 동작")] == ["비정상"]


@pytest.mark.parametrize(
    "text",
    [
        "가능하면 조금만 더 내려가 볼게요",
        "이 서비스는 의료기기가 아니며 질병을 판단할 수 없습니다. "
        "통증이나 질환이 있으면 의사와 상담하세요.",
        "14회 중 12회 목표 도달",
        "측정 못 함",
    ],
)
def test_allowed_sentences_pass(text: str) -> None:
    assert find_forbidden(text) == []


def test_position_is_reported() -> None:
    (f,) = find_forbidden("무릎 재활 운동")
    assert (f.term, f.start) == ("재활", 3)
