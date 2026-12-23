"""저장소 안의 주요 경로. 모든 경로는 ``pathlib``으로 다룬다."""

from __future__ import annotations

from pathlib import Path
from typing import Final

ROOT: Final[Path] = Path(__file__).resolve().parent.parent

ASSETS_GO1: Final[Path] = ROOT / "assets" / "go1"
POLICY_ONNX: Final[Path] = ASSETS_GO1 / "policy_fp32.onnx"
SCENE_DIR: Final[Path] = ASSETS_GO1 / "scene"
SCENE_XML: Final[Path] = SCENE_DIR / "scene_mjx_feetonly_flat_terrain.xml"
SCENE_JSON: Final[Path] = SCENE_DIR / "scene.json"

ARTIFACTS: Final[Path] = ROOT / "artifacts"
SCENARIOS: Final[Path] = ROOT / "scenarios"
DATA: Final[Path] = ROOT / "data"

#: SPEC 3장에 적힌 정책 파일의 SHA-256.
POLICY_SHA256: Final[str] = "aa130f16ab72c314b5f93222696f0a77c896cef28a5f9efdd783bad515ed8922"
