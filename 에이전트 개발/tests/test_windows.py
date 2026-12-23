"""윈도우·라벨 테스트 (SPEC 6.6, 6.7)."""

import numpy as np
import pytest

from ml.windows import EXCLUDE, build_windows, load_split, window_labels
from shared import dataset as ds
from shared.channels import MODEL_CHANNELS, WINDOW
from shared.classes import FAULT_CLASSES
from shared.features import frames_to_channels
from shared.paths import DATA

N = FAULT_CLASSES.index("normal")
MW = FAULT_CLASSES.index("motor_weak")
PUSH = FAULT_CLASSES.index("push")
V2 = DATA / "v2"


@pytest.mark.parametrize(
    ("t", "expected"),
    [
        (2.9, N),  # 주입 전
        (3.0, EXCLUDE),  # 주입 직후 0~0.2초는 제외
        (3.18, EXCLUDE),
        (3.2, MW),  # 0.2초가 지나면 해당 클래스
        (9.0, MW),
    ],
)
def test_fault_boundaries(t, expected):
    assert window_labels(t, "motor_weak", 3.0, None) == (expected, 0)


@pytest.mark.parametrize(
    ("t", "expected"),
    [
        (3.1, EXCLUDE),
        (3.2, PUSH),  # 0.2~1.0초만 push
        (3.98, PUSH),
        (4.0, EXCLUDE),  # 넘어지지 않았다면 1.0~2.5초는 제외
        (5.48, EXCLUDE),
        (5.5, N),  # 이후는 normal
    ],
)
def test_push_boundaries(t, expected):
    assert window_labels(t, "push", 3.0, None)[0] == expected


def test_fall_label_and_after_fall():
    # y_t = 1[t_fall in (t, t+1]]
    assert window_labels(5.0, "motor_weak", 3.0, 6.0) == (MW, 1)
    assert window_labels(4.98, "motor_weak", 3.0, 6.0) == (MW, 0)
    assert window_labels(5.98, "motor_weak", 3.0, 6.0) == (MW, 1)
    assert window_labels(6.0, "motor_weak", 3.0, 6.0) is None  # 낙상 이후 제외
    # 외란 뒤 넘어진 에피소드는 1초 이후 제외 (normal로 돌아가지 않음)
    assert window_labels(6.0, "push", 3.0, 8.0)[0] == EXCLUDE
    assert window_labels(2.0, "normal", None, None) == (N, 0)


def test_channels_order():
    n = 3
    fields = {
        "q": np.full((n, 12), 1.0), "dq": np.full((n, 12), 2.0), "tau": np.full((n, 12), 3.0),
        "q_target": np.full((n, 12), 4.0), "gyro": np.full((n, 3), 5.0),
        "gravity": np.full((n, 3), 6.0), "command": np.full((n, 3), 7.0),
    }  # fmt: skip
    x = frames_to_channels(fields)
    assert x.shape == (n, 57)
    i = MODEL_CHANNELS.index
    assert x[0, i("q_dev.FR_hip")] == pytest.approx(1.0 - 0.1)
    assert x[0, i("q_dev.FR_calf")] == pytest.approx(1.0 + 1.8)
    assert x[0, i("tau.RL_thigh")] == 3.0
    assert x[0, i("q_target_dev.FL_hip")] == pytest.approx(4.0 + 0.1)
    assert x[0, i("command.wz")] == 7.0
    with pytest.raises(ValueError):
        frames_to_channels({**fields, "gyro": np.zeros((n, 2))})


def test_windows_from_tiny_dataset(tmp_path):
    pytest.importorskip("mujoco")
    from sim.generate import generate

    assert generate(6, tmp_path, seed=2, workers=1) == 0
    index = ds.read_index(tmp_path)
    ws = build_windows(tmp_path, index.episode_id.tolist())
    assert len(ws) > 0
    b = ws.batch(np.arange(min(8, len(ws))))
    assert b.shape[1:] == (WINDOW, 57)
    # 윈도우 끝 프레임은 해당 에피소드 안에 있고 0.1초 간격
    for eid in index.episode_id:
        t = ws.t_end[ws.episode == eid]
        assert np.allclose(np.diff(t), 0.1, atol=1e-4)
        assert t[0] == pytest.approx((WINDOW - 1) * 0.02, abs=1e-4)
    # 순수 정상 윈도우에는 고장 라벨이 없다
    assert (ws.fault[ws.pure_normal] == N).all()


@pytest.mark.skipif(not (V2 / ds.INDEX_FILE).exists(), reason="data/v2가 아직 없다")
def test_no_episode_shared_between_splits():
    """같은 에피소드의 윈도우가 두 분할에 들어가면 실패해야 한다 (SPEC 6.5)."""
    eps = {s: set(np.unique(load_split(V2, s).episode).tolist()) for s in ds.SPLITS}
    assert eps["train"].isdisjoint(eps["validation"])
    assert eps["train"].isdisjoint(eps["test"])
    assert eps["validation"].isdisjoint(eps["test"])
    splits = ds.read_splits(V2)
    for s in ds.SPLITS:
        assert eps[s] <= set(splits[s])
