"""UI-PRMD Kinect 기록 읽기와 전신 좌표 합성(SPEC 8.2, PLAN P5).

자료: Vakanski 외, "A Data Set of Human Body Movements for Physical Rehabilitation Exercises",
Data 3(1):2, 2018 (이하 "논문"). 저자 페이지의 시각화 코드(Animation.m)도 참고했다.

- 관절 22개(논문 표 2). 1번 허리는 Kinect 기준의 절대 좌표, 나머지는 부모 관절 기준의 상대 좌표.
- 위치 파일의 상대 좌표는 부모 관절의 좌표계 안의 뼈 벡터(오프셋)이고, 각도 파일은 관절마다
  오일러 각(도, x·y·z 열 순서)이다. 전신 좌표는 부모에서 자식으로 회전을 차례로 곱해
  만든다(BVH 방식).
- 오일러 각의 회전 순서: 논문은 "YXZ triplet". 벡터에 Y → X → Z 순서로 적용하면 행렬은 Rz·Rx·Ry다.
  저자 코드(Rz·Ry·Rx)는 저자 스스로 "하체가 부자연스럽다"고 적었고, 실제로 발이 바닥에서 크게
  떠다닌다. 6가지 순서 × (연쇄/관절별) 12개 후보 가운데 Rz·Rx·Ry 연쇄가 서 있는 발의 흔들림이 가장
  작았다(ADR 0005). 그래서 Rz·Rx·Ry를 쓴다.
- 단위: 논문은 mm라고 적었지만 값은 cm 크기다(허벅지 약 35, 정강이 약 38). 그대로 cm로 읽는다.
- 좌표축(저자 코드 주석): +X 화면 오른쪽, +Y 위, +Z 화면에서 나오는 쪽(센서 쪽).
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

Array = NDArray[np.float64]

JOINTS: tuple[str, ...] = (
    "waist",
    "spine",
    "chest",
    "neck",
    "head",
    "head_tip",
    "left_collar",
    "left_upper_arm",
    "left_forearm",
    "left_hand",
    "right_collar",
    "right_upper_arm",
    "right_forearm",
    "right_hand",
    "left_upper_leg",
    "left_lower_leg",
    "left_foot",
    "left_toes",
    "right_upper_leg",
    "right_lower_leg",
    "right_foot",
    "right_toes",
)
J = {name: i for i, name in enumerate(JOINTS)}

# 부모 관절(저자 코드의 연결 표). 어깨 쪽 쇄골은 가슴, 다리 시작은 허리에 붙는다.
PARENT: tuple[int, ...] = (
    -1,
    0,
    1,
    2,
    3,
    4,
    2,
    6,
    7,
    8,
    2,
    10,
    11,
    12,
    0,
    14,
    15,
    16,
    0,
    18,
    19,
    20,
)

# 관절 이름의 위치 해석: Kinect 관절의 "위치"는 그 뼈의 시작점이다.
# left_upper_leg = 엉덩관절, left_lower_leg = 무릎, left_foot = 발목, left_toes = 발끝
HIP = {"left": J["left_upper_leg"], "right": J["right_upper_leg"]}
KNEE = {"left": J["left_lower_leg"], "right": J["right_lower_leg"]}
ANKLE = {"left": J["left_foot"], "right": J["right_foot"]}
SHOULDER = {"left": J["left_upper_arm"], "right": J["right_upper_arm"]}

FPS = 30.0  # 논문: Kinect 30 Hz

# 서비스 운동과의 대응(SPEC 4장). UI-PRMD 번호 → 서비스 운동 id
MOVEMENTS: dict[int, tuple[str, str]] = {
    1: ("squat", "Deep squat"),
    2: ("knee_raise", "Hurdle step"),
    3: ("split_lunge", "Inline lunge"),
    4: ("side_lunge", "Side lunge"),
    5: ("sit_to_stand", "Sit to stand"),
    6: ("leg_raise", "Standing active straight leg raise"),
}

# 논문 표 4: 사람마다 움직인 쪽 다리. 스쿼트·앉았다 일어서기는 양쪽이라 표에 없다.
# 일렬 런지(m03)는 앞으로 내딛은 다리로 본다.
_TABLE4 = {
    # 사람: (m02 hurdle step, m03 inline lunge, m04 side lunge, m06 ASLR)
    1: "RLRR",
    2: "LRRR",
    3: "RLRR",
    4: "RLRR",
    5: "RLRR",
    6: "RLRR",
    7: "LRLL",
    8: "RLRR",
    9: "RLRR",
    10: "LRLL",
}
_TABLE4_COL = {2: 0, 3: 1, 4: 2, 6: 3}


def table4_side(movement: int, subject: int) -> str | None:
    """논문 표 4의 다리("left"/"right"). 양쪽 운동은 None. 일렬 런지는 뒷다리로 보인다(ADR 0005)"""
    col = _TABLE4_COL.get(movement)
    if col is None:
        return None
    return "right" if _TABLE4[subject][col] == "R" else "left"


_NAME = re.compile(r"^m(\d{2})_s(\d{2})_e(\d{2})_positions(_inc)?\.txt$")


@dataclass(frozen=True)
class Episode:
    """반복 1회 기록"""

    movement: int
    subject: int
    episode: int
    correct: bool
    positions: Path
    angles: Path

    @property
    def key(self) -> str:
        kind = "c" if self.correct else "i"
        return f"m{self.movement:02d}_s{self.subject:02d}_e{self.episode:02d}_{kind}"


def find_episodes(raw: Path, movements: tuple[int, ...] = tuple(MOVEMENTS)) -> list[Episode]:
    """raw 아래의 Kinect 위치 파일을 모두 찾는다(압축을 푼 폴더 이름은 상관없다)."""
    out: list[Episode] = []
    for pos in sorted(raw.rglob("*_positions*.txt")):
        if "Kinect" not in pos.parts:
            continue
        m = _NAME.match(pos.name)
        if not m:
            continue
        movement, subject, episode = int(m[1]), int(m[2]), int(m[3])
        if movement not in movements:
            continue
        ang = pos.parent.parent / "Angles" / pos.name.replace("_positions", "_angles")
        out.append(Episode(movement, subject, episode, m[4] is None, pos, ang))
    return out


def load_raw(ep: Episode) -> tuple[Array, Array]:
    """(위치, 각도) 각각 [프레임, 22, 3]"""
    p = np.loadtxt(ep.positions, delimiter=",", dtype=np.float64)
    a = np.loadtxt(ep.angles, delimiter=",", dtype=np.float64)
    p = np.atleast_2d(p)
    a = np.atleast_2d(a)
    if p.shape != a.shape or p.shape[1] != 66:
        raise ValueError(f"{ep.key}: 열 수가 다릅니다 {p.shape} {a.shape}")
    return p.reshape(-1, 22, 3), a.reshape(-1, 22, 3)


def _rot(axis: str, deg: Array) -> Array:
    """[프레임] 각도 → [프레임, 3, 3] 회전 행렬"""
    t = np.radians(deg)
    c, s = np.cos(t), np.sin(t)
    o, z = np.ones_like(t), np.zeros_like(t)
    if axis == "x":
        m = [[o, z, z], [z, c, -s], [z, s, c]]
    elif axis == "y":
        m = [[c, z, s], [z, o, z], [-s, z, c]]
    else:
        m = [[c, -s, z], [s, c, z], [z, z, o]]
    return np.moveaxis(np.array(m, dtype=np.float64), (0, 1), (-2, -1))


def euler_matrix(angles: Array, order: str = "zxy") -> Array:
    """[..., 3](x, y, z 도) → [..., 3, 3]. order는 행렬을 곱하는 순서(왼쪽부터)."""
    flat = angles.reshape(-1, 3)
    cols = {"x": flat[:, 0], "y": flat[:, 1], "z": flat[:, 2]}
    m = np.broadcast_to(np.eye(3), (len(flat), 3, 3)).copy()
    for ax in order:
        m = m @ _rot(ax, cols[ax])
    return m.reshape(*angles.shape[:-1], 3, 3)


def to_world(positions: Array, angles: Array, order: str = "zxy", chain: bool = True) -> Array:
    """상대 좌표 + 오일러 각 → 전신 좌표 [프레임, 22, 3](cm)

    chain=True: 관절의 회전 = 부모 회전 × 자기 회전(BVH 방식).
    자식의 뼈 벡터는 부모 회전으로 돌린다.
    order·chain을 바꾸는 것은 후보 비교(ADR 0005)용이다. 기본값이 채택한 방식이다.
    """
    local = euler_matrix(angles, order)  # [F, 22, 3, 3]
    rot = np.empty_like(local)
    world = np.empty_like(positions)
    world[:, 0] = positions[:, 0]
    for j in range(22):
        par = PARENT[j]
        rot[:, j] = local[:, j] if (par < 0 or not chain) else rot[:, par] @ local[:, j]
        if par >= 0:
            world[:, j] = np.einsum("fab,fb->fa", rot[:, par], positions[:, j]) + world[:, par]
    return world


def load_world(ep: Episode) -> Array:
    p, a = load_raw(ep)
    return to_world(p, a)


def iter_world(eps: list[Episode]) -> Iterator[tuple[Episode, Array]]:
    for ep in eps:
        yield ep, load_world(ep)


# feat-v1의 관절 8개(ml.features.JOINTS8 순서): 어깨, 엉덩관절, 무릎, 발목
JOINTS8_INDEX: tuple[int, ...] = (
    SHOULDER["left"],
    SHOULDER["right"],
    HIP["left"],
    HIP["right"],
    KNEE["left"],
    KNEE["right"],
    ANKLE["left"],
    ANKLE["right"],
)


def joints8(world: Array) -> Array:
    """전신 좌표 [프레임, 22, 3] → feat-v1 입력 [프레임, 8, 3]"""
    return world[:, JOINTS8_INDEX]
