"""사람이 확인할 뼈대 그림(SPEC 8.2 주의, PLAN P5).

운동마다 그림 한 장: 위 줄은 올바른 동작, 아래 줄은 잘못된 동작(같은 사람 1번, 1회째).
시작·가장 크게 움직인 때·끝의 세 순간을 옆모습(Z-Y)과 앞모습(X-Y)으로 그리고,
오른쪽에 무릎·엉덩관절 굽힘 각도의 시간 변화를 둔다. 왼쪽 다리는 파랑, 오른쪽은 주황.
"""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes

from ml import ui_prmd as U

LEFT = "#1f5fbf"
RIGHT = "#d9711c"
TRUNK = "#333333"

SUBJECT = 1
EPISODE = 1


def _segments() -> list[tuple[int, int, str]]:
    segs = []
    for j, par in enumerate(U.PARENT):
        if par < 0:
            continue
        name = U.JOINTS[j]
        color = LEFT if name.startswith("left_") else RIGHT if name.startswith("right_") else TRUNK
        segs.append((par, j, color))
    return segs


SEGMENTS = _segments()


def flexion(world: U.Array, a: int, b: int, c: int) -> U.Array:
    """관절 b의 굽힘(완전히 폈을 때 0°, SPEC 7.2)"""
    u = world[:, a] - world[:, b]
    v = world[:, c] - world[:, b]
    cos = (u * v).sum(1) / (np.linalg.norm(u, axis=1) * np.linalg.norm(v, axis=1))
    return 180.0 - np.degrees(np.arccos(np.clip(cos, -1, 1)))


def key_frames(world: U.Array) -> list[int]:
    """시작, 허리를 기준으로 몸 모양이 가장 많이 바뀐 때, 끝"""
    rel = world - world[:, :1]
    change = np.linalg.norm(rel - rel[:1], axis=2).sum(1)
    return [0, int(change.argmax()), len(world) - 1]


def draw(ax: Axes, frame: U.Array, h: int, title: str) -> None:
    """h: 가로축으로 쓸 좌표(2=Z 옆모습, 0=X 앞모습)"""
    for a, b, color in SEGMENTS:
        ax.plot(
            [frame[a, h], frame[b, h]],
            [frame[a, 1], frame[b, 1]],
            color=color,
            lw=2.2,
            solid_capstyle="round",
        )
    ax.scatter(frame[:, h], frame[:, 1], s=8, color="#111111", zorder=3)
    ax.set_title(title, fontsize=8)
    ax.set_aspect("equal")
    ax.tick_params(labelsize=6)


def figure_for(movement: int, raw: Path, out: Path) -> Path:
    sid, name = U.MOVEMENTS[movement]
    eps = {
        e.correct: e
        for e in U.find_episodes(raw, (movement,))
        if e.subject == SUBJECT and e.episode == EPISODE
    }
    fig = plt.figure(figsize=(16, 7.5))
    grid = fig.add_gridspec(2, 7, width_ratios=[1, 1, 1, 1, 1, 1, 2.2], wspace=0.35, hspace=0.35)
    side = U.table4_side(movement, SUBJECT)
    for row, correct in enumerate((True, False)):
        ep = eps[correct]
        w = U.load_world(ep)
        frames = key_frames(w)
        # 같은 줄은 같은 축 범위로 그려 크기를 비교할 수 있게 한다.
        lo, hi = w.reshape(-1, 3).min(0) - 10, w.reshape(-1, 3).max(0) + 10
        labels = ("시작", "가장 크게", "끝")
        for k, f in enumerate(frames):
            for v, (h, view) in enumerate(((2, "옆(Z-Y)"), (0, "앞(X-Y)"))):
                ax = fig.add_subplot(grid[row, k * 2 + v])
                draw(ax, w[f], h, f"{labels[k]} {f / U.FPS:.1f}s · {view}")
                ax.set_xlim(lo[h], hi[h])
                ax.set_ylim(lo[1], hi[1])
        ax = fig.add_subplot(grid[row, 6])
        t = np.arange(len(w)) / U.FPS
        for s, color in (("left", LEFT), ("right", RIGHT)):
            knee = flexion(w, U.HIP[s], U.KNEE[s], U.ANKLE[s])
            hip = flexion(w, U.SHOULDER[s], U.HIP[s], U.KNEE[s])
            ax.plot(t, knee, color=color, lw=2, label=f"{s} 무릎")
            ax.plot(t, hip, color=color, lw=1.2, ls="--", label=f"{s} 엉덩관절")
        for f in frames:
            ax.axvline(f / U.FPS, color="#999999", lw=0.8)
        ax.set_xlabel("초", fontsize=8)
        ax.set_ylabel("굽힘(°)", fontsize=8)
        ax.tick_params(labelsize=7)
        ax.legend(fontsize=7, ncol=2, loc="upper right")
        ax.set_title(f"{'올바른' if correct else '잘못된'} 동작 · {ep.key}", fontsize=9)
    moving = f" · 논문 표 4의 다리 {side}" if side else ""
    fig.suptitle(
        f"m{movement:02d} {name} → 서비스 {sid} · 사람 s{SUBJECT:02d} 1회째{moving}\n"
        "파랑 = 왼쪽 다리, 주황 = 오른쪽 다리, 검정 = 몸통·머리 · 단위 cm"
        " · 옆모습 가로축 +Z는 센서 쪽",
        fontsize=11,
    )
    path = out / f"skeleton_m{movement:02d}_{sid}.png"
    fig.savefig(path, dpi=110, bbox_inches="tight")
    plt.close(fig)
    return path


def main(raw: Path, out: Path) -> int:
    from matplotlib import font_manager

    # 한글 글꼴은 설치된 것만 고른다(Windows 맑은 고딕, macOS 애플 SD 고딕 네오, Linux 나눔고딕).
    installed = {f.name for f in font_manager.fontManager.ttflist}
    korean = [f for f in ("Malgun Gothic", "Apple SD Gothic Neo", "NanumGothic") if f in installed]
    plt.rcParams["font.family"] = [*korean, "DejaVu Sans"]
    plt.rcParams["axes.unicode_minus"] = False
    out.mkdir(parents=True, exist_ok=True)
    for m in U.MOVEMENTS:
        print("그림:", figure_for(m, raw, out))
    return 0
