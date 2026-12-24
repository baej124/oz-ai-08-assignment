"""회원·코치에게 보이는 파일에서 금지 표현을 찾는다(SPEC 2장, DESIGN 9장).

실행: python scripts/check_terms.py            (저장소 루트에서)
      python scripts/check_terms.py 파일 ...   (지정한 파일만)
찾으면 위치를 출력하고 종료 코드 1을 돌려준다.

검사 대상은 화면 코드, 운동 정의, 서버 코드다. 테스트 파일과 목록을 정의한 wording.py는
금지 표현을 일부러 담고 있으므로 제외한다. 주석도 검사하므로 주석에서도 쓰지 않는다.
"""

import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

from app.core.wording import find_forbidden

ROOT = Path(__file__).resolve().parent.parent

INCLUDE: tuple[str, ...] = (
    "exercises/**/*.yaml",
    "apps/web/index.html",
    "apps/web/src/**/*.ts",
    "apps/web/src/**/*.tsx",
    "apps/web/src/**/*.css",
    "apps/web/src/**/*.json",
    "apps/api/app/**/*.py",
)
EXCLUDE_SUFFIXES: tuple[str, ...] = (".test.ts", ".test.tsx", ".spec.ts", ".spec.tsx")
EXCLUDE_FILES: frozenset[str] = frozenset({"apps/api/app/core/wording.py"})


def default_targets(root: Path = ROOT) -> Iterator[Path]:
    seen: set[Path] = set()
    for pattern in INCLUDE:
        for path in sorted(root.glob(pattern)):
            rel = path.relative_to(root).as_posix()
            if path in seen or rel in EXCLUDE_FILES or rel.endswith(EXCLUDE_SUFFIXES):
                continue
            seen.add(path)
            yield path


def scan(paths: Iterable[Path], root: Path = ROOT) -> list[str]:
    problems: list[str] = []
    for path in paths:
        text = path.read_text(encoding="utf-8")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for f in find_forbidden(line):
                try:
                    shown = path.relative_to(root).as_posix()
                except ValueError:
                    shown = path.as_posix()
                problems.append(f"{shown}:{lineno}:{f.start + 1}: 금지 표현 '{f.term}'")
    return problems


def main(argv: list[str]) -> int:
    paths = [Path(a).resolve() for a in argv] if argv else list(default_targets())
    problems = scan(paths)
    for p in problems:
        print(p)
    print(f"검사한 파일 {len(paths)}개, 금지 표현 {len(problems)}건")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    raise SystemExit(main(sys.argv[1:]))
