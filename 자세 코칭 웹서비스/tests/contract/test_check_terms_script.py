"""금지 표현 검사 스크립트가 실제 저장소와 임시 파일에서 기대대로 동작하는지 확인한다."""

import importlib.util
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[2]


def _script() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "check_terms", ROOT / "scripts" / "check_terms.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_repository_has_no_forbidden_terms() -> None:
    m = _script()
    targets = list(m.default_targets())
    assert any(p.name == "squat.yaml" for p in targets)
    assert m.scan(targets) == []


def test_reports_location(tmp_path: Path) -> None:
    m = _script()
    f = tmp_path / "cue.yaml"
    f.write_text("cue: 좋아요\ncue: 치료 효과\n", encoding="utf-8")
    (problem,) = m.scan([f], root=tmp_path)
    assert problem == "cue.yaml:2:6: 금지 표현 '치료'"


def test_test_files_are_excluded(tmp_path: Path) -> None:
    m = _script()
    src = tmp_path / "apps" / "web" / "src"
    src.mkdir(parents=True)
    (src / "a.test.ts").write_text("// 진단", encoding="utf-8")
    (src / "a.ts").write_text("// 진단", encoding="utf-8")
    names = [p.name for p in m.default_targets(tmp_path)]
    assert names == ["a.ts"]
