"""DB 트랜잭션은 응답을 보내기 전에 커밋해야 한다(P8 부하 시험에서 찾은 경쟁 조건).

기본 scope("request")는 응답을 보낸 뒤 커밋한다. 그러면 화면이 201을 받고 바로 보낸
다음 요청이 아직 커밋되지 않은 세션을 못 찾아 404를 받을 수 있다.
"""

import re
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "app"
USE = re.compile(r"Depends\(\s*get_db\b([^)]*)\)")


def test_every_get_db_dependency_commits_before_response() -> None:
    uses = []
    for path in APP.rglob("*.py"):
        for m in USE.finditer(path.read_text(encoding="utf-8")):
            uses.append((path.name, m.group(1)))
    assert len(uses) >= 7
    for name, args in uses:
        assert re.search(r"scope\s*=\s*\"function\"", args), name
