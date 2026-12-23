"""고장 주입 (SPEC 6.2).

고장은 두 종류로 나뉜다.

* 모델 고장(``motor_weak``, ``joint_friction``): 주입 시점에 ``MjModel`` 파라미터를 바꾼다.
* 신호·상태 고장(``imu_bias``, ``push``): 측정된 중력 방향에 편향을 더하거나, 주입 순간
  몸통 수평 속도를 바꾼다.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass

import mujoco
import numpy as np

from shared.channels import SUSPECT_JOINTS, joint_index, mjcf_joint_name
from shared.classes import FAULT_CLASSES, FAULT_ONSET_RANGE, SEVERITY_RANGES

#: 자유관절의 속도 차원 수. 관절 dof는 그 뒤부터 시작한다.
_FREE_NV = 6


@dataclass(frozen=True)
class FaultSpec:
    """주입할 고장 하나.

    Attributes:
        kind: 고장 클래스. ``normal``이면 아무것도 하지 않는다.
        severity: 강도 :math:`s`. 단위는 클래스마다 다르다 (SPEC 6.2).
        onset_t: 주입 시점 (초).
        joint: 대상 관절 (``motor_weak``, ``joint_friction``만).
        angle: 수평 방향 (rad, ``imu_bias``, ``push``만).
    """

    kind: str = "normal"
    severity: float = 0.0
    onset_t: float = math.inf
    joint: str | None = None
    angle: float = 0.0

    def __post_init__(self) -> None:
        """값을 검증한다."""
        if self.kind not in FAULT_CLASSES:
            raise ValueError(f"알 수 없는 고장 종류: {self.kind}")
        if self.kind in ("motor_weak", "joint_friction"):
            if self.joint not in SUSPECT_JOINTS:
                raise ValueError(f"{self.kind}의 대상 관절은 허벅지·무릎이어야 한다: {self.joint}")
        if self.kind == "motor_weak" and not 0.0 <= self.severity < 1.0:
            raise ValueError(f"motor_weak 강도는 [0, 1) 범위여야 한다: {self.severity}")

    @property
    def is_fault(self) -> bool:
        """정상이 아니면 True."""
        return self.kind != "normal"

    def to_dict(self) -> dict:
        """JSON으로 저장할 수 있는 사전으로 바꾼다."""
        d = asdict(self)
        if math.isinf(d["onset_t"]):
            d["onset_t"] = None
        return d


def sample_fault(kind: str, rng: np.random.Generator) -> FaultSpec:
    """SPEC 6.2의 범위에서 고장 하나를 무작위로 뽑는다.

    Args:
        kind: 고장 클래스.
        rng: 난수 생성기.

    Returns:
        뽑힌 고장.
    """
    if kind == "normal":
        return FaultSpec()
    lo, hi = SEVERITY_RANGES[kind]
    severity = float(rng.uniform(lo, hi))
    onset_t = float(rng.uniform(*FAULT_ONSET_RANGE))
    joint = str(rng.choice(SUSPECT_JOINTS)) if kind in ("motor_weak", "joint_friction") else None
    angle = float(rng.uniform(-math.pi, math.pi))
    return FaultSpec(kind=kind, severity=severity, onset_t=onset_t, joint=joint, angle=angle)


class FaultInjector:
    """에피소드 하나 동안 고장을 주입하고, 끝나면 모델을 원래대로 돌린다."""

    def __init__(self, model: mujoco.MjModel, spec: FaultSpec) -> None:
        """주입기를 만든다.

        Args:
            model: 고장을 주입할 모델. 모델 고장은 이 객체를 직접 바꾼다.
            spec: 주입할 고장.
        """
        self.model = model
        self.spec = spec
        self.active = False
        self._saved: dict[str, np.ndarray] = {}
        self._act_id: int | None = None
        self._dof_id: int | None = None
        if spec.joint is not None:
            self._act_id = joint_index(spec.joint)
            jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, mjcf_joint_name(spec.joint))
            self._dof_id = int(model.jnt_dofadr[jid])
            assert self._dof_id == _FREE_NV + self._act_id, "관절 dof 순서가 예상과 다르다"

    def update(self, data: mujoco.MjData, t: float) -> bool:
        """시각 ``t``에 주입 조건을 확인하고, 처음 조건을 만족하면 고장을 건다.

        Args:
            data: 시뮬레이션 상태. ``push``는 여기의 속도를 바꾼다.
            t: 현재 시각 (초).

        Returns:
            이번 호출에서 고장을 주입했으면 True.
        """
        if self.active or not self.spec.is_fault or t + 1e-9 < self.spec.onset_t:
            return False
        self.active = True
        m, s = self.model, self.spec
        if s.kind == "motor_weak":
            a = self._act_id
            self._save("gainprm", m.actuator_gainprm[a].copy())
            self._save("biasprm", m.actuator_biasprm[a].copy())
            self._save("forcerange", m.actuator_forcerange[a].copy())
            k = 1.0 - s.severity
            m.actuator_gainprm[a, 0] *= k
            m.actuator_biasprm[a, 1] *= k
            m.actuator_forcerange[a] *= k
        elif s.kind == "joint_friction":
            d = self._dof_id
            self._save("frictionloss", np.array(m.dof_frictionloss[d]))
            self._save("damping", np.array(m.dof_damping[d]))
            m.dof_frictionloss[d] += s.severity
            m.dof_damping[d] += 0.2 * s.severity
        elif s.kind == "push":
            data.qvel[0] += s.severity * math.cos(s.angle)
            data.qvel[1] += s.severity * math.sin(s.angle)
        return True

    def bias_gravity(self, gravity: np.ndarray) -> np.ndarray:
        """측정된 중력 방향에 IMU 편향을 더한다. 편향이 없으면 그대로 돌려준다.

        Args:
            gravity: 몸통(IMU) 좌표계의 중력 방향 측정값 (3,).

        Returns:
            편향이 더해진 값 (3,).
        """
        if not (self.active and self.spec.kind == "imu_bias"):
            return gravity
        out = gravity.copy()
        out[0] += self.spec.severity * math.cos(self.spec.angle)
        out[1] += self.spec.severity * math.sin(self.spec.angle)
        return out

    def restore(self) -> None:
        """모델 파라미터를 주입 전 값으로 되돌린다."""
        m = self.model
        if "gainprm" in self._saved:
            a = self._act_id
            m.actuator_gainprm[a] = self._saved["gainprm"]
            m.actuator_biasprm[a] = self._saved["biasprm"]
            m.actuator_forcerange[a] = self._saved["forcerange"]
        if "frictionloss" in self._saved:
            d = self._dof_id
            m.dof_frictionloss[d] = self._saved["frictionloss"]
            m.dof_damping[d] = self._saved["damping"]
        self._saved.clear()
        self.active = False

    def _save(self, key: str, value: np.ndarray) -> None:
        self._saved[key] = value
