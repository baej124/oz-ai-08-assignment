"""데이터셋 형식과 분할 테스트.

``data/v2``가 있으면 실제 데이터셋도 검사한다 (없으면 그 테스트만 건너뛴다).
"""

import numpy as np
import pandas as pd
import pytest

from shared import dataset as ds
from shared.classes import EPISODES_PER_CLASS, FAULT_CLASSES
from shared.paths import DATA

V2 = DATA / "v2"


def check_dataset(root, expect_total=None):
    """데이터셋 폴더 하나의 불변 조건을 모두 확인한다."""
    index = ds.read_index(root)
    splits = ds.read_splits(root)
    ids = set(index.episode_id)
    if expect_total is not None:
        assert len(index) == expect_total

    # 분할 간 에피소드 중복 없음, 빠진 에피소드 없음
    sets = {s: set(splits[s]) for s in ds.SPLITS}
    assert sets["train"].isdisjoint(sets["validation"])
    assert sets["train"].isdisjoint(sets["test"])
    assert sets["validation"].isdisjoint(sets["test"])
    assert set().union(*sets.values()) == ids

    for row in index.itertuples():
        a = ds.read_episode(root, row.episode_id)
        # NaN 없음
        for name, arr in a.items():
            assert not np.isnan(arr).any(), (row.episode_id, name)
        n = len(a["t"])
        assert n == row.n_frames
        assert np.allclose(np.diff(a["t"]), 0.02, atol=1e-4)
        # 고장 플래그는 주입 시점 이후에만 켜진다
        if row.fault_class == "normal":
            assert a["fault_active"].sum() == 0
            assert pd.isna(row.onset_t)
        else:
            # 실제 주입 시점은 뽑은 시점 이후 첫 제어 프레임이다
            assert row.onset_sampled - 1e-6 <= row.onset_t < row.onset_sampled + 0.02
            on = a["t"] >= row.onset_t - 1e-5
            assert (a["fault_active"][on] == 1).all()
            assert (a["fault_active"][~on] == 0).all()
        # 넘어지지 않았으면 10초를 모두 채운다
        if not row.fell:
            assert n == 500
        else:
            assert pd.notna(row.fall_t) and row.fall_t <= 10.0
    return index, splits


def test_class_counts_match_spec():
    from sim.generate import class_counts

    assert class_counts(2000) == EPISODES_PER_CLASS
    c50 = class_counts(50)
    assert sum(c50.values()) == 50 and all(v > 0 for v in c50.values())


def test_stratified_split_disjoint_and_keeps_ratio():
    ids = list(range(2000))
    labels = [c for c, n in EPISODES_PER_CLASS.items() for _ in range(n)]
    sp = ds.stratified_split(ids, labels, seed=0)
    assert sum(len(v) for v in sp.values()) == 2000
    assert len(set(sp["train"]) & set(sp["test"])) == 0
    by_id = dict(zip(ids, labels, strict=True))
    for s, ratio in ds.SPLIT_RATIOS.items():
        for c, n in EPISODES_PER_CLASS.items():
            got = sum(1 for e in sp[s] if by_id[e] == c)
            assert abs(got - n * ratio) <= 1, (s, c, got)
    assert ds.stratified_split(ids, labels, seed=0) == sp


def test_frame_roundtrip():
    rng = np.random.default_rng(0)
    arrays = {f: rng.normal(size=(7, *ds.field_shape(f))) for f in ds.LOG_FIELDS}
    back = ds.frame_to_arrays(ds.arrays_to_frame(arrays))
    for f in ds.LOG_FIELDS:
        np.testing.assert_allclose(back[f], arrays[f].astype(np.float32))
    assert "contact.FL" in ds.all_columns() and "tau.FL_calf" in ds.all_columns()


def test_plan_is_deterministic():
    from sim.generate import plan_episodes

    a, b = plan_episodes(20, seed=3), plan_episodes(20, seed=3)
    assert [(p["sim_seed"], p["fault"]) for p in a] == [(p["sim_seed"], p["fault"]) for p in b]
    assert {p["fault"].kind for p in a} == set(FAULT_CLASSES)


def test_generate_tiny_dataset(tmp_path):
    pytest.importorskip("mujoco")
    from sim.generate import generate

    assert generate(6, tmp_path, seed=1, workers=1) == 0
    index, _ = check_dataset(tmp_path, expect_total=6)
    assert set(index.fault_class) == set(FAULT_CLASSES)
    assert generate(6, tmp_path, seed=1, workers=1) == 1  # 덮어쓰지 않는다


@pytest.mark.skipif(not (V2 / ds.INDEX_FILE).exists(), reason="data/v2가 아직 없다")
def test_v2_dataset():
    index, splits = check_dataset(V2, expect_total=2000)
    # 이동 제어기로 만든 데이터: 명령이 바뀌고 멈춤 구간이 있다
    assert (index.n_waypoints >= 2).all()
    assert index.stop_frac.mean() > 0.05
    counts = index.fault_class.value_counts().to_dict()
    assert counts == EPISODES_PER_CLASS
    # 클래스 비율 유지
    by_id = index.set_index("episode_id").fault_class
    for s, ratio in ds.SPLIT_RATIOS.items():
        sc = by_id.loc[splits[s]].value_counts()
        for c, n in EPISODES_PER_CLASS.items():
            assert abs(sc[c] - n * ratio) <= 1
