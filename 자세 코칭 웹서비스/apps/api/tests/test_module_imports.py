"""모듈 경계(SPEC 6.3): 모듈은 서로의 테이블을 직접 읽지 않고 공개된 service만 부른다."""

import ast
from pathlib import Path

MODULES = Path(__file__).resolve().parents[1] / "app" / "modules"


def _violations() -> list[str]:
    found: list[str] = []
    for path in MODULES.rglob("*.py"):
        own = path.relative_to(MODULES).parts[0]
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module] + [f"{node.module}.{a.name}" for a in node.names]
            elif isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            for name in names:
                parts = name.split(".")
                if parts[:2] != ["app", "modules"] or len(parts) < 3 or parts[2] == own:
                    continue
                # app.modules.<other> 또는 app.modules.<other>.service 만 허용
                if len(parts) == 3 or parts[3] == "service":
                    continue
                found.append(f"{path.relative_to(MODULES)}: {name}")
    return sorted(set(found))


def test_modules_use_only_public_services() -> None:
    assert _violations() == []
