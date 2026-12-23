"""경고 판정과 이상 이벤트 (SPEC 8.2)."""

from __future__ import annotations

import numpy as np

from api.services.inference import AIResult
from api.services.judge import Judge, pick_alert
from shared.channels import SUSPECT_JOINTS
from shared.classes import FAULT_CLASSES


def ai(score=0.1, fall=0.0, cls="normal", joint="FL_calf") -> AIResult:
    fp = {c: (0.9 if c == cls else 0.1 / 4) for c in FAULT_CLASSES}
    jp = {j: (0.8 if j == joint else 0.2 / 7) for j in SUSPECT_JOINTS}
    return AIResult(score, np.zeros(57), fp, jp, fall, 1.0)


def feed(j: Judge, t0: float, n: int, res, mode="patrolling"):
    outs = []
    for k in range(n):
        outs.append(j.update(round(t0 + 0.1 * k, 2), res, mode))
    return outs


def test_opens_after_three_consecutive() -> None:
    j = Judge(1.0, 0.9)
    outs = feed(j, 0.0, 2, ai(2.0, cls="motor_weak"))
    assert not any(o.opened for o in outs) and not j.anomaly
    o = j.update(0.2, ai(2.0, cls="motor_weak"), "patrolling")
    assert o.opened is not None and j.anomaly


def test_interrupted_run_does_not_open() -> None:
    j = Judge(1.0, 0.9)
    for s in (2.0, 2.0, 0.1, 2.0, 2.0):
        assert j.update(0.0, ai(s), "patrolling").opened is None


def test_classify_after_one_second_and_joint() -> None:
    j = Judge(1.0, 0.9)
    outs = feed(j, 0.0, 15, ai(2.0, cls="motor_weak", joint="RR_thigh"))
    cls = [o.classified for o in outs if o.classified]
    assert len(cls) == 1
    ev = cls[0]
    assert ev.fault_class == "motor_weak" and ev.suspect_joint == "RR_thigh"
    assert ev.fault_confidence > 0.8


def test_unknown_when_normal_class() -> None:
    j = Judge(1.0, 0.9)
    outs = feed(j, 0.0, 15, ai(2.0, cls="normal"))
    ev = next(o.classified for o in outs if o.classified)
    assert ev.fault_class == "unknown" and ev.suspect_joint is None


def test_closes_after_two_quiet_seconds() -> None:
    j = Judge(1.0, 0.9)
    feed(j, 0.0, 5, ai(2.0, cls="push"))
    outs = feed(j, 0.5, 25, ai(0.1))
    closed = [o.closed for o in outs if o.closed]
    assert len(closed) == 1 and not closed[0].fell
    assert j.event is None


def test_fall_risk_two_consecutive_and_fallen_closes() -> None:
    j = Judge(1.0, 0.5)
    j.update(0.0, ai(0.1, fall=0.8), "patrolling")
    assert not j.fall_risk
    o = j.update(0.1, ai(0.1, fall=0.8), "patrolling")
    assert j.fall_risk and o.opened is not None
    o = j.update(0.2, None, "fallen")
    assert o.closed is not None and o.closed.fell


def test_no_judgement_while_charging() -> None:
    j = Judge(1.0, 0.9)
    outs = feed(j, 0.0, 5, ai(5.0), mode="charging")
    assert not any(o.opened for o in outs) and not j.anomaly


def test_disconnect_closes() -> None:
    j = Judge(1.0, 0.9)
    feed(j, 0.0, 4, ai(2.0))
    ev = j.disconnect(1.0)
    assert ev is not None and j.event is None


def test_alert_priority() -> None:
    base = dict(mode="patrolling", fall_risk=True, anomaly=True, battery_pct=10.0, ready=True)
    assert pick_alert(offline=True, **base) == "offline"
    assert pick_alert(offline=False, **{**base, "mode": "fallen"}) == "fallen"
    assert pick_alert(offline=False, **base) == "fall_risk"
    assert pick_alert(offline=False, **{**base, "fall_risk": False}) == "anomaly"
    b2 = {**base, "fall_risk": False, "anomaly": False}
    assert pick_alert(offline=False, **b2) == "battery_low"
    b3 = {**b2, "battery_pct": 50.0, "ready": False}
    assert pick_alert(offline=False, **b3) == "warming_up"
    assert pick_alert(offline=False, **{**b3, "ready": True}) is None
