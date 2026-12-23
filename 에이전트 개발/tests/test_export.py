"""ONNX 변환 테스트: PyTorch와 출력 오차 1e-4 이하 (PLAN P4)."""

import numpy as np
import pytest
import torch

from ml.evaluate import event_opens
from ml.models import ConvAutoencoder, MonitorModel, MultiTaskTCN, Normalizer, example_input
from shared.paths import ARTIFACTS, DATA

ONNX = ARTIFACTS / "monitor.onnx"


def test_untrained_model_roundtrip(tmp_path):
    """학습 전 모델로도 변환 경로가 맞는지 확인한다 (정규화 포함)."""
    from ml.export import export_onnx, max_abs_error, session

    torch.manual_seed(0)
    ae, tcn = ConvAutoencoder(), MultiTaskTCN()
    norm = Normalizer(torch.randn(57), torch.rand(57) + 0.5)
    ae.norm.load_state_dict(norm.state_dict())
    tcn.norm.load_state_dict(norm.state_dict())
    model = MonitorModel(ae, tcn).eval()
    path = tmp_path / "m.onnx"
    export_onnx(model, path)
    sess = session(path)
    for batch in (1, 4, 7):  # 배치 크기 가변
        x = example_input(batch).numpy()
        err = max_abs_error(model, sess, x)
        assert max(err.values()) <= 1e-4, err
    out = sess.run(None, {"x": example_input(3).numpy()})
    assert np.allclose(out[2].sum(1), 1.0, atol=1e-5)  # 고장 확률 합 1
    assert ((out[4] >= 0) & (out[4] <= 1)).all()


@pytest.mark.skipif(not ONNX.exists(), reason="artifacts/monitor.onnx가 아직 없다")
def test_trained_onnx_matches_torch_on_real_windows():
    from ml.export import build_monitor, max_abs_error, session
    from ml.windows import load_split

    model = build_monitor(ARTIFACTS)
    sess = session(ONNX)
    ws = load_split(DATA / "v2", "test")
    idx = np.random.default_rng(1).choice(len(ws), 128, replace=False)
    err = max_abs_error(model, sess, ws.batch(np.sort(idx)))
    assert max(err.values()) <= 1e-4, err


def test_event_rule_consecutive_and_close():
    t = np.arange(0, 6, 0.1)
    above = np.zeros_like(t, dtype=bool)
    above[10:12] = True  # 2회 연속: 열리지 않음
    above[20:23] = True  # 3회 연속: 2.2초에 열림
    above[30:33] = True  # 열린 상태에서 2초가 안 지났으므로 같은 이벤트
    above[56:59] = True  # 3.3초부터 2초 넘게 조용했으므로 새 이벤트
    opens = event_opens(t, above, 3)
    assert opens == pytest.approx([2.2, 5.8])
