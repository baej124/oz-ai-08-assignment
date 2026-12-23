"""시나리오 파일 읽기 (SPEC 11)."""

from __future__ import annotations

import json
import math
from pathlib import Path

from pydantic import BaseModel, Field, model_validator

from shared.classes import FAULT_CLASSES
from sim.faults import FaultSpec


class Dock(BaseModel):
    """충전소 한 칸."""

    slot: int
    x: float
    y: float


class MapSpec(BaseModel):
    """창고 지도."""

    width: float = Field(gt=0)
    height: float = Field(gt=0)
    docks: list[Dock]

    def contains(self, x: float, y: float, margin: float = 0.5) -> bool:
        """(x, y)가 벽에서 ``margin`` 이상 떨어진 지도 안이면 True."""
        return margin <= x <= self.width - margin and margin <= y <= self.height - margin


class StartPose(BaseModel):
    """시작 위치와 방향."""

    x: float
    y: float
    yaw: float = 0.0


class RobotSpec(BaseModel):
    """로봇 한 대의 설정."""

    id: str
    name: str
    dock_slot: int
    battery: float = Field(default=100.0, ge=0, le=100)
    start: StartPose
    patrol: list[tuple[float, float]] = Field(min_length=1)


class FaultEvent(BaseModel):
    """정해진 시각에 정해진 로봇에 넣을 고장."""

    robot_id: str
    at_s: float = Field(ge=0)
    kind: str
    severity: float
    joint: str | None = None
    angle: float = 0.0

    def to_spec(self) -> FaultSpec:
        """``sim.faults.FaultSpec``으로 바꾼다."""
        return FaultSpec(
            kind=self.kind,
            severity=self.severity,
            onset_t=self.at_s,
            joint=self.joint,
            angle=self.angle,
        )


class Scenario(BaseModel):
    """시나리오 전체."""

    seed: int = 0
    map: MapSpec
    robots: list[RobotSpec] = Field(min_length=1)
    faults: list[FaultEvent] = Field(default_factory=list)

    @model_validator(mode="after")
    def _check(self) -> Scenario:
        ids = [r.id for r in self.robots]
        if len(set(ids)) != len(ids):
            raise ValueError("로봇 id가 겹친다")
        slots = {d.slot for d in self.map.docks}
        for r in self.robots:
            if r.dock_slot not in slots:
                raise ValueError(f"{r.id}의 충전소 {r.dock_slot}이 지도에 없다")
            for x, y in [(r.start.x, r.start.y), *r.patrol]:
                if not self.map.contains(x, y):
                    raise ValueError(f"{r.id}의 위치 ({x}, {y})가 지도 밖이다")
        seen: set[str] = set()
        for f in self.faults:
            if f.robot_id not in ids:
                raise ValueError(f"고장 대상 로봇이 없다: {f.robot_id}")
            if f.kind not in FAULT_CLASSES or f.kind == "normal":
                raise ValueError(f"알 수 없는 고장 종류: {f.kind}")
            if f.robot_id in seen:
                raise ValueError(f"{f.robot_id}에 고장이 둘 이상이다 (복합 고장은 다루지 않는다)")
            seen.add(f.robot_id)
            f.to_spec()  # FaultSpec 검증
        return self

    def dock(self, slot: int) -> Dock:
        """충전소 번호로 찾는다."""
        return next(d for d in self.map.docks if d.slot == slot)

    def fault_for(self, robot_id: str) -> FaultSpec:
        """로봇에 넣을 고장. 없으면 정상."""
        for f in self.faults:
            if f.robot_id == robot_id:
                return f.to_spec()
        return FaultSpec()

    def without_faults(self) -> Scenario:
        """고장을 뺀 복사본 (오경보 측정용)."""
        return self.model_copy(update={"faults": []})


def load_scenario(path: str | Path) -> Scenario:
    """시나리오 JSON을 읽고 검증한다.

    Raises:
        FileNotFoundError: 파일이 없을 때.
        pydantic.ValidationError: 내용이 맞지 않을 때.
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return Scenario.model_validate(data)


def heading(x0: float, y0: float, x1: float, y1: float) -> float:
    """(x0, y0)에서 (x1, y1)을 보는 방향 (rad)."""
    return math.atan2(y1 - y0, x1 - x0)
