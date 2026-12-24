"""8채널 반복 특징 feat-v1(SPEC 8.2). 화면(apps/web/src/engine/features.ts)과 같은 계산이다.

두 구현이 같은 결과를 내는지 공용 예제(tests/fixtures/features/feat-v1.json)로 양쪽에서 시험한다.
계산 규칙을 바꾸면 FEATURE_SCHEMA를 올리고 두 구현과 예제를 함께 바꾼다.

입력 규약: 관절 8개 [프레임, 8, 3], 순서 JOINTS8, +Y가 위인 오른손 좌표계(단위는 상관없다).
- UI-PRMD Kinect: 전신 좌표(cm)를 그대로 쓴다(+X 오른쪽, +Y 위, +Z 센서 쪽).
- MediaPipe 월드 좌표: (x, -y, -z)로 바꾼다(x축 기준 180° 회전, 거울 뒤집기가 아니다).

프레임마다 계산(도):
- 몸의 좌우 축 L: 오른쪽 → 왼쪽 엉덩이 벡터를 수평면에 투영해 정규화. 앞쪽 F = L × 위(U).
- 무릎 굽힘: 180° − ∠(엉덩이, 무릎, 발목). 엉덩관절 굽힘: 180° − ∠(어깨, 엉덩이, 무릎)(SPEC 7.2)
- 상체 앞뒤 기울기: 몸통 벡터(엉덩이 중심 → 어깨 중심)의 F-U 평면 각도. 앞으로 숙이면 +
- 상체 좌우 기울기: 몸통 벡터의 L-U 평면 각도. 왼쪽으로 기울면 +
- 골반 기울기: 엉덩이 선과 수평면의 각도. 왼쪽 엉덩이가 높으면 +
- 정강이 기울기: 정강이 벡터(발목 → 무릎)가 (위, 좌우) 평면에서 앞(F)으로 기운 각도(−90°~90°).
  무릎이 발목보다 앞이면 +. 평면 투영 각도(F-U)는 정강이가 옆으로 누우면 투영이 짧아져 값이 튀고
  다리를 들면 ±180°를 넘나들어, 경계가 없는 이 정의를 쓴다.

반복 1회 → [64, 8]:
- 한쪽 다리 운동의 움직이는 쪽(화면과 학습이 같은 규칙을 쓰도록 외부 표를 쓰지 않는다):
  - 런지(split_lunge): 앞다리. 그 반복에서 발목이 몸 앞쪽(F)에 평균적으로 더 나가 있는 쪽.
    런지는 앞뒤 다리가 모두 크게 굽어 굽힘 폭으로는 가를 수 없다.
  - 그 밖: 그 반복에서 엉덩관절 + 무릎 굽힘의 변화 폭이 큰 쪽.
- 채널: 0 무릎(가), 1 무릎(나), 2 엉덩관절(가), 3 엉덩관절(나), 4 상체 앞뒤, 5 상체 좌우,
  6 골반, 7 정강이.
  - 한쪽 운동: 가 = 움직이는 쪽, 나 = 반대쪽. 5·6은 움직이는 쪽으로 기울면 +. 7은 움직이는 쪽.
  - 양쪽 운동: 가 = 왼쪽, 나 = 오른쪽. 5·6은 위 정의 그대로. 7은 좌우 평균.
- 시간: 반복의 처음과 끝 사이를 64개 시점으로 나눠 선형 보간한다. 계산할 수 없는 프레임(NaN)은
  빼고 보간하며, 남은 프레임이 8개보다 적으면 특징을 만들지 않는다.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

FEATURE_SCHEMA = "feat-v1"
STEPS = 64
CHANNELS = 8
MIN_FRAMES = 8
JOINTS8 = (
    "left_shoulder",
    "right_shoulder",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
)
CHANNEL_NAMES = (
    "knee_a",
    "knee_b",
    "hip_a",
    "hip_b",
    "trunk_forward",
    "trunk_lateral",
    "pelvis_tilt",
    "shank",
)
# 한쪽 다리로 하는 운동(서비스 운동 id). 나머지는 양쪽 운동이다.
UNILATERAL = frozenset({"knee_raise", "split_lunge", "side_lunge", "leg_raise"})

_UP = np.array([0.0, 1.0, 0.0])
_LS, _RS, _LH, _RH, _LK, _RK, _LA, _RA = range(8)


def _flexion(a: Array, b: Array, c: Array) -> Array:
    u, v = a - b, c - b
    cos = (u * v).sum(-1) / (np.linalg.norm(u, axis=-1) * np.linalg.norm(v, axis=-1))
    return 180.0 - np.degrees(np.arccos(np.clip(cos, -1.0, 1.0)))


def _plane_angle(v: Array, axis: Array) -> Array:
    """벡터 v의 (axis, 위) 평면 안 각도. axis 쪽으로 기울면 +"""
    out: Array = np.degrees(np.arctan2((v * axis).sum(-1), (v * _UP).sum(-1)))
    return out


def _lean(v: Array, fwd: Array, left: Array) -> Array:
    """벡터 v가 (위, 좌우) 평면에서 앞으로 기운 각도(−90°~90°)"""
    up = (v * _UP).sum(-1)
    side = (v * left).sum(-1)
    out: Array = np.degrees(np.arctan2((v * fwd).sum(-1), np.hypot(up, side)))
    return out


def frame_signals(p: Array) -> dict[str, Array]:
    """[T, 8, 3] → 프레임별 신호(도). 몸의 좌우 축을 정할 수 없는 프레임은 NaN"""
    lat = p[:, _LH] - p[:, _RH]
    lat_h = lat - (lat @ _UP)[:, None] * _UP
    norm = np.linalg.norm(lat_h, axis=1)
    with np.errstate(invalid="ignore", divide="ignore"):
        left = np.where(norm[:, None] > 1e-9, lat_h / norm[:, None], np.nan)
    fwd = np.cross(left, _UP)
    trunk = (p[:, _LS] + p[:, _RS]) / 2 - (p[:, _LH] + p[:, _RH]) / 2
    return {
        "knee_l": _flexion(p[:, _LH], p[:, _LK], p[:, _LA]),
        "knee_r": _flexion(p[:, _RH], p[:, _RK], p[:, _RA]),
        "hip_l": _flexion(p[:, _LS], p[:, _LH], p[:, _LK]),
        "hip_r": _flexion(p[:, _RS], p[:, _RH], p[:, _RK]),
        "trunk_forward": _plane_angle(trunk, fwd),
        "trunk_lateral": _plane_angle(trunk, left),
        "pelvis_tilt": np.degrees(np.arctan2(lat @ _UP, norm)),
        "shank_l": _lean(p[:, _LK] - p[:, _LA], fwd, left),
        "shank_r": _lean(p[:, _RK] - p[:, _RA], fwd, left),
        # 왼발목이 오른발목보다 몸 앞쪽에 있는 거리(입력 단위). 런지의 앞다리 판정용
        "ankle_lead_l": ((p[:, _LA] - p[:, _RA]) * fwd).sum(-1),
    }


def _range(x: Array) -> float:
    x = x[np.isfinite(x)]
    return float(x.max() - x.min()) if len(x) else 0.0


def moving_side(s: dict[str, Array], exercise_id: str) -> str:
    """움직이는 쪽. 런지는 앞다리, 그 밖은 굽힘 변화 폭이 큰 쪽. 같으면 왼쪽"""
    if exercise_id == "split_lunge":
        lead = s["ankle_lead_l"][np.isfinite(s["ankle_lead_l"])]
        return "right" if len(lead) and float(lead.mean()) < 0 else "left"
    left = _range(s["hip_l"]) + _range(s["knee_l"])
    right = _range(s["hip_r"]) + _range(s["knee_r"])
    return "right" if right > left else "left"


def channels(p: Array, exercise_id: str) -> tuple[Array, str | None]:
    """[T, 8, 3] → ([T, 8] 채널, 움직이는 쪽 또는 None)"""
    s = frame_signals(p)
    if exercise_id in UNILATERAL:
        side = moving_side(s, exercise_id)
        a, b = ("l", "r") if side == "left" else ("r", "l")
        sign = 1.0 if side == "left" else -1.0
        cols = [
            s[f"knee_{a}"],
            s[f"knee_{b}"],
            s[f"hip_{a}"],
            s[f"hip_{b}"],
            s["trunk_forward"],
            sign * s["trunk_lateral"],
            sign * s["pelvis_tilt"],
            s[f"shank_{a}"],
        ]
        return np.stack(cols, axis=1), side
    cols = [
        s["knee_l"],
        s["knee_r"],
        s["hip_l"],
        s["hip_r"],
        s["trunk_forward"],
        s["trunk_lateral"],
        s["pelvis_tilt"],
        (s["shank_l"] + s["shank_r"]) / 2,
    ]
    return np.stack(cols, axis=1), None


def resample(ch: Array, t: Array) -> Array | None:
    """[T, C] (시각 t) → [64, C]. 계산할 수 없는 프레임은 뺀다."""
    ok = np.isfinite(ch).all(axis=1) & np.isfinite(t)
    if ok.sum() < MIN_FRAMES:
        return None
    ch, t = ch[ok], t[ok]
    if t[-1] <= t[0]:
        return None
    grid = np.linspace(t[0], t[-1], STEPS)
    return np.stack([np.interp(grid, t, ch[:, c]) for c in range(ch.shape[1])], axis=1)


def rep_features(p: Array, t: Array, exercise_id: str) -> Array | None:
    """반복 1회의 관절 8개 [T, 8, 3]와 시각 [T](초) → feat-v1 [64, 8] float32"""
    ch, _ = channels(p, exercise_id)
    out = resample(ch, t)
    return None if out is None else out.astype(np.float32)
