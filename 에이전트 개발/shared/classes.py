"""고장 클래스와 화면용 우리말 이름 (SPEC 6.2, DESIGN 7장)."""

from __future__ import annotations

from typing import Final, Literal

FaultClass = Literal["normal", "motor_weak", "joint_friction", "imu_bias", "push"]

#: 고장 분류 헤드의 클래스 순서.
FAULT_CLASSES: Final[tuple[str, ...]] = (
    "normal",
    "motor_weak",
    "joint_friction",
    "imu_bias",
    "push",
)

#: 관절 하나를 대상으로 하는 고장. 의심 관절 손실 마스크 :math:`m_t`가 1인 클래스.
JOINT_FAULT_CLASSES: Final[frozenset[str]] = frozenset({"motor_weak", "joint_friction"})

#: 고장 강도 범위 (SPEC 6.2).
SEVERITY_RANGES: Final[dict[str, tuple[float, float]]] = {
    "motor_weak": (0.5, 0.95),
    "joint_friction": (3.0, 15.0),
    "imu_bias": (0.15, 0.6),
    "push": (1.0, 4.0),
}

#: 고장 주입 시점 범위 (초).
FAULT_ONSET_RANGE: Final[tuple[float, float]] = (2.0, 6.0)

#: 에피소드 수 (SPEC 6.3).
EPISODES_PER_CLASS: Final[dict[str, int]] = {
    "normal": 600,
    "motor_weak": 350,
    "joint_friction": 350,
    "imu_bias": 350,
    "push": 350,
}

# ---------------------------------------------------------------------------
# 화면 문구 (DESIGN 7장). 코드 이름을 화면에 그대로 내보내지 않는다.
# ---------------------------------------------------------------------------

LEG_KO: Final[dict[str, str]] = {"FL": "앞왼쪽", "FR": "앞오른쪽", "RL": "뒤왼쪽", "RR": "뒤오른쪽"}
PART_KO: Final[dict[str, str]] = {"hip": "엉덩이", "thigh": "허벅지", "calf": "무릎"}
FAULT_KO: Final[dict[str, str]] = {
    "normal": "정상",
    "motor_weak": "모터 약화",
    "joint_friction": "관절 마찰 증가",
    "imu_bias": "자세 센서 오차",
    "push": "외부 충격",
}


def joint_label_ko(joint: str) -> str:
    """관절 이름을 화면용 우리말로 바꾼다.

    Args:
        joint: ``FL_calf`` 같은 관절 이름.

    Returns:
        ``앞왼쪽 무릎`` 같은 문구.

    Raises:
        KeyError: 다리나 관절 부위 이름을 모를 때.
    """
    leg, _, part = joint.partition("_")
    return f"{LEG_KO[leg]} {PART_KO[part]}"
