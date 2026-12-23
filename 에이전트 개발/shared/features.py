"""센서 기록 → 모델 입력 57채널 (SPEC 6.6).

학습(``ml``)과 서빙(``api``)이 같은 함수를 쓴다. 정규화는 여기서 하지 않고 ONNX 그래프
안에서 한다. 이 모듈은 numpy만 쓴다.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np

from shared.channels import DEFAULT_POSE, MODEL_CHANNEL_GROUPS, N_MODEL_CHANNELS

_Q0 = np.asarray(DEFAULT_POSE, dtype=np.float32)

#: 채널 그룹 → (로그 필드, 기본 자세를 뺄지 여부)
_GROUP_SOURCE: dict[str, tuple[str, bool]] = {
    "q_dev": ("q", True),
    "dq": ("dq", False),
    "tau": ("tau", False),
    "q_target_dev": ("q_target", True),
    "gyro": ("gyro", False),
    "gravity": ("gravity", False),
    "command": ("command", False),
}

#: 채널 조립에 필요한 로그 필드.
REQUIRED_FIELDS: tuple[str, ...] = tuple(dict.fromkeys(f for f, _ in _GROUP_SOURCE.values()))


def frames_to_channels(fields: Mapping[str, np.ndarray]) -> np.ndarray:
    """프레임별 센서 기록을 모델 채널 순서의 배열로 만든다.

    Args:
        fields: 필드 이름 → (프레임 수, 차원) 배열. 관절 필드는 시뮬레이터 순서.

    Returns:
        (프레임 수, 57) float32 배열.

    Raises:
        KeyError: 필요한 필드가 없을 때.
        ValueError: 모양이 맞지 않을 때.
    """
    parts = []
    n = None
    for group, names in MODEL_CHANNEL_GROUPS:
        field, minus_q0 = _GROUP_SOURCE[group]
        a = np.asarray(fields[field], dtype=np.float32)
        if a.ndim != 2 or a.shape[1] != len(names):
            raise ValueError(f"{field}의 모양 {a.shape}이 (N, {len(names)})이 아니다")
        if n is None:
            n = a.shape[0]
        elif a.shape[0] != n:
            raise ValueError(f"{field}의 프레임 수 {a.shape[0]}가 {n}과 다르다")
        parts.append(a - _Q0 if minus_q0 else a)
    out = np.concatenate(parts, axis=1)
    assert out.shape[1] == N_MODEL_CHANNELS
    return out
