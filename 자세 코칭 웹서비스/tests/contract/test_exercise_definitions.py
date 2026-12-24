"""운동 정의 YAML이 JSON Schema와 SPEC 4장의 규칙을 지키는지 확인한다."""

import copy
import json
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
EXERCISES = ROOT / "exercises"
SCHEMA: dict[str, Any] = json.loads((EXERCISES / "exercise.schema.json").read_text("utf-8"))
FILES = sorted(EXERCISES.glob("*.yaml"))


def _load(path: Path) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load(path.read_text("utf-8"))
    return data


def test_schema_itself_is_valid() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)


SPEC_EXERCISES = {"squat", "sit_to_stand", "split_lunge", "side_lunge", "knee_raise", "leg_raise"}


def test_all_six_spec_exercises_exist() -> None:
    assert {p.stem for p in FILES} == SPEC_EXERCISES


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_not_reviewed_until_expert_review(path: Path) -> None:
    assert _load(path)["reviewed"] is False


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_definition_matches_schema(path: Path) -> None:
    jsonschema.validate(_load(path), SCHEMA)


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.stem)
def test_file_name_matches_id_and_rule_ids_unique(path: Path) -> None:
    data = _load(path)
    assert data["id"] == path.stem
    ids = [r["id"] for r in data["rules"]]
    assert len(ids) == len(set(ids))


def test_schema_rejects_tolerance_below_measurement_error() -> None:
    data = copy.deepcopy(_load(EXERCISES / "squat.yaml"))
    data["rep"]["full_tolerance_deg"] = 5
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(data, SCHEMA)


def test_ratio_thresholds_only_for_pelvis_shift() -> None:
    squat = copy.deepcopy(_load(EXERCISES / "squat.yaml"))
    squat["rep"] = _load(EXERCISES / "side_lunge.yaml")["rep"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(squat, SCHEMA)
    lunge = copy.deepcopy(_load(EXERCISES / "side_lunge.yaml"))
    lunge["rep"] = _load(EXERCISES / "squat.yaml")["rep"]
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(lunge, SCHEMA)


def test_schema_rejects_unknown_field() -> None:
    data = copy.deepcopy(_load(EXERCISES / "squat.yaml"))
    data["auto_progression"] = True
    with pytest.raises(jsonschema.ValidationError):
        jsonschema.validate(data, SCHEMA)
