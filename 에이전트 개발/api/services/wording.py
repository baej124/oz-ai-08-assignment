"""로그 문장 (DESIGN 7). "누가 무엇을" 순서로 쓰고, 확정할 수 없는 내용은 단정하지 않는다."""

from __future__ import annotations

from shared.classes import FAULT_KO, joint_label_ko

MODE_KO = {
    "idle": "대기",
    "patrolling": "순찰 중",
    "moving": "이동 중",
    "returning": "귀환 중",
    "charging": "충전 중",
    "stopped": "정지",
    "fallen": "넘어짐",
}

REJECT_KO = {
    "fallen": "넘어진 상태에서는 이동할 수 없습니다.",
    "charging": "충전 중에는 받을 수 없는 명령입니다.",
    "invalid_state": "지금 상태에서는 받을 수 없는 명령입니다.",
    "out_of_bounds": "목적지가 지도 밖입니다.",
    "bad_target": "목적지 형식이 맞지 않습니다.",
}


def command_accepted(user: str, name: str, action: str, target: tuple | None) -> str:
    """명령이 수락됐을 때."""
    if action == "stop":
        return f"{user}이 {name}를 정지시켰습니다"
    if action == "resume":
        return f"{user}이 {name}의 작업을 재개시켰습니다"
    if action == "return_to_dock":
        return f"{user}이 {name}를 충전소로 귀환시켰습니다"
    if action == "goto" and target is not None:
        return f"{user}이 {name}를 ({target[0]:.1f}, {target[1]:.1f}) 위치로 보냈습니다"
    return f"{user}의 {action} 명령을 {name}가 받았습니다"


def command_rejected(name: str, reason: str | None) -> str:
    """명령이 거절됐을 때."""
    return f"{name}가 명령을 거절했습니다: {REJECT_KO.get(reason or '', reason or '사유 없음')}"


def command_timeout(name: str) -> str:
    """응답이 없을 때."""
    return f"{name}가 3초 안에 응답하지 않았습니다. 연결 상태를 확인하세요."


def command_completed(name: str, action: str) -> str:
    """목적지나 충전소에 도착했을 때."""
    if action == "return_to_dock":
        return f"{name}가 충전소에 도착했습니다"
    return f"{name}가 목적지에 도착했습니다"


def mode_changed(name: str, frm: str, to: str, reason: str) -> tuple[str, str, str] | None:
    """(kind, level, 문장). 다른 로그와 겹치면 None."""
    if reason in ("command", "reset"):
        return None
    if reason == "fallen":
        return ("mode", "danger", f"{name}가 넘어졌습니다")
    if reason == "battery_low":
        return ("battery", "warning", f"{name}가 배터리 부족으로 충전소로 돌아갑니다")
    if reason == "battery_empty":
        return ("battery", "danger", f"{name}의 배터리가 다 떨어져 멈췄습니다")
    if reason == "charged":
        return ("battery", "info", f"{name}가 충전을 마치고 {MODE_KO.get(to, to)} 상태가 됐습니다")
    if to == "charging":
        return ("battery", "info", f"{name}가 충전을 시작했습니다")
    return ("mode", "info", f"{name}: {MODE_KO.get(frm, frm)} → {MODE_KO.get(to, to)}")


def battery_low(name: str, pct: float) -> str:
    """배터리가 20% 아래로 떨어졌을 때."""
    return f"{name}의 배터리가 20% 아래로 떨어졌습니다 ({pct:.0f}%)"


def anomaly_opened(name: str, fall_risk: bool) -> tuple[str, str]:
    """(level, 문장)."""
    if fall_risk:
        return ("danger", f"{name}의 낙상 위험이 높습니다")
    return ("warning", f"{name}에서 이상을 감지했습니다")


def anomaly_classified(name: str, cls: str, joint: str | None, conf: float | None) -> str:
    """고장 종류가 정해졌을 때."""
    if cls == "unknown":
        return f"{name}: 원인을 특정할 수 없는 이상입니다"
    text = f"{name}: {FAULT_KO.get(cls, cls)} 가능성이 가장 높습니다"
    extra = []
    if joint:
        extra.append(f"{joint_label_ko(joint)} 의심")
    if conf is not None:
        extra.append(f"확률 {conf:.0%}")
    return text + (f" ({', '.join(extra)})" if extra else "")


def anomaly_closed(name: str, seconds: float) -> str:
    """이상 이벤트가 끝났을 때."""
    return f"{name}의 이상 이벤트가 끝났습니다 ({seconds:.1f}초 동안)"


def connected(name: str) -> str:
    """연결됐을 때."""
    return f"{name}가 연결됐습니다"


def offline(name: str) -> str:
    """데이터가 끊겼을 때."""
    return f"{name}의 데이터가 2초 넘게 오지 않습니다. 마지막 위치를 표시합니다."
