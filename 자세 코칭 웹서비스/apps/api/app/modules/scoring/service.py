"""자세 분류 모델의 섀도 모드 점수(SPEC 8.1).

반복과 함께 온 feat-v1 특징으로 P(올바름)을 계산해 model_scores에 shadow=true로 저장만 한다.
화면에는 쓰지 않는다. 모델이 없거나 계산할 수 없으면 건너뛰며, 반복 저장은 이 일과 상관없이 끝난다.

모델 묶음: models/pose-classifier/<버전>/metadata.json과 운동별 ONNX 파일
(python -m ml.export가 만든다).
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import uuid
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
import structlog
from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.modules.scoring.models import ModelScore

log = structlog.get_logger()

FEATURE_SCHEMA = "feat-v1"
STEPS, CHANNELS = 64, 8


@dataclass(frozen=True)
class Score:
    model_version: str
    score: float


def decode_features(features: dict[str, Any]) -> np.ndarray | None:
    """API가 검사한 특징(f32-base64, little-endian) → [64, 8] float32. 다른 형식이면 None"""
    shape = features.get("shape")
    if features.get("schema") != FEATURE_SCHEMA or list(shape or ()) != [STEPS, CHANNELS]:
        return None
    raw = base64.b64decode(features["data"])
    if len(raw) != STEPS * CHANNELS * 4:
        return None
    return np.frombuffer(raw, dtype="<f4").reshape(STEPS, CHANNELS).astype(np.float32)


class PoseScorer:
    """운동별 ONNX 모델을 처음 쓸 때 불러온다.

    파일의 SHA-256이 metadata.json과 다르면 쓰지 않는다.
    """

    def __init__(self, bundle_dir: Path) -> None:
        self.dir = bundle_dir
        self._lock = threading.Lock()
        self._sessions: dict[str, Any] = {}
        self.models: dict[str, dict[str, Any]] = {}
        meta_path = bundle_dir / "metadata.json"
        if not meta_path.is_file():
            log.warning("pose_model_bundle_missing", path=str(bundle_dir))
            return
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        if meta.get("feature_schema") != FEATURE_SCHEMA:
            log.warning("pose_model_schema_mismatch", schema=meta.get("feature_schema"))
            return
        self.models = dict(meta.get("models", {}))

    def _session(self, exercise_id: str) -> tuple[Any, str] | None:
        info = self.models.get(exercise_id)
        if info is None:
            return None
        with self._lock:
            sess = self._sessions.get(exercise_id)
            if sess is None:
                import onnxruntime as ort

                path = self.dir / str(info["file"])
                data = path.read_bytes() if path.is_file() else b""
                if hashlib.sha256(data).hexdigest() != info.get("sha256"):
                    log.warning("pose_model_hash_mismatch", exercise_id=exercise_id)
                    self.models.pop(exercise_id, None)
                    return None
                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 1
                opts.inter_op_num_threads = 1
                sess = ort.InferenceSession(data, opts, providers=["CPUExecutionProvider"])
                self._sessions[exercise_id] = sess
        return sess, str(info["model_version"])

    def score(self, exercise_id: str, features: list[np.ndarray]) -> list[Score] | None:
        """features: [64, 8] 여러 개 → 같은 순서의 점수. 이 운동의 모델이 없으면 None"""
        found = self._session(exercise_id)
        if found is None or not features:
            return None
        sess, version = found
        x = np.stack(features).astype(np.float32)
        (p,) = sess.run(["p_correct"], {"features": x})
        out = np.asarray(p, dtype=np.float64).reshape(-1)
        if out.shape != (len(features),) or not np.isfinite(out).all():
            log.warning("pose_model_bad_output", exercise_id=exercise_id)
            return None
        return [Score(version, float(min(max(v, 0.0), 1.0))) for v in out]


@lru_cache
def get_scorer() -> PoseScorer:
    return PoseScorer(get_settings().pose_model_dir)


async def save_shadow_scores(
    db: AsyncSession,
    org_id: uuid.UUID,
    exercise_id: str,
    reps: list[tuple[uuid.UUID, dict[str, Any]]],
) -> int:
    """(반복 ID, 특징) → model_scores에 섀도 점수 저장. 저장한 개수를 돌려준다.

    어떤 문제가 있어도 예외를 밖으로 내지 않는다. DB 쓰기는 저장점 안에서 하므로
    이 부분이 되돌려져도 반복 저장 트랜잭션은 그대로 남는다.
    """
    try:
        rows = [(rid, x) for rid, f in reps if (x := decode_features(f)) is not None]
        scores = get_scorer().score(exercise_id, [x for _, x in rows]) if rows else None
        if not scores:
            return 0
        async with db.begin_nested():
            await db.execute(
                insert(ModelScore),
                [
                    {
                        "id": uuid.uuid4(),
                        "org_id": org_id,
                        "rep_id": rid,
                        "model_version": sc.model_version,
                        "score": sc.score,
                        "shadow": True,
                    }
                    for (rid, _), sc in zip(rows, scores, strict=True)
                ],
            )
        return len(scores)
    except Exception as exc:  # 섀도 점수는 반복 저장을 막지 않는다
        log.warning("pose_shadow_score_skipped", exercise_id=exercise_id, error=type(exc).__name__)
        return 0


async def shadow_summary(
    db: AsyncSession, rep_ids_by_key: dict[uuid.UUID, list[uuid.UUID]]
) -> dict[uuid.UUID, dict[str, Any]]:
    """묶음(세션)마다 섀도 점수의 개수, 평균, 모델 판. 코치 화면의 "시험 중인 기능" 구역에만 쓴다.

    점수가 없는 묶음은 결과에 넣지 않는다.
    """
    all_ids = [r for ids in rep_ids_by_key.values() for r in ids]
    if not all_ids:
        return {}
    rows = (
        await db.execute(
            select(ModelScore.rep_id, ModelScore.score, ModelScore.model_version).where(
                ModelScore.rep_id.in_(all_ids), ModelScore.shadow.is_(True)
            )
        )
    ).all()
    by_rep: dict[uuid.UUID, list[tuple[float, str]]] = {}
    for rep_id, score, version in rows:
        by_rep.setdefault(rep_id, []).append((score, version))
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for key, ids in rep_ids_by_key.items():
        found = [x for r in ids for x in by_rep.get(r, [])]
        if found:
            out[key] = {
                "scored_reps": len(found),
                "mean_p_correct": sum(s for s, _ in found) / len(found),
                "model_versions": sorted({v for _, v in found}),
            }
    return out
