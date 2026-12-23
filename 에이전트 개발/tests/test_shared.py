"""shared/ 정의가 SPEC과 에셋에 맞는지 확인한다."""

import hashlib
import json

import pytest

from shared import channels as ch
from shared import classes as cl
from shared import paths


def test_policy_hash_matches_spec():
    digest = hashlib.sha256(paths.POLICY_ONNX.read_bytes()).hexdigest()
    assert digest == paths.POLICY_SHA256


def test_model_channels_57_unique():
    assert ch.N_MODEL_CHANNELS == 57
    assert len(set(ch.MODEL_CHANNELS)) == 57
    assert ch.MODEL_CHANNELS[0] == "q_dev.FR_hip"
    assert ch.MODEL_CHANNELS[-1] == "command.wz"


def test_policy_obs_layout_matches_scene_json():
    scene = json.loads(paths.SCENE_JSON.read_text(encoding="utf-8"))
    pi = scene["policy_interface"]
    assert [tuple(x) for x in pi["obs_layout"]] == list(ch.POLICY_OBS_LAYOUT)
    assert ch.POLICY_OBS_DIM == 48
    assert ch.policy_obs_slices()["command"] == slice(45, 48)
    assert pi["default_pose"] == pytest.approx(ch.DEFAULT_POSE, abs=1e-6)
    assert pi["action_scale"] == ch.ACTION_SCALE
    assert pi["noise"]["scales"] == ch.NOISE_SCALES
    assert scene["sim_dt"] == ch.SIM_DT
    assert scene["ctrl_dt"] == ch.CTRL_DT
    assert scene["n_substeps"] == ch.N_SUBSTEPS


def test_joint_names_match_mjcf():
    mujoco = pytest.importorskip("mujoco")
    model = mujoco.MjModel.from_xml_path(str(paths.SCENE_XML))
    actuators = [model.actuator(i).name for i in range(model.nu)]
    assert actuators == list(ch.JOINT_NAMES)
    for i, joint in enumerate(ch.JOINT_NAMES):
        jid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_JOINT, ch.mjcf_joint_name(joint))
        assert jid >= 0
        # 자유관절(qpos 7개) 다음부터 시뮬레이터 순서로 놓여 있어야 한다.
        assert model.jnt_qposadr[jid] == 7 + i
    home = model.key("home").qpos[7:]
    assert list(home) == pytest.approx(ch.DEFAULT_POSE)


def test_display_order_maps_by_name():
    sim_vals = list(ch.JOINT_NAMES)
    assert ch.to_display_order(sim_vals) == list(ch.DISPLAY_JOINT_NAMES)
    assert ch.to_display_order(["FR", "FL", "RR", "RL"], legs_only=True) == ["FL", "FR", "RL", "RR"]
    with pytest.raises(ValueError):
        ch.to_display_order([0] * 11)


def test_suspect_joints_are_thigh_and_calf():
    assert len(ch.SUSPECT_JOINTS) == 8
    assert all(j.split("_")[1] in {"thigh", "calf"} for j in ch.SUSPECT_JOINTS)


def test_channels_for_joint():
    idx = ch.channels_for_joint("FL_calf")
    assert [ch.MODEL_CHANNELS[i] for i in idx] == [
        "q_dev.FL_calf",
        "dq.FL_calf",
        "tau.FL_calf",
        "q_target_dev.FL_calf",
    ]
    assert len(ch.channels_for_group("gyro")) == 3
    with pytest.raises(KeyError):
        ch.channels_for_joint("XX_calf")


def test_fault_classes_and_labels():
    assert cl.FAULT_CLASSES == ("normal", "motor_weak", "joint_friction", "imu_bias", "push")
    assert set(cl.FAULT_KO) == set(cl.FAULT_CLASSES)
    assert set(cl.SEVERITY_RANGES) == set(cl.FAULT_CLASSES) - {"normal"}
    assert sum(cl.EPISODES_PER_CLASS.values()) == 2000
    assert cl.joint_label_ko("FL_calf") == "앞왼쪽 무릎"
    assert all(cl.joint_label_ko(j) for j in ch.JOINT_NAMES)
