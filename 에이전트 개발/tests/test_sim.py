"""보행 시뮬레이션과 고장 주입 테스트."""

import math

import numpy as np
import pytest

pytest.importorskip("mujoco")

from shared import channels as ch  # noqa: E402
from sim.faults import FaultInjector, FaultSpec, sample_fault  # noqa: E402
from sim.rollout import EpisodeConfig, Go1Sim, build_obs  # noqa: E402


@pytest.fixture(scope="module")
def sim():
    return Go1Sim()


def test_obs_48_order():
    parts = {
        "local_linvel": np.full(3, 1.0),
        "gyro": np.full(3, 2.0),
        "gravity": np.full(3, 3.0),
        "q": np.asarray(ch.DEFAULT_POSE) + 4.0,
        "dq": np.full(12, 5.0),
        "last_action": np.full(12, 6.0),
        "command": np.full(3, 7.0),
    }
    obs = build_obs(
        parts["local_linvel"], parts["gyro"], parts["gravity"], parts["q"],
        parts["dq"], parts["last_action"], parts["command"],
    )  # fmt: skip
    assert obs.shape == (48,) and obs.dtype == np.float32
    expected = {
        "local_linvel": 1.0, "gyro": 2.0, "gravity": 3.0, "joint_angles_minus_default": 4.0,
        "joint_vel": 5.0, "last_action": 6.0, "command": 7.0,
    }  # fmt: skip
    for name, sl in ch.policy_obs_slices().items():
        assert np.allclose(obs[sl], expected[name]), name


def test_standing_gravity_and_contacts(sim):
    sim.reset()
    assert sim.gravity() == pytest.approx([0, 0, -1], abs=1e-3)
    assert sim.up_z() == pytest.approx(1.0, abs=1e-3)
    assert not sim.is_fallen()


def test_contact_sensor_mapped_by_name(sim):
    import mujoco

    # 센서 XML 순서는 FR, FL, RL, RR이라 인덱스로 읽으면 RR과 RL이 바뀐다.
    names = [mujoco.mj_id2name(sim.model, mujoco.mjtObj.mjOBJ_SENSOR, i)
             for i in range(sim.model.nsensor)]
    adr = {n: int(sim.model.sensor_adr[i]) for i, n in enumerate(names)}
    assert sim._contact_adr == [adr[f"{leg}_floor_found"] for leg in ch.SIM_LEGS]


def test_joint_name_mapping_controls_named_actuator(sim):
    spec = FaultSpec("motor_weak", 0.9, 0.0, "FL_calf")
    before = sim.model.actuator_gainprm[:, 0].copy()
    inj = FaultInjector(sim.model, spec)
    assert inj.update(sim.data, 0.0)
    after = sim.model.actuator_gainprm[:, 0].copy()
    changed = np.flatnonzero(~np.isclose(before, after))
    assert [ch.JOINT_NAMES[i] for i in changed] == ["FL_calf"]
    assert sim.model.actuator_forcerange[ch.joint_index("FL_calf")] == pytest.approx(
        [-3.555, 3.555]
    )
    inj.restore()
    assert np.allclose(sim.model.actuator_gainprm[:, 0], before)


def test_friction_fault_targets_dof_and_restores(sim):
    d = 6 + ch.joint_index("RR_thigh")
    fl0, dmp0 = sim.model.dof_frictionloss[d], sim.model.dof_damping[d]
    inj = FaultInjector(sim.model, FaultSpec("joint_friction", 10.0, 0.0, "RR_thigh"))
    inj.update(sim.data, 0.0)
    assert sim.model.dof_frictionloss[d] == pytest.approx(fl0 + 10.0)
    assert sim.model.dof_damping[d] == pytest.approx(dmp0 + 2.0)
    inj.restore()
    assert sim.model.dof_frictionloss[d] == pytest.approx(fl0)


def test_imu_bias_only_after_onset(sim):
    inj = FaultInjector(sim.model, FaultSpec("imu_bias", 0.5, 1.0, angle=0.0))
    g = np.array([0.0, 0.0, -1.0])
    inj.update(sim.data, 0.5)
    assert np.allclose(inj.bias_gravity(g), g)
    inj.update(sim.data, 1.0)
    assert np.allclose(inj.bias_gravity(g), [0.5, 0.0, -1.0])


def test_same_seed_same_result(sim):
    cfg = EpisodeConfig(seed=7, fault=FaultSpec("push", 2.0, 0.5, angle=1.0), duration=1.5)
    a = sim.run(cfg)
    b = sim.run(cfg)
    for k in a.arrays:
        np.testing.assert_array_equal(a.arrays[k], b.arrays[k], err_msg=k)
    c = sim.run(EpisodeConfig(seed=8, duration=1.5))
    assert not np.array_equal(a.arrays["q"], c.arrays["q"])


def test_fault_active_flag_and_log_shapes(sim):
    log = sim.run(EpisodeConfig(seed=1, fault=FaultSpec("imu_bias", 0.3, 0.5), duration=1.0))
    assert log.n_frames == 50
    assert log.arrays["fault_active"][:25].sum() == 0
    assert log.arrays["fault_active"][25:].all()
    assert log.arrays["q"].shape == (50, 12)
    assert not any(np.isnan(v).any() for v in log.arrays.values())


def test_model_unchanged_after_episode(sim):
    before = sim.model.actuator_gainprm.copy()
    sim.run(EpisodeConfig(seed=2, fault=FaultSpec("motor_weak", 0.8, 0.2, "FR_calf"), duration=0.5))
    np.testing.assert_array_equal(sim.model.actuator_gainprm, before)


def test_sample_fault_within_spec_ranges():
    rng = np.random.default_rng(0)
    for _ in range(50):
        f = sample_fault("motor_weak", rng)
        assert 0.5 <= f.severity <= 0.95 and 2.0 <= f.onset_t <= 6.0
        assert f.joint in ch.SUSPECT_JOINTS
    assert math.isinf(sample_fault("normal", rng).onset_t)
