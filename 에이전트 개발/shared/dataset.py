"""에피소드 로그의 저장 형식 (Parquet).

시뮬레이션(``sim``), 학습(``ml``), 서빙(``api``)이 같은 형식을 읽도록 여기서만 정의한다.
이 모듈은 MuJoCo나 PyTorch에 의존하지 않는다.

데이터셋 폴더 구조::

    <out>/
      episodes/ep_00000.parquet ...   # 에피소드마다 한 파일, 프레임 50 Hz
      episodes.csv                    # 에피소드 목록과 고장 정보
      splits.json                     # 에피소드 단위 train / validation / test
      dataset.json                    # 생성 설정과 요약
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, Final

import numpy as np

if TYPE_CHECKING:  # fleet 컨테이너에는 pandas가 없다. 쓰는 함수 안에서 불러온다.
    import pandas as pd

from shared.channels import JOINT_NAMES, SIM_LEGS

#: 프레임마다 저장하는 필드와 열 이름 접미사. 열 이름은 ``필드.접미사``다.
#: 접미사가 없으면 열 이름이 곧 필드 이름이다.
LOG_FIELDS: Final[dict[str, tuple[str, ...]]] = {
    "t": (),
    "q": JOINT_NAMES,  # 측정 관절각 (노이즈 포함)
    "dq": JOINT_NAMES,  # 측정 관절속도 (노이즈 포함)
    "tau": JOINT_NAMES,  # 액추에이터 토크 (N·m)
    "q_target": JOINT_NAMES,  # 목표 관절각 q*
    "action": JOINT_NAMES,
    "gyro": ("x", "y", "z"),  # 측정 자이로 (노이즈 포함)
    "gravity": ("x", "y", "z"),  # 측정 중력 방향 (노이즈·IMU 편향 포함)
    "command": ("vx", "vy", "wz"),
    # 아래는 시뮬레이터만 아는 값. 모델 입력에는 쓰지 않는다 (SPEC 6.4).
    "linvel_true": ("x", "y", "z"),
    "gyro_true": ("x", "y", "z"),
    "pose": ("x", "y", "yaw"),  # 월드 좌표의 몸통 위치(m)와 방향(rad)
    "mech_power": (),  # 관절 기계 출력 Σ|τ·q̇| (W), 참값 기준. 배터리 모델용
    "height": (),
    "up_z": (),
    "contact": SIM_LEGS,  # 이름으로 저장하므로 화면 순서로 바꿀 때 이름을 쓴다
    "fault_active": (),
}

SPLITS: Final[tuple[str, ...]] = ("train", "validation", "test")
SPLIT_RATIOS: Final[dict[str, float]] = {"train": 0.70, "validation": 0.15, "test": 0.15}

EPISODE_DIR: Final[str] = "episodes"
INDEX_FILE: Final[str] = "episodes.csv"
SPLITS_FILE: Final[str] = "splits.json"
META_FILE: Final[str] = "dataset.json"


def field_shape(field: str) -> tuple[int, ...]:
    """필드 하나의 프레임당 모양.

    Args:
        field: ``LOG_FIELDS``의 이름.

    Returns:
        스칼라면 ``()``, 벡터면 ``(n,)``.
    """
    names = LOG_FIELDS[field]
    return (len(names),) if names else ()


def field_columns(field: str) -> list[str]:
    """필드 하나의 열 이름 목록."""
    names = LOG_FIELDS[field]
    return [f"{field}.{n}" for n in names] if names else [field]


def all_columns() -> list[str]:
    """에피소드 Parquet의 전체 열 이름 (저장 순서)."""
    return [c for f in LOG_FIELDS for c in field_columns(f)]


def episode_path(root: Path, episode_id: int) -> Path:
    """에피소드 파일 경로."""
    return root / EPISODE_DIR / f"ep_{episode_id:05d}.parquet"


def arrays_to_frame(arrays: dict[str, np.ndarray]) -> pd.DataFrame:
    """필드별 배열을 열 이름이 붙은 표로 바꾼다. 값은 float32로 저장한다.

    Args:
        arrays: 필드 이름 → (프레임 수, ...) 배열.

    Returns:
        프레임마다 한 행인 표.

    Raises:
        KeyError: 필드가 빠졌을 때.
        ValueError: 모양이 맞지 않을 때.
    """
    cols: dict[str, np.ndarray] = {}
    for f in LOG_FIELDS:
        a = np.asarray(arrays[f])
        expected = field_shape(f)
        if a.shape[1:] != expected:
            raise ValueError(f"{f}의 모양 {a.shape[1:]}이 {expected}와 다르다")
        a2 = a.reshape(a.shape[0], -1).astype(np.float32)
        for i, c in enumerate(field_columns(f)):
            cols[c] = a2[:, i]
    import pandas as pd

    return pd.DataFrame(cols)


def frame_to_arrays(df: pd.DataFrame) -> dict[str, np.ndarray]:
    """``arrays_to_frame``의 역변환.

    Args:
        df: 에피소드 표.

    Returns:
        필드 이름 → (프레임 수, ...) float32 배열.
    """
    out: dict[str, np.ndarray] = {}
    for f in LOG_FIELDS:
        cols = field_columns(f)
        a = df[cols].to_numpy(dtype=np.float32)
        out[f] = a if LOG_FIELDS[f] else a[:, 0]
    return out


def write_episode(root: Path, episode_id: int, arrays: dict[str, np.ndarray]) -> Path:
    """에피소드 하나를 Parquet으로 저장한다.

    Args:
        root: 데이터셋 폴더.
        episode_id: 에피소드 번호.
        arrays: 필드별 배열.

    Returns:
        저장한 파일 경로.
    """
    path = episode_path(root, episode_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    arrays_to_frame(arrays).to_parquet(path, index=False)
    return path


def read_episode(root: Path, episode_id: int) -> dict[str, np.ndarray]:
    """에피소드 하나를 읽는다.

    Args:
        root: 데이터셋 폴더.
        episode_id: 에피소드 번호.

    Returns:
        필드별 배열.

    Raises:
        FileNotFoundError: 파일이 없을 때.
    """
    path = episode_path(root, episode_id)
    if not path.exists():
        raise FileNotFoundError(f"에피소드 파일이 없다: {path}")
    import pandas as pd

    return frame_to_arrays(pd.read_parquet(path))


def read_index(root: Path) -> pd.DataFrame:
    """에피소드 목록을 읽는다."""
    import pandas as pd

    return pd.read_csv(root / INDEX_FILE)


def read_splits(root: Path) -> dict[str, list[int]]:
    """에피소드 단위 분할을 읽는다."""
    return json.loads((root / SPLITS_FILE).read_text(encoding="utf-8"))


def stratified_split(
    episode_ids: list[int], labels: list[str], seed: int
) -> dict[str, list[int]]:
    """클래스 비율을 유지하며 에피소드를 train / validation / test로 나눈다.

    Args:
        episode_ids: 에피소드 번호.
        labels: 같은 순서의 고장 클래스.
        seed: 섞기 시드.

    Returns:
        분할 이름 → 정렬된 에피소드 번호 목록. 세 분할은 서로 겹치지 않는다.
    """
    rng = np.random.default_rng(seed)
    out: dict[str, list[int]] = {s: [] for s in SPLITS}
    for cls in sorted(set(labels)):
        ids = np.array([e for e, lab in zip(episode_ids, labels, strict=True) if lab == cls])
        rng.shuffle(ids)
        n = len(ids)
        n_train = int(round(n * SPLIT_RATIOS["train"]))
        n_val = int(round(n * SPLIT_RATIOS["validation"]))
        out["train"] += ids[:n_train].tolist()
        out["validation"] += ids[n_train : n_train + n_val].tolist()
        out["test"] += ids[n_train + n_val :].tolist()
    return {s: sorted(int(e) for e in v) for s, v in out.items()}
