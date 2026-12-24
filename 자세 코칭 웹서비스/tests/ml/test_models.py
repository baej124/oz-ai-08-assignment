"""비교 모델과 ONNX 변환. 원본 데이터 없이 합성 데이터로 돈다."""

import json
from pathlib import Path

import numpy as np
import pytest

from ml import export as E
from ml import features as F
from ml import models as M

ROOT = Path(__file__).resolve().parents[2]
EXERCISES = sorted(p.stem for p in (ROOT / "exercises").glob("*.yaml"))


def _data(n: int = 60, seed: int = 0) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """올바른 동작(y=1)은 상체 앞 기울기가 작고, 잘못된 동작은 크게 기운다."""
    rng = np.random.default_rng(seed)
    y = (np.arange(n) % 2).astype(np.int8)
    t = np.linspace(0, np.pi, F.STEPS)
    x = rng.normal(0, 2, size=(n, F.STEPS, F.CHANNELS))
    x[:, :, M.KNEE_A] += 90 * np.sin(t)
    x[:, :, M.TRUNK_FWD] += np.where(y[:, None] == 1, 5, 35) * np.sin(t)
    dur = rng.uniform(2, 4, n)
    return x.astype(np.float32), y, dur.astype(np.float32)


# 운동 정의 YAML에서 8채널로 옮길 수 있는 규칙과 임계값
EXPECTED_RULES = {
    "squat": {"trunk_lean": 15.0, "too_fast": 1.5},
    "knee_raise": {"trunk_upright": 15.0},
    "split_lunge": {"trunk_upright": 15.0, "too_fast": 1.5},
    "side_lunge": {"pelvis_tilt": 10.0},
    "sit_to_stand": {"trunk_lean": 30.0, "too_fast": 1.5},
    "leg_raise": {"knee_straight": 20.0, "trunk_upright": 15.0},
}


@pytest.mark.parametrize("sid", EXERCISES)
def test_rule_checks_read_yaml_thresholds(sid: str) -> None:
    assert {c.rule_id: c.threshold for c in M.rule_checks(sid)} == EXPECTED_RULES[sid]


def test_rules_model_margin() -> None:
    m = M.RulesModel("sit_to_stand")  # 상체 앞 기울기 +30, 반복 시간 1.5초
    x = np.zeros((3, F.STEPS, F.CHANNELS), dtype=np.float32)
    x[1, 10:, M.TRUNK_FWD] = 45  # 30을 1.5배 넘음
    dur = np.array([3.0, 3.0, 0.75], dtype=np.float32)  # 마지막은 너무 빠름
    np.testing.assert_allclose(m.margin(x, dur), [0.0, 1.5, 1.5])
    p = m.predict(x, dur)
    assert p[0] > 0.95 and p[1] < 0.5 and p[2] < 0.5
    m.fit(x, np.zeros(3, dtype=np.int8), dur)  # 학습하지 않는다


def test_rules_model_pelvis_uses_absolute_change() -> None:
    m = M.RulesModel("side_lunge")
    x = np.zeros((2, F.STEPS, F.CHANNELS), dtype=np.float32)
    x[0, 20:, M.PELVIS] = -20
    x[1, 20:, M.PELVIS] = 20
    np.testing.assert_allclose(m.margin(x, np.full(2, 3.0, dtype=np.float32)), [2.0, 2.0])


def test_summary_stats_layout() -> None:
    x, _, _ = _data(4)
    s = M.summary_stats(x)
    assert s.shape == (4, len(M.STAT_NAMES) * F.CHANNELS) and s.dtype == np.float32
    c = M.TRUNK_FWD
    k = F.CHANNELS
    np.testing.assert_allclose(s[:, 0 * k + c], x[:, :, c].mean(1), rtol=1e-6)
    np.testing.assert_allclose(s[:, 4 * k + c], np.ptp(x[:, :, c], axis=1), rtol=1e-6)
    np.testing.assert_allclose(s[:, 7 * k + c], x[:, :, c].argmax(1) / 63)
    np.testing.assert_allclose(s[:, 10 * k + c], x[:, 32, c])


def test_make_model_rejects_unknown() -> None:
    with pytest.raises(ValueError):
        M.make_model("svm", "squat")


@pytest.mark.parametrize("kind", ["lgbm", "cnn"])
def test_learned_models_separate_synthetic_data(kind: str) -> None:
    x, y, dur = _data(80)
    model = M.make_model(kind, "squat")
    model.fit(x[:60], y[:60], dur[:60])
    p = model.predict(x[60:], dur[60:])
    assert p.shape == (20,) and ((p >= 0) & (p <= 1)).all()
    assert ((p >= 0.5) == (y[60:] == 1)).mean() >= 0.9


@pytest.mark.parametrize("kind", ["lgbm", "cnn"])
def test_onnx_export_matches_python(kind: str, tmp_path: Path) -> None:
    x, y, dur = _data(80, seed=1)
    model = M.make_model(kind, "squat")
    model.fit(x, y, dur)
    path = tmp_path / "m.onnx"
    if isinstance(model, M.LgbmModel):
        import onnx

        onnx.save(E.lgbm_onnx(model), str(path))
    else:
        assert isinstance(model, M.CnnModel)
        E.cnn_onnx(model, path)
    ref = model.predict(x, dur)
    assert np.max(np.abs(E.ort_predict(path, x) - ref)) <= E.MAX_DIFF
    assert abs(E.ort_predict(path, x[:1])[0] - ref[0]) <= E.MAX_DIFF


def test_stats_graph_matches_numpy_with_ties() -> None:
    import onnx
    import onnxruntime as ort
    from onnx import TensorProto, helper

    x, _, _ = _data(5, seed=2)
    x[0, :, 3] = 7.0  # 모두 같은 값: 최대·최소 시점은 처음(0)
    nodes, inits = E._stats_nodes()
    g = helper.make_graph(
        nodes,
        "stats",
        [helper.make_tensor_value_info("features", TensorProto.FLOAT, ["N", F.STEPS, F.CHANNELS])],
        [helper.make_tensor_value_info("stats", TensorProto.FLOAT, ["N", 96])],
        initializer=inits,
    )
    model = helper.make_model(g, opset_imports=[helper.make_opsetid("", E.OPSET)])
    sess = ort.InferenceSession(model.SerializeToString(), providers=["CPUExecutionProvider"])
    onnx.checker.check_model(model)
    (got,) = sess.run(["stats"], {"features": x})
    np.testing.assert_allclose(got, M.summary_stats(x), rtol=1e-5, atol=1e-4)


# ── 저장소에 커밋된 모델 묶음 ────────────────────────────────────────────

BUNDLE = ROOT / "models" / "pose-classifier" / M.VERSION


def test_bundle_metadata_and_files() -> None:
    meta = json.loads((BUNDLE / "metadata.json").read_text(encoding="utf-8"))
    assert meta["feature_schema"] == F.FEATURE_SCHEMA and meta["shadow"] is True
    assert set(meta["models"]) == set(EXERCISES)
    for sid, mm in meta["models"].items():
        path = BUNDLE / mm["file"]
        assert E.sha256(path) == mm["sha256"], sid
        assert max(mm["max_abs_diff"], mm["max_abs_diff_batch1"]) <= E.MAX_DIFF
        assert mm["model_version"].startswith(f"pose-{M.VERSION}-{sid}-")


def test_bundle_models_follow_contract() -> None:
    import onnxruntime as ort

    x, _, _ = _data(3)
    for path in sorted(BUNDLE.glob("*.onnx")):
        sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        (inp,) = sess.get_inputs()
        (out,) = sess.get_outputs()
        assert (inp.name, out.name) == ("features", "p_correct")
        assert inp.shape[1:] == [F.STEPS, F.CHANNELS]
        (p,) = sess.run(None, {"features": x})
        assert p.shape == (3,) and np.isfinite(p).all() and ((p >= 0) & (p <= 1)).all()


def test_model_card_has_required_sections() -> None:
    card = (BUNDLE / "MODEL_CARD.md").read_text(encoding="utf-8")
    for heading in ("섀도 모드", "## 운동별 결과", "95% CI", "## 변환 오차", "## 한계", "| s10 |"):
        assert heading in card
