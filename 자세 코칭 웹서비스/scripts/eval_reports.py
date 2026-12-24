"""리포트 평가 사례 30개(tests/fixtures/reports)의 통과율을 잰다(SPEC 12장).

실행(저장소 루트): python scripts/eval_reports.py [--json 결과.json]

LLM 설정은 서버와 같은 환경 변수(LBC_LLM_MODE, LBC_LLM_BASE_URL, LBC_LLM_MODEL,
LBC_LLM_API_KEY)를 읽는다. 사례는 만든 측정값이라 회원 데이터가 아니므로, 외부 모드에서도
기관 허용·회원 동의가 있는 것으로 본다.
LLM을 설정하지 않으면 모든 사례가 템플릿으로 끝나고 LLM 통과율은 잴 수 없다(그렇게 출력한다).

- LLM 통과: LLM 결과가 형식·숫자·표현·근거 확인을 처음 또는 다시 시도에서 통과함
- 최종 확인: 회원에게 나가는 결과(LLM·템플릿·고정 문구)가 같은 확인을 모두 통과함
  (늘 30/30이어야 한다)
통증 중지 사례는 LLM을 부르지 않으므로 LLM 통과율 분모에서 뺀다.
"""

import argparse
import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.core.config import get_settings
from app.modules.reports.prompt import PROMPT_VERSION
from app.modules.reports.service import choose_route, report_for_facts
from app.modules.reports.validate import ReportRejected, check

ROOT = Path(__file__).resolve().parent.parent
CASES = ROOT / "tests" / "fixtures" / "reports"


async def run() -> tuple[list[dict[str, Any]], str, bool]:
    s = get_settings()
    route = choose_route(s, True, True)
    label = route.client.model if route.client else f"없음({route.reason})"
    rows: list[dict[str, Any]] = []
    for path in sorted(CASES.glob("case-*.json")):
        case = json.loads(path.read_text("utf-8"))
        g = await report_for_facts(case["facts"], route)
        try:
            check(g.content, case["facts"])
            final_ok, final_reason = True, None
        except ReportRejected as e:
            final_ok, final_reason = False, e.code
        rows.append(
            {
                "id": case["id"],
                "description": case["description"],
                "source": g.source,
                "reason": g.reason,
                "attempts": g.attempts,
                "final_ok": final_ok,
                "final_reason": final_reason,
                "content": g.content.model_dump(),
            }
        )
    return rows, label, route.client is not None


def report(rows: list[dict[str, Any]], model: str, llm_set: bool) -> str:
    asked = [r for r in rows if r["source"] != "fixed"]
    llm_ok = [r for r in asked if r["source"] == "llm"]
    first_try = [r for r in llm_ok if r["attempts"] == 1]
    final_ok = [r for r in rows if r["final_ok"]]
    reasons = Counter(r["reason"] for r in asked if r["source"] == "template")
    lines = [
        f"프롬프트 {PROMPT_VERSION} · 모델 {model} · 사례 {len(rows)}개",
        "",
        "| 사례 | 내용 | 결과 | 시도 | 최종 확인 |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        result = {"llm": "LLM 통과", "fixed": "고정 문구"}.get(
            r["source"], f"템플릿({r['reason']})"
        )
        final = "통과" if r["final_ok"] else f"거부({r['final_reason']})"
        lines.append(f"| {r['id']} | {r['description']} | {result} | {r['attempts']} | {final} |")
    lines += [
        "",
        "| 항목 | 값 |",
        "|---|---|",
        (
            f"| LLM 통과(통증 중지 제외) | {len(llm_ok)}/{len(asked)}"
            + (f" ({len(llm_ok) / len(asked):.0%})" if asked else "")
            + " |"
            if llm_set
            else "| LLM 통과(통증 중지 제외) | 잴 수 없음(LLM 설정 없음) |"
        ),
        f"| 그중 첫 시도 통과 | {len(first_try)}/{len(asked)} |"
        if llm_set
        else "| 그중 첫 시도 통과 | - |",
        "| 템플릿 대체 사유 | "
        f"{', '.join(f'{k} {v}' for k, v in reasons.most_common()) or '없음'} |",
        f"| 최종 확인 통과(회원에게 나가는 결과) | {len(final_ok)}/{len(rows)} |",
    ]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", type=Path, help="사례별 결과(리포트 내용 포함)를 저장할 파일")
    args = ap.parse_args()
    rows, model, llm_set = asyncio.run(run())
    print(report(rows, model, llm_set))
    if args.json:
        args.json.write_text(
            json.dumps(
                {"prompt_version": PROMPT_VERSION, "model": model, "cases": rows},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            "utf-8",
        )
    return 0 if all(r["final_ok"] for r in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
