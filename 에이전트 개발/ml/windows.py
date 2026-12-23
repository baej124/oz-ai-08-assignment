"""윈도우와 라벨 생성 (SPEC 6.6, 6.7).

윈도우를 미리 펼치면 메모리가 수 GB가 되므로, 분할 하나의 프레임을 한 배열에 이어 붙이고
윈도우는 끝 프레임 인덱스로만 기억한다. ``WindowSet.batch``가 필요할 때 잘라 준다.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from shared import dataset as ds
from shared.channels import FALL_HORIZON, INFER_STRIDE, SUSPECT_JOINTS, WINDOW
from shared.classes import FAULT_CLASSES, JOINT_FAULT_CLASSES
from shared.features import frames_to_channels

DT = 0.02
EXCLUDE = -1
_EPS = 1e-4

#: 주입 직후 학습에서 빼는 구간 (초)
FAULT_SETTLE_S = 0.2
#: 외란 라벨이 ``push``인 구간 끝 (초)
PUSH_LABEL_END_S = 1.0
#: 외란 뒤 넘어지지 않았을 때 빼는 구간 끝 (초)
PUSH_EXCLUDE_END_S = 2.5
FALL_HORIZON_S = FALL_HORIZON * DT

CACHE_VERSION = 1


def window_labels(
    t_end: float, fault_class: str, onset_t: float | None, fall_t: float | None
) -> tuple[int, int] | None:
    """윈도우 끝 시각 하나의 라벨을 정한다 (SPEC 6.7).

    Args:
        t_end: 윈도우 마지막 프레임 시각 (초).
        fault_class: 에피소드의 고장 클래스.
        onset_t: 실제 주입 시각. 정상이면 None.
        fall_t: 넘어진 시각. 넘어지지 않았으면 None.

    Returns:
        (고장 라벨, 낙상 라벨). 고장 라벨은 ``FAULT_CLASSES``의 인덱스이며 학습에서 뺄
        구간이면 ``EXCLUDE``. 낙상 이후라서 윈도우 자체를 버려야 하면 None.
    """
    if fall_t is not None and t_end >= fall_t - _EPS:
        return None
    fall = int(fall_t is not None and t_end < fall_t <= t_end + FALL_HORIZON_S + _EPS)
    if fault_class == "normal" or onset_t is None or t_end < onset_t - _EPS:
        return FAULT_CLASSES.index("normal"), fall
    dt = t_end - onset_t
    if dt < FAULT_SETTLE_S - _EPS:
        return EXCLUDE, fall
    if fault_class != "push":
        return FAULT_CLASSES.index(fault_class), fall
    if dt < PUSH_LABEL_END_S - _EPS:
        return FAULT_CLASSES.index("push"), fall
    if fall_t is not None or dt < PUSH_EXCLUDE_END_S - _EPS:
        return EXCLUDE, fall
    return FAULT_CLASSES.index("normal"), fall


@dataclass
class WindowSet:
    """분할 하나의 윈도우 모음.

    Attributes:
        frames: 이어 붙인 프레임 (총 프레임 수, 57) float32. 정규화 전.
        ends: 윈도우 끝 프레임의 ``frames`` 인덱스 (N,).
        episode: 윈도우가 속한 에피소드 번호 (N,).
        t_end: 윈도우 끝 시각 (N,).
        fault: 고장 라벨 (N,). ``EXCLUDE``는 분류 학습에서 뺀다.
        joint: 의심 관절 라벨 (N,). ``SUSPECT_JOINTS`` 인덱스, 해당 없으면 -1.
        fall: 낙상 라벨 (N,).
        pure_normal: 윈도우 안에 고장이 한 번도 없었으면 True (N,). 오토인코더 학습용.
        tilt: 윈도우 끝 프레임의 측정 기울기 (rad, N,). 단순 규칙 비교용.
        anomaly: 이상 라벨 (N,). 고장 라벨이 ``normal``이 아니고 제외 구간도 아니면 1,
            정상이면 0, 제외 구간이면 -1.
    """

    frames: np.ndarray
    ends: np.ndarray
    episode: np.ndarray
    t_end: np.ndarray
    fault: np.ndarray
    joint: np.ndarray
    fall: np.ndarray
    pure_normal: np.ndarray
    tilt: np.ndarray
    anomaly: np.ndarray

    def __len__(self) -> int:
        """윈도우 수."""
        return int(self.ends.shape[0])

    def batch(self, idx: np.ndarray) -> np.ndarray:
        """윈도우 여러 개를 (B, W, 57)로 잘라 준다.

        Args:
            idx: 윈도우 번호 배열.

        Returns:
            (len(idx), WINDOW, 57) float32.
        """
        offsets = np.arange(-WINDOW + 1, 1)
        return self.frames[self.ends[idx][:, None] + offsets[None, :]]

    def subset(self, mask: np.ndarray) -> WindowSet:
        """조건에 맞는 윈도우만 남긴 새 모음 (프레임은 공유)."""
        return WindowSet(
            self.frames,
            *(getattr(self, f)[mask] for f in _PER_WINDOW),
        )


_PER_WINDOW = (
    "ends", "episode", "t_end", "fault", "joint", "fall", "pure_normal", "tilt", "anomaly",
)  # fmt: skip


def measured_tilt(gravity: np.ndarray) -> np.ndarray:
    """측정 중력 방향으로 계산한 몸통 기울기 (rad)."""
    g = gravity / np.maximum(np.linalg.norm(gravity, axis=1, keepdims=True), 1e-9)
    return np.arccos(np.clip(-g[:, 2], -1.0, 1.0))


def build_windows(root: Path, episode_ids: list[int]) -> WindowSet:
    """에피소드 목록으로 윈도우 모음을 만든다.

    Args:
        root: 데이터셋 폴더.
        episode_ids: 사용할 에피소드 번호.

    Returns:
        윈도우 모음.
    """
    index = ds.read_index(root).set_index("episode_id")
    frames_list, cols = [], {f: [] for f in _PER_WINDOW}
    offset = 0
    for eid in episode_ids:
        row = index.loc[eid]
        a = ds.read_episode(root, int(eid))
        x = frames_to_channels(a)
        n = x.shape[0]
        onset = None if _isnan(row.onset_t) else float(row.onset_t)
        fall_t = None if _isnan(row.fall_t) else float(row.fall_t)
        active = a["fault_active"] > 0
        tilt = measured_tilt(a["gravity"])
        joint_lab = (
            SUSPECT_JOINTS.index(row.joint)
            if row.fault_class in JOINT_FAULT_CLASSES and isinstance(row.joint, str)
            else -1
        )
        # 윈도우 안에 고장이 시작됐는지: 누적합으로 빠르게 계산
        active_cum = np.concatenate([[0], np.cumsum(active)])
        for e in range(WINDOW - 1, n, INFER_STRIDE):
            t_end = float(a["t"][e])
            lab = window_labels(t_end, row.fault_class, onset, fall_t)
            if lab is None:
                continue
            fault, fall = lab
            pure = active_cum[e + 1] - active_cum[e + 1 - WINDOW] == 0
            cols["ends"].append(offset + e)
            cols["episode"].append(eid)
            cols["t_end"].append(t_end)
            cols["fault"].append(fault)
            cols["joint"].append(joint_lab if fault == FAULT_CLASSES.index(row.fault_class) else -1)
            cols["fall"].append(fall)
            cols["pure_normal"].append(bool(pure))
            cols["tilt"].append(float(tilt[e]))
            cols["anomaly"].append(-1 if fault == EXCLUDE else int(fault != 0))
        frames_list.append(x)
        offset += n
    dtypes = {
        "ends": np.int64, "episode": np.int32, "t_end": np.float32, "fault": np.int8,
        "joint": np.int8, "fall": np.int8, "pure_normal": bool, "tilt": np.float32,
        "anomaly": np.int8,
    }  # fmt: skip
    return WindowSet(
        np.concatenate(frames_list).astype(np.float32),
        *(np.asarray(cols[f], dtype=dtypes[f]) for f in _PER_WINDOW),
    )


def load_split(root: Path, split: str, use_cache: bool = True) -> WindowSet:
    """분할 하나의 윈도우를 읽는다. 처음 만들 때 ``root/cache``에 저장한다.

    Args:
        root: 데이터셋 폴더.
        split: ``train``, ``validation``, ``test``.
        use_cache: 캐시를 쓸지 여부.

    Returns:
        윈도우 모음.

    Raises:
        KeyError: 알 수 없는 분할일 때.
    """
    if split not in ds.SPLITS:
        raise KeyError(f"알 수 없는 분할: {split}")
    cache = root / "cache" / f"windows_{split}_v{CACHE_VERSION}.npz"
    if use_cache and cache.exists():
        z = np.load(cache)
        return WindowSet(z["frames"], *(z[f] for f in _PER_WINDOW))
    ws = build_windows(root, ds.read_splits(root)[split])
    if use_cache:
        cache.parent.mkdir(parents=True, exist_ok=True)
        np.savez(cache, frames=ws.frames, **{f: getattr(ws, f) for f in _PER_WINDOW})
    return ws


def _isnan(v: object) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))
