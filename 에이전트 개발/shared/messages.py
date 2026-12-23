"""장치 WebSocket 메시지 (SPEC 9.3).

``fleet``과 ``api``가 같은 모델을 쓴다. 사유(reason)는 화면이 우리말로 바꿔 보여주는
짧은 코드다.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, TypeAdapter

Mode = Literal["idle", "patrolling", "moving", "returning", "charging", "stopped", "fallen"]
MODES: tuple[str, ...] = Mode.__args__  # type: ignore[attr-defined]

Action = Literal["stop", "resume", "return_to_dock", "goto", "reset"]
ACTIONS: tuple[str, ...] = Action.__args__  # type: ignore[attr-defined]

#: 명령 거절 사유 코드.
REJECT_REASONS: tuple[str, ...] = (
    "fallen",  # 넘어진 상태
    "charging",  # 충전 중
    "invalid_state",  # 지금 상태에서 받을 수 없음
    "out_of_bounds",  # 목적지가 지도 밖
    "bad_target",  # 목적지 형식 오류
)

#: 동작 상태 변경 사유 코드.
MODE_REASONS: tuple[str, ...] = (
    "start",
    "command",
    "arrived",
    "battery_low",
    "battery_empty",
    "charged",
    "fallen",
    "reset",
)


class Pose(BaseModel):
    """지도 좌표의 위치와 방향."""

    x: float
    y: float
    yaw: float


class Velocity(BaseModel):
    """몸통 전진 속도와 회전 속도 (참값)."""

    vx: float
    wz: float


class Task(BaseModel):
    """현재 작업."""

    kind: Literal["patrol", "goto", "dock", "none"]
    waypoint: int | None = None
    target: tuple[float, float] | None = None


class BatteryInfo(BaseModel):
    """배터리 잔량과 소비 전력."""

    percent: float
    power_w: float
    time_left_s: float | None = None


class Samples(BaseModel):
    """최근 제어 주기 5프레임의 센서 값.

    관절 배열은 시뮬레이터 순서(FR, FL, RR, RL), ``contact``는 FL, FR, RL, RR 순서다.
    """

    t: list[float]
    q: list[list[float]]
    dq: list[list[float]]
    tau: list[list[float]]
    q_target: list[list[float]]
    gyro: list[list[float]]
    gravity: list[list[float]]
    command: list[list[float]]
    contact: list[list[int]]


class Telemetry(BaseModel):
    """로봇 → 서버, 0.1초마다."""

    type: Literal["telemetry"] = "telemetry"
    seq: int
    t: float
    pose: Pose
    velocity: Velocity
    mode: Mode
    task: Task
    battery: BatteryInfo
    samples: Samples


class CommandResult(BaseModel):
    """로봇 → 서버: 명령 처리 결과."""

    type: Literal["command_result"] = "command_result"
    command_id: str
    status: Literal["accepted", "rejected", "completed"]
    reason: str | None = None


class ModeChanged(BaseModel):
    """로봇 → 서버: 동작 상태가 바뀜."""

    type: Literal["mode_changed"] = "mode_changed"
    t: float
    from_: Mode = Field(alias="from")
    to: Mode
    reason: str

    model_config = {"populate_by_name": True}


class Fallen(BaseModel):
    """로봇 → 서버: 넘어짐."""

    type: Literal["fallen"] = "fallen"
    t: float


class Command(BaseModel):
    """서버 → 로봇: 명령. ``reset``은 시연 초기화에만 쓴다."""

    type: Literal["command"] = "command"
    command_id: str
    action: Action
    target: tuple[float, float] | None = None


DeviceMessage = Annotated[
    Telemetry | CommandResult | ModeChanged | Fallen, Field(discriminator="type")
]
_DEVICE = TypeAdapter(DeviceMessage)


def parse_device_message(raw: str | bytes) -> Telemetry | CommandResult | ModeChanged | Fallen:
    """로봇이 보낸 JSON을 검증해 메시지 객체로 바꾼다.

    Raises:
        pydantic.ValidationError: 형식이 맞지 않을 때.
    """
    return _DEVICE.validate_json(raw)


def dump(msg: BaseModel) -> str:
    """메시지를 JSON 문자열로 바꾼다 (``from`` 같은 별칭을 적용)."""
    return msg.model_dump_json(by_alias=True)
