"""서버의 OpenAPI 문서를 화면 쪽 파일로 내보낸다(SPEC 10).

    uv run python scripts/dump_openapi.py           # apps/web/src/api/openapi.json을 새로 쓴다
    uv run python scripts/dump_openapi.py --check   # 파일이 서버와 다르면 1로 끝난다(CI)

화면의 타입(schema.d.ts)은 이 파일에서 `npm run api:types`로 만든다.
DB나 Redis 없이 앱 객체만 만들어 문서를 뽑는다.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "apps" / "web" / "src" / "api" / "openapi.json"


def render() -> str:
    from app.main import create_app

    doc = create_app().openapi()
    return json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="다르면 쓰지 않고 1로 끝낸다")
    args = parser.parse_args()
    text = render()
    current = TARGET.read_text(encoding="utf-8") if TARGET.exists() else ""
    if args.check:
        if current != text:
            print(f"{TARGET.relative_to(ROOT)}이 서버와 다릅니다. 위 명령으로 다시 만드세요.")
            return 1
        print("OpenAPI 문서가 서버와 같습니다.")
        return 0
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    TARGET.write_text(text, encoding="utf-8", newline="\n")
    print(f"썼습니다: {TARGET.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
