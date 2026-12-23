"""경고 판정과 이상 이벤트 열기·닫기 (SPEC 8.2).

네트워크와 DB를 모르는 순수 논리다. 서버와 오프라인 점검 스크립트가 함께 쓴다.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from api.services.inference import AIResult
from shared.channels import MODEL_CHANNELS
from shared.classes import JOINT_FAULT_CLASSES

STEP_S = 0.1
EVENT_CLOSE_S = 2.0
CLASSIFY_AFTER_S = 1.0
BATTERY_LOW_PCT = 20.0
OFFLINE_AFTER_S = 2.0

#: 화면에 하나만 보일 때의 우선순위 (앞이 높다).
ALERT_PRIORITY = ("offline", "fallen", "fall_risk", "anomaly", "battery_low")


@dataclass
class Event:
    """이상 이벤트 하나."""

    opened_at: float  # 로봇 시각
    peak_anomaly: float = 0.0
    peak_fall_prob: float = 0.0
    fault_sum: dict[str, float] = field(default_factory=dict)
    joint_sum: dict[str, float] = field(default_factory=dict)
    channel_sum: np.ndarray | None = None
    n: int = 0
    fault_class: str | None = None  # None이면 분석 중, "unknown"이면 알 수 없는 이상
    fault_confidence: float | None = None
    suspect_joint: str | None = None
    closed_at: float | None = None
    fell: bool = False
    quiet_s: float = 0.0
    db_id: int | None = None

    def add(self, r: AIResult) -> None:
        """AI 결과 하나를 더한다."""
        self.n += 1
        self.peak_anomaly = max(self.peak_anomaly, r.anomaly_score)
        self.peak_fall_prob = max(self.peak_fall_prob, r.fall_prob)
        for k, v in r.fault_probs.items():
            self.fault_sum[k] = self.fault_sum.get(k, 0.0) + v
        for k, v in r.joint_probs.items():
            self.joint_sum[k] = self.joint_sum.get(k, 0.0) + v
        ce = np.asarray(r.channel_error, dtype=np.float64)
        self.channel_sum = ce if self.channel_sum is None else self.channel_sum + ce

    def mean_fault_probs(self) -> dict[str, float]:
        """이벤트 동안의 평균 고장 확률."""
        return {k: v / max(self.n, 1) for k, v in self.fault_sum.items()}

    def classify(self) -> None:
        """평균 확률로 고장 종류와 의심 관절을 정한다."""
        probs = self.mean_fault_probs()
        cls = max(probs, key=probs.get)
        self.fault_confidence = probs[cls]
        self.fault_class = "unknown" if cls == "normal" else cls
        if cls in JOINT_FAULT_CLASSES:
            self.suspect_joint = max(self.joint_sum, key=self.joint_sum.get)

    def evidence(self, top: int = 5) -> dict:
        """근거: 오차가 큰 센서, 원인 후보 확률, 의심 관절 확률."""
        out: dict = {"fault_probs": {k: round(v, 4) for k, v in self.mean_fault_probs().items()}}
        if self.channel_sum is not None and self.n:
            mean = self.channel_sum / self.n
            idx = np.argsort(mean)[::-1][:top]
            out["top_channels"] = [
                {"channel": MODEL_CHANNELS[i], "error": round(float(mean[i]), 4)} for i in idx
            ]
        if self.joint_sum:
            out["joint_probs"] = {
                k: round(v / max(self.n, 1), 4)
                for k, v in sorted(self.joint_sum.items(), key=lambda kv: -kv[1])[:3]
            }
        return out


@dataclass
class JudgeOutput:
    """판정 한 번의 결과."""

    opened: Event | None = None
    classified: Event | None = None
    closed: Event | None = None


class Judge:
    """로봇 한 대의 경고 상태를 판정한다."""

    def __init__(self, anomaly_thr: float, fall_thr: float, a_consec: int = 3, f_consec: int = 2):
        """임계값과 연속 횟수로 만든다."""
        self.anomaly_thr = anomaly_thr
        self.fall_thr = fall_thr
        self.a_consec = a_consec
        self.f_consec = f_consec
        self.reset()

    def reset(self) -> None:
        """처음 상태로 되돌린다."""
        self.a_run = 0
        self.f_run = 0
        self.event: Event | None = None
        self.last: AIResult | None = None

    @property
    def anomaly(self) -> bool:
        """이상 감지 상태."""
        return self.a_run >= self.a_consec

    @property
    def fall_risk(self) -> bool:
        """낙상 위험 상태."""
        return self.f_run >= self.f_consec

    def update(self, t: float, result: AIResult | None, mode: str) -> JudgeOutput:
        """0.1초마다 부른다.

        Args:
            t: 로봇 시각 (초).
            result: AI 결과. 준비 중이거나 판정하지 않는 상태면 None.
            mode: 동작 상태. ``charging``, ``fallen``이면 판정하지 않는다.

        Returns:
            이번에 열리거나 분류되거나 닫힌 이벤트.
        """
        out = JudgeOutput()
        if mode == "fallen":
            self.a_run = self.f_run = 0
            self.last = None
            if self.event is not None:
                out.closed = self._close(t, fell=True)
            return out
        if mode == "charging" or result is None:
            self.a_run = self.f_run = 0
            self.last = None if mode == "charging" else self.last
            if self.event is not None and mode == "charging":
                out.closed = self._close(t)
            return out
        self.last = result
        a_above = result.anomaly_score > self.anomaly_thr
        f_above = result.fall_prob > self.fall_thr
        self.a_run = self.a_run + 1 if a_above else 0
        self.f_run = self.f_run + 1 if f_above else 0
        ev = self.event
        if ev is None and (self.anomaly or self.fall_risk):
            ev = self.event = Event(opened_at=t)
            out.opened = ev
        if ev is not None:
            ev.add(result)
            if ev.fault_class is None and t - ev.opened_at >= CLASSIFY_AFTER_S - 1e-6:
                ev.classify()
                out.classified = ev
            ev.quiet_s = 0.0 if (a_above or f_above) else ev.quiet_s + STEP_S
            if ev.quiet_s >= EVENT_CLOSE_S - 1e-6:
                out.closed = self._close(t)
        return out

    def disconnect(self, t: float) -> Event | None:
        """연결이 끊겼을 때. 열린 이벤트를 닫는다."""
        self.a_run = self.f_run = 0
        if self.event is not None:
            return self._close(t)
        return None

    def _close(self, t: float, fell: bool = False) -> Event:
        ev = self.event
        assert ev is not None
        if ev.fault_class is None and ev.n:
            ev.classify()
        ev.closed_at = t
        ev.fell = fell
        self.event = None
        return ev


def pick_alert(
    *,
    offline: bool,
    mode: str,
    fall_risk: bool,
    anomaly: bool,
    battery_pct: float | None,
    ready: bool,
) -> str | None:
    """화면에 하나만 보여야 할 때의 경고 (SPEC 8.2 우선순위).

    Returns:
        ``offline``, ``fallen``, ``fall_risk``, ``anomaly``, ``battery_low``, ``warming_up``
        중 하나, 없으면 None.
    """
    if offline:
        return "offline"
    if mode == "fallen":
        return "fallen"
    if fall_risk:
        return "fall_risk"
    if anomaly:
        return "anomaly"
    if battery_pct is not None and battery_pct < BATTERY_LOW_PCT:
        return "battery_low"
    if not ready and mode != "charging":
        return "warming_up"
    return None
