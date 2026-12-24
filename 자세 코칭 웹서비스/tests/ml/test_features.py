"""feat-v1 8채널 변환. 화면 쪽(features.ts)과 같은 공용 예제를 쓴다."""

import json
from pathlib import Path

import numpy as np
import pytest

from ml import features as F

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "features" / "feat-v1.json"
DOC = json.loads(FIXTURE.read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", DOC["cases"], ids=lambda c: c["name"])
def test_fixture_cases(case: dict[str, object]) -> None:
    p = np.array(case["joints"], dtype=np.float64)  # null → nan
    t = np.array(case["t"], dtype=np.float64)
    got = F.rep_features(p, t, str(case["exercise_id"]))
    if case["expected"] is None:
        assert got is None
        return
    assert got is not None and got.dtype == np.float32 and got.shape == (F.STEPS, F.CHANNELS)
    assert np.max(np.abs(got - np.array(case["expected"]))) <= DOC["tolerance"]
    _, side = F.channels(p, str(case["exercise_id"]))
    assert side == case["side"]


def test_fixture_header_matches_schema() -> None:
    assert DOC["schema"] == F.FEATURE_SCHEMA
    assert tuple(DOC["joints"]) == F.JOINTS8
    assert tuple(DOC["channels"]) == F.CHANNEL_NAMES


def _standing(frames: int = 20) -> np.ndarray:
    """곧게 선 사람: 왼쪽이 +X, 위가 +Y. 앞쪽은 left × up = −Z"""
    p = np.zeros((frames, 8, 3))
    p[:, 0] = [10, 150, 0]  # 왼어깨
    p[:, 1] = [-10, 150, 0]
    p[:, 2] = [10, 100, 0]  # 왼엉덩이
    p[:, 3] = [-10, 100, 0]
    p[:, 4] = [10, 55, 0]  # 무릎
    p[:, 5] = [-10, 55, 0]
    p[:, 6] = [10, 10, 0]  # 발목
    p[:, 7] = [-10, 10, 0]
    return p


def test_standing_pose_is_all_zero() -> None:
    s = F.frame_signals(_standing())
    for k in (
        "knee_l",
        "knee_r",
        "hip_l",
        "hip_r",
        "trunk_forward",
        "trunk_lateral",
        "pelvis_tilt",
        "shank_l",
    ):
        np.testing.assert_allclose(s[k], 0.0, atol=1e-9, err_msg=k)


def test_signs_of_lean_and_flexion() -> None:
    p = _standing(1)
    fwd = np.cross([1.0, 0, 0], [0, 1.0, 0])  # 앞쪽
    p[:, 0:2] += 20 * fwd  # 어깨가 앞으로 → 상체 앞 기울기 +
    p[:, 4] += 20 * fwd  # 왼무릎이 앞으로 → 왼쪽 무릎·엉덩관절 굽힘 +
    s = F.frame_signals(p)
    assert s["trunk_forward"][0] > 15
    assert s["knee_l"][0] > 20 and s["hip_l"][0] > 20
    assert abs(s["knee_r"][0]) < 1e-9
    assert s["shank_l"][0] > 0  # 정강이(발목→무릎)가 앞으로 기울면 +


def test_degenerate_hips_give_nan_and_are_dropped() -> None:
    p = _standing()
    p[3:5, 3] = p[3:5, 2]  # 두 엉덩이가 겹친 프레임: 좌우 방향을 알 수 없다
    s = F.frame_signals(p)
    assert np.isnan(s["trunk_forward"][3:5]).all()
    x = F.rep_features(p, np.arange(len(p)) / 30, "squat")
    assert x is not None and np.isfinite(x).all()


def test_moving_side_rules() -> None:
    n = 30
    z = np.zeros(n)
    bump = np.sin(np.linspace(0, np.pi, n)) * 60
    s = {"hip_l": z, "knee_l": z, "hip_r": bump, "knee_r": bump, "ankle_lead_l": z - 1}
    assert F.moving_side(s, "knee_raise") == "right"
    assert F.moving_side({**s, "hip_r": z, "knee_r": z}, "knee_raise") == "left"  # 같으면 왼쪽
    assert F.moving_side(s, "split_lunge") == "right"  # 오른발이 앞
    assert F.moving_side({**s, "ankle_lead_l": z + 1}, "split_lunge") == "left"


def test_unilateral_channels_mirror_signed_channels() -> None:
    p = _standing(10)
    p[:, 5, 2] -= np.linspace(0, 30, 10)  # 오른무릎을 앞으로(−Z)
    p[:, 0:2, 0] += np.linspace(0, 5, 10)[:, None]  # 어깨를 왼쪽으로
    ch, side = F.channels(p, "knee_raise")
    assert side == "right"
    s = F.frame_signals(p)
    np.testing.assert_allclose(ch[:, 0], s["knee_r"])
    np.testing.assert_allclose(ch[:, 1], s["knee_l"])
    np.testing.assert_allclose(
        ch[:, 5], -s["trunk_lateral"]
    )  # 오른쪽이 움직이면 좌우 부호를 뒤집는다
    ch_b, side_b = F.channels(p, "squat")
    assert side_b is None
    np.testing.assert_allclose(ch_b[:, 5], s["trunk_lateral"])


def test_resample_edges() -> None:
    ch = np.arange(20, dtype=float)[:, None].repeat(8, axis=1)
    t = np.arange(20) / 10
    out = F.resample(ch, t)
    assert out is not None and out.shape == (64, 8)
    assert out[0, 0] == 0 and out[-1, 0] == 19
    assert F.resample(ch[:7], t[:7]) is None  # 8프레임 미만
    assert F.resample(ch, np.zeros(20)) is None  # 시간 폭 0
    ch[2:15] = np.nan
    assert F.resample(ch, t) is None  # 남은 프레임 7개
