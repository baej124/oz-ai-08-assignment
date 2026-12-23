"""시연용 배터리 모델 테스트 (SPEC 6.3)."""

import pytest

from sim.battery import Battery, BatteryParams


def test_drain_matches_formula():
    b = Battery(BatteryParams(capacity_wh=100, base_w=60, speedup=5))
    b.update(mech_power_w=120.0, dt=10.0)
    # (60 + 120) W × 10 s × 5 = 9000 J = 2.5 Wh → 2.5%
    assert b.percent == pytest.approx(97.5)
    assert b.power_w == pytest.approx(180.0)


def test_full_drain_time_is_demo_length():
    # 걷는 동안 평균 기계 출력을 100 W로 잡으면 완충에서 바닥까지 8분 안팎
    b = Battery()
    t = 0.0
    while not b.empty:
        b.update(100.0, 0.1)
        t += 0.1
    assert 7 * 60 < t < 10 * 60


def test_charging_and_thresholds():
    b = Battery(percent=9.5)
    assert b.low and b.needs_return
    b.update(500.0, 5.0, charging=True)
    assert b.percent == pytest.approx(14.5)
    assert b.low and not b.needs_return
    for _ in range(200):
        b.update(0.0, 1.0, charging=True)
    assert b.percent == 100.0 and not b.low


def test_never_negative_and_time_left():
    b = Battery(percent=0.01)
    b.update(1000.0, 60.0)
    assert b.percent == 0.0 and b.empty
    b2 = Battery()
    assert b2.time_left_s() == pytest.approx(100 / (100 * 60 * 5 / 3600 / 100))


def test_invalid_inputs():
    with pytest.raises(ValueError):
        Battery(percent=120)
    with pytest.raises(ValueError):
        Battery().update(-1.0, 1.0)


def test_real_walk_power():
    pytest.importorskip("mujoco")
    import numpy as np

    from sim.rollout import EpisodeConfig, Go1Sim

    log = Go1Sim().run(EpisodeConfig(seed=0, command=(0.8, 0.0, 0.0), duration=6.0))
    p = log.arrays["mech_power"][100:]
    assert np.all(p >= 0) and 10 < p.mean() < 400
