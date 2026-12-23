"""채널 순서, 관절 이름, 시뮬레이션 상수의 단일 정의.

학습과 서빙이 다른 순서를 쓰는 사고를 막기 위해 채널 순서는 이 파일에서만 정의한다
(SPEC 5장). 다른 모듈은 인덱스를 직접 쓰지 말고 이 파일의 이름과 함수를 쓴다.
"""

from __future__ import annotations

from typing import Final

# ---------------------------------------------------------------------------
# 다리와 관절
# ---------------------------------------------------------------------------

#: 시뮬레이터(정책) 다리 순서. SPEC 6.1: FR, FL, RR, RL.
SIM_LEGS: Final[tuple[str, ...]] = ("FR", "FL", "RR", "RL")

#: 화면 다리 순서. DESIGN 1장 원칙 2: 앞왼쪽, 앞오른쪽, 뒤왼쪽, 뒤오른쪽.
DISPLAY_LEGS: Final[tuple[str, ...]] = ("FL", "FR", "RL", "RR")

#: 다리 하나의 관절 순서 (몸통 쪽부터).
JOINT_PARTS: Final[tuple[str, ...]] = ("hip", "thigh", "calf")

#: 시뮬레이터 순서의 관절 12개. 예: ``FR_hip``.
JOINT_NAMES: Final[tuple[str, ...]] = tuple(
    f"{leg}_{part}" for leg in SIM_LEGS for part in JOINT_PARTS
)

#: 화면 순서의 관절 12개.
DISPLAY_JOINT_NAMES: Final[tuple[str, ...]] = tuple(
    f"{leg}_{part}" for leg in DISPLAY_LEGS for part in JOINT_PARTS
)

#: 고장 주입과 의심 관절 헤드의 대상. 허벅지와 무릎 8개 (SPEC 6.2), 시뮬레이터 순서.
SUSPECT_JOINTS: Final[tuple[str, ...]] = tuple(
    name for name in JOINT_NAMES if name.endswith(("_thigh", "_calf"))
)

#: ``home`` keyframe의 기본 관절각 :math:`q_0` (시뮬레이터 순서, rad).
DEFAULT_POSE: Final[tuple[float, ...]] = (
    0.1, 0.9, -1.8,
    -0.1, 0.9, -1.8,
    0.1, 0.9, -1.8,
    -0.1, 0.9, -1.8,
)  # fmt: skip


def mjcf_joint_name(joint: str) -> str:
    """관절 이름을 MJCF의 관절 이름으로 바꾼다.

    Args:
        joint: ``FR_hip`` 같은 관절 이름.

    Returns:
        ``FR_hip_joint`` 같은 MJCF 관절 이름. 액추에이터 이름은 ``joint`` 그대로다.

    Raises:
        KeyError: 알 수 없는 관절 이름일 때.
    """
    if joint not in JOINT_NAMES:
        raise KeyError(f"알 수 없는 관절: {joint}")
    return f"{joint}_joint"


def joint_index(joint: str) -> int:
    """관절 이름의 시뮬레이터 인덱스를 돌려준다.

    Args:
        joint: ``FR_hip`` 같은 관절 이름.

    Returns:
        0~11 사이의 인덱스.

    Raises:
        KeyError: 알 수 없는 관절 이름일 때.
    """
    try:
        return JOINT_NAMES.index(joint)
    except ValueError as exc:
        raise KeyError(f"알 수 없는 관절: {joint}") from exc


def to_display_order(values_by_sim_order: list | tuple, legs_only: bool = False) -> list:
    """시뮬레이터 순서 값을 화면 순서로 다시 배열한다.

    Args:
        values_by_sim_order: 관절 12개(또는 ``legs_only``이면 다리 4개) 값.
        legs_only: 다리 단위(4개) 값이면 True.

    Returns:
        화면 순서로 다시 배열한 리스트.

    Raises:
        ValueError: 길이가 맞지 않을 때.
    """
    src_names = SIM_LEGS if legs_only else JOINT_NAMES
    dst_names = DISPLAY_LEGS if legs_only else DISPLAY_JOINT_NAMES
    if len(values_by_sim_order) != len(src_names):
        raise ValueError(
            f"길이 {len(src_names)}가 필요하지만 {len(values_by_sim_order)}개를 받았다"
        )
    by_name = dict(zip(src_names, values_by_sim_order, strict=True))
    return [by_name[name] for name in dst_names]


# ---------------------------------------------------------------------------
# 시뮬레이션 상수 (SPEC 6.1)
# ---------------------------------------------------------------------------

SIM_DT: Final[float] = 0.004
CTRL_DT: Final[float] = 0.02
N_SUBSTEPS: Final[int] = 5
ACTION_SCALE: Final[float] = 0.5

#: 센서 노이즈 크기. 균등분포 ``uniform(-1, 1) * scale``.
NOISE_SCALES: Final[dict[str, float]] = {
    "joint_pos": 0.03,
    "joint_vel": 1.5,
    "gyro": 0.2,
    "gravity": 0.05,
    "linvel": 0.1,
}

#: 낙상 정의: 몸통 up 벡터 z < 0.5 또는 몸통 높이 < 0.15 m.
FALL_UP_Z_MIN: Final[float] = 0.5
FALL_HEIGHT_MIN: Final[float] = 0.15

#: 속도 명령 범위 (vx, vy, wz).
COMMAND_RANGES: Final[dict[str, tuple[float, float]]] = {
    "vx": (0.4, 1.2),
    "vy": (-0.3, 0.3),
    "wz": (-0.5, 0.5),
}

# ---------------------------------------------------------------------------
# 정책 입력 48차원 (SPEC 6.1)
# ---------------------------------------------------------------------------

POLICY_OBS_LAYOUT: Final[tuple[tuple[str, int], ...]] = (
    ("local_linvel", 3),
    ("gyro", 3),
    ("gravity", 3),
    ("joint_angles_minus_default", 12),
    ("joint_vel", 12),
    ("last_action", 12),
    ("command", 3),
)
POLICY_OBS_DIM: Final[int] = sum(dim for _, dim in POLICY_OBS_LAYOUT)


def policy_obs_slices() -> dict[str, slice]:
    """정책 입력 벡터에서 각 항목이 차지하는 구간을 돌려준다.

    Returns:
        항목 이름 → ``slice`` 사전.
    """
    out: dict[str, slice] = {}
    start = 0
    for name, dim in POLICY_OBS_LAYOUT:
        out[name] = slice(start, start + dim)
        start += dim
    return out


# ---------------------------------------------------------------------------
# 모델 입력 57채널 (SPEC 6.4)
# ---------------------------------------------------------------------------

#: 채널 그룹과 그 안의 이름. 그룹 순서가 곧 채널 순서다.
MODEL_CHANNEL_GROUPS: Final[tuple[tuple[str, tuple[str, ...]], ...]] = (
    ("q_dev", JOINT_NAMES),  # q - q0
    ("dq", JOINT_NAMES),  # 관절속도
    ("tau", JOINT_NAMES),  # 관절토크
    ("q_target_dev", JOINT_NAMES),  # q* - q0
    ("gyro", ("x", "y", "z")),
    ("gravity", ("x", "y", "z")),
    ("command", ("vx", "vy", "wz")),
)

#: ``그룹.이름`` 형식의 모델 채널 57개. 예: ``tau.FL_calf``.
MODEL_CHANNELS: Final[tuple[str, ...]] = tuple(
    f"{group}.{name}" for group, names in MODEL_CHANNEL_GROUPS for name in names
)
N_MODEL_CHANNELS: Final[int] = len(MODEL_CHANNELS)

#: 관절 단위로 묶을 수 있는 채널 그룹.
JOINT_CHANNEL_GROUPS: Final[tuple[str, ...]] = ("q_dev", "dq", "tau", "q_target_dev")


def channel_index(channel: str) -> int:
    """모델 채널 이름의 인덱스를 돌려준다.

    Args:
        channel: ``tau.FL_calf`` 같은 채널 이름.

    Returns:
        0~56 사이의 인덱스.

    Raises:
        KeyError: 알 수 없는 채널 이름일 때.
    """
    try:
        return MODEL_CHANNELS.index(channel)
    except ValueError as exc:
        raise KeyError(f"알 수 없는 채널: {channel}") from exc


def channels_for_joint(joint: str) -> tuple[int, ...]:
    """관절 하나에 속한 모델 채널 인덱스를 돌려준다 (근거 센서 집계용, SPEC 7.1).

    Args:
        joint: ``FL_calf`` 같은 관절 이름.

    Returns:
        해당 관절의 각도 편차·속도·토크·목표각 편차 채널 인덱스 4개.
    """
    joint_index(joint)  # 이름 검증
    return tuple(channel_index(f"{group}.{joint}") for group in JOINT_CHANNEL_GROUPS)


def channels_for_group(group: str) -> tuple[int, ...]:
    """채널 그룹 하나의 인덱스를 돌려준다.

    Args:
        group: ``gyro`` 같은 그룹 이름.

    Returns:
        그룹에 속한 채널 인덱스.

    Raises:
        KeyError: 알 수 없는 그룹일 때.
    """
    idx = tuple(i for i, ch in enumerate(MODEL_CHANNELS) if ch.split(".", 1)[0] == group)
    if not idx:
        raise KeyError(f"알 수 없는 채널 그룹: {group}")
    return idx


# ---------------------------------------------------------------------------
# 윈도우와 라벨 (SPEC 6.4, 6.5)
# ---------------------------------------------------------------------------

WINDOW: Final[int] = 64  # 1.28초
INFER_STRIDE: Final[int] = 5  # 0.1초
FALL_HORIZON: Final[int] = 50  # 1초
