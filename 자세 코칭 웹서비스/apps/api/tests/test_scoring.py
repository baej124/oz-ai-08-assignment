"""자세 분류 모델 섀도 모드(SPEC 8.1): 반복과 함께 온 특징으로 점수를 저장만 한다."""

import json
import shutil
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from sqlalchemy import text
from sqlalchemy.engine import Engine

from app.core.config import get_settings
from app.modules.scoring import service as scoring

from .conftest import Client, email, new_key
from .test_sessions import _features, open_set, rep

BUNDLE = get_settings().pose_model_dir
EXERCISES = ("squat", "knee_raise", "split_lunge", "side_lunge", "sit_to_stand", "leg_raise")


def test_decode_features_round_trip() -> None:
    vals = [float(i) for i in range(512)]
    x = scoring.decode_features(_features(vals))
    assert x is not None and x.shape == (64, 8) and x.dtype == np.float32
    assert x[1, 0] == 8.0  # 시점 우선(행 = 시점, 열 = 채널)
    assert scoring.decode_features({**_features(), "schema": "feat-v2"}) is None
    assert scoring.decode_features({**_features(), "shape": [32, 16]}) is None
    # API 검사를 거친 모양은 tuple이다
    assert scoring.decode_features({**_features(), "shape": (64, 8)}) is not None


def test_bundle_scores_every_exercise() -> None:
    scorer = scoring.PoseScorer(BUNDLE)
    assert set(scorer.models) == set(EXERCISES)
    x = np.zeros((64, 8), dtype=np.float32)
    for ex in EXERCISES:
        out = scorer.score(ex, [x, x + 1])
        assert out is not None and len(out) == 2, ex
        assert all(0.0 <= s.score <= 1.0 for s in out)
        assert out[0].model_version.startswith(f"pose-v1-{ex}-")
    assert scorer.score("push_up", [x]) is None
    assert scorer.score("squat", []) is None


def test_missing_bundle_and_changed_file_are_skipped(tmp_path: Path) -> None:
    assert scoring.PoseScorer(tmp_path).score("squat", [np.zeros((64, 8), np.float32)]) is None
    copy = tmp_path / "v1"
    shutil.copytree(BUNDLE, copy)
    (copy / "squat.onnx").write_bytes(b"changed")
    scorer = scoring.PoseScorer(copy)
    assert scorer.score("squat", [np.zeros((64, 8), np.float32)]) is None
    assert "squat" not in scorer.models
    meta = json.loads((copy / "metadata.json").read_text(encoding="utf-8"))
    meta["feature_schema"] = "feat-v0"
    (copy / "metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    assert scoring.PoseScorer(copy).models == {}


async def test_reps_with_features_get_shadow_scores(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine
) -> None:
    c: Client = await make_client(email("member1", "a"))
    _, set_id = await open_set(c, "squat")
    r = await c.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(1, features=_features()), rep(2), rep(3, features=_features([1.0] * 512))]},
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 200 and r.json() == {"saved": [1, 2, 3], "duplicates": []}
    assert "score" not in r.text  # 응답에는 넣지 않는다
    with owner_engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT r.seq, m.model_version, m.score, m.shadow, m.org_id = r.org_id "
                "FROM model_scores m JOIN reps r ON r.id = m.rep_id "
                "WHERE r.set_id = :s ORDER BY r.seq"
            ),
            {"s": set_id},
        ).all()
    assert [row[0] for row in rows] == [1, 3]  # 특징이 없는 반복은 점수가 없다
    for _, version, score, shadow, same_org in rows:
        assert version.startswith("pose-v1-squat-") and 0 <= score <= 1
        assert shadow is True and same_org is True


async def test_scoring_problem_does_not_block_saving(
    make_client: Any, demo: dict[str, Any], owner_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Broken:
        def score(self, exercise_id: str, features: list[Any]) -> None:
            raise RuntimeError("model unavailable")

    monkeypatch.setattr(scoring, "get_scorer", lambda: Broken())
    c: Client = await make_client(email("member1", "a"))
    _, set_id = await open_set(c, "squat")
    r = await c.post(
        f"/sets/{set_id}/reps:batch",
        {"reps": [rep(1, features=_features())]},
        headers={"Idempotency-Key": new_key()},
    )
    assert r.status_code == 200 and r.json()["saved"] == [1]
    with owner_engine.connect() as conn:
        n = conn.execute(
            text(
                "SELECT count(*) FROM model_scores m JOIN reps r ON r.id = m.rep_id "
                "WHERE r.set_id = :s"
            ),
            {"s": set_id},
        ).scalar_one()
    assert n == 0
