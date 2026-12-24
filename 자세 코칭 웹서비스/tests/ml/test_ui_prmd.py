"""UI-PRMD 읽기와 좌표 합성(ADR 0005)"""

from pathlib import Path

import numpy as np
import pytest

from ml import ui_prmd as U


def test_rotation_matrices_are_orthonormal_and_follow_order() -> None:
    rng = np.random.default_rng(0)
    ang = rng.uniform(-180, 180, size=(5, 3))
    m = U.euler_matrix(ang)
    eye = np.broadcast_to(np.eye(3), m.shape)
    np.testing.assert_allclose(m @ np.swapaxes(m, -1, -2), eye, atol=1e-12)
    np.testing.assert_allclose(np.linalg.det(m), 1.0, atol=1e-12)
    # zxy: 왼쪽부터 Rz · Rx · Ry
    expected = U._rot("z", ang[:, 2]) @ U._rot("x", ang[:, 0]) @ U._rot("y", ang[:, 1])
    np.testing.assert_allclose(m, expected, atol=1e-12)


def test_single_axis_rotation_direction() -> None:
    # z축으로 90° 돌리면 +X가 +Y가 된다(오른손 좌표계)
    m = U.euler_matrix(np.array([[0.0, 0.0, 90.0]]))[0]
    np.testing.assert_allclose(m @ [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], atol=1e-12)


def test_to_world_without_rotation_sums_offsets_along_chain() -> None:
    rng = np.random.default_rng(1)
    pos = rng.normal(size=(3, 22, 3))
    world = U.to_world(pos, np.zeros_like(pos))
    for j in range(22):
        expected = pos[:, j].copy()
        par = U.PARENT[j]
        while par >= 0:
            expected += pos[:, par]
            par = U.PARENT[par]
        np.testing.assert_allclose(world[:, j], expected, atol=1e-12)


def test_to_world_chains_parent_rotations() -> None:
    # 허리를 y축으로 90° 돌리면 모든 뼈가 함께 돈다(자식 뼈는 부모 회전으로 돌린다)
    pos = np.zeros((1, 22, 3))
    pos[0, U.J["left_upper_leg"]] = [0.0, -10.0, 0.0]
    pos[0, U.J["left_lower_leg"]] = [0.0, 0.0, 5.0]
    ang = np.zeros_like(pos)
    ang[0, 0] = [0.0, 90.0, 0.0]
    w = U.to_world(pos, ang)
    np.testing.assert_allclose(w[0, U.J["left_upper_leg"]], [0.0, -10.0, 0.0], atol=1e-9)
    # 허리 회전(y 90°)이 엉덩관절 회전에 이어져 무릎 쪽 뼈 (0,0,5)는 (5,0,0)이 된다
    np.testing.assert_allclose(
        w[0, U.J["left_lower_leg"]] - w[0, U.J["left_upper_leg"]], [5.0, 0.0, 0.0], atol=1e-9
    )


def test_parent_table_is_a_tree_rooted_at_waist() -> None:
    assert U.PARENT[0] == -1
    assert all(0 <= p < j for j, p in enumerate(U.PARENT) if j)
    assert len(U.JOINTS) == len(U.PARENT) == 22


def test_table4_side() -> None:
    assert U.table4_side(1, 1) is None  # 양쪽 운동
    assert U.table4_side(2, 2) == "left"  # s02 = "LRRR"
    assert U.table4_side(3, 2) == "right"
    assert U.table4_side(4, 7) == "left"  # s07 = "LRLL"


def test_find_episodes_reads_names_and_skips_other_sensors(tmp_path: Path) -> None:
    for sensor in ("Kinect", "Vicon"):
        for sub in ("Positions", "Angles"):
            (tmp_path / "a" / sensor / sub).mkdir(parents=True)
    k = tmp_path / "a" / "Kinect"
    (k / "Positions" / "m01_s02_e03_positions.txt").write_text("0")
    (k / "Positions" / "m06_s10_e10_positions_inc.txt").write_text("0")
    (k / "Positions" / "notes.txt").write_text("0")
    (tmp_path / "a" / "Vicon" / "Positions" / "m01_s02_e03_positions.txt").write_text("0")
    eps = U.find_episodes(tmp_path)
    assert [e.key for e in eps] == ["m01_s02_e03_c", "m06_s10_e10_i"]
    assert eps[1].angles.name == "m06_s10_e10_angles_inc.txt"
    assert U.find_episodes(tmp_path, movements=(6,))[0].movement == 6


def test_load_raw_checks_columns(tmp_path: Path) -> None:
    pos, ang = tmp_path / "p.txt", tmp_path / "a.txt"
    pos.write_text(",".join(["1"] * 66) + "\n" + ",".join(["2"] * 66))
    ang.write_text(",".join(["0"] * 66) + "\n" + ",".join(["0"] * 66))
    ep = U.Episode(1, 1, 1, True, pos, ang)
    p, a = U.load_raw(ep)
    assert p.shape == a.shape == (2, 22, 3)
    ang.write_text(",".join(["0"] * 60))
    with pytest.raises(ValueError, match="열 수"):
        U.load_raw(ep)


def test_joints8_order_matches_feature_schema() -> None:
    from ml import features as F

    world = np.arange(22 * 3, dtype=float).reshape(1, 22, 3)
    p8 = U.joints8(world)
    assert p8.shape == (1, len(F.JOINTS8), 3)
    assert U.JOINTS8_INDEX[0] == U.SHOULDER["left"]
    assert U.JOINTS8_INDEX[-1] == U.ANKLE["right"]
