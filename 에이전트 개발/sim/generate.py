"""학습 데이터 생성 (SPEC 6.5).

여러 프로세스로 에피소드를 실행해 Parquet으로 저장하고, 에피소드 단위 분할을 만든다.

실행:
    python -m sim.generate --episodes 50 --out data/smoke_v2 --mode navigation
    python -m sim.generate --episodes 2000 --out data/v2 --mode navigation
"""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

import numpy as np
import pandas as pd

from shared import dataset as ds
from shared.classes import EPISODES_PER_CLASS, FAULT_CLASSES
from sim.faults import sample_fault
from sim.navigation import RouteFollower, random_route
from sim.rollout import EpisodeConfig, Go1Sim

EPISODE_DURATION = 10.0

_WORKER_SIM: Go1Sim | None = None


def class_counts(total: int) -> dict[str, int]:
    """SPEC 6.3의 비율(정상 600 : 고장별 350)로 전체 에피소드 수를 나눈다.

    소수점은 가장 큰 나머지 순으로 배정해 합계가 ``total``과 같게 한다.

    Args:
        total: 전체 에피소드 수.

    Returns:
        클래스 → 에피소드 수.
    """
    ref_total = sum(EPISODES_PER_CLASS.values())
    exact = {c: total * EPISODES_PER_CLASS[c] / ref_total for c in FAULT_CLASSES}
    counts = {c: math.floor(v) for c, v in exact.items()}
    rest = total - sum(counts.values())
    for c in sorted(FAULT_CLASSES, key=lambda c: exact[c] - counts[c], reverse=True)[:rest]:
        counts[c] += 1
    return counts


MODES = ("fixed", "navigation")


def plan_episodes(total: int, seed: int, mode: str = "navigation") -> list[dict]:
    """에피소드마다 고장 종류, 강도, 시점, 관절, 시드, 경로를 정한다.

    Args:
        total: 전체 에피소드 수.
        seed: 데이터셋 시드.
        mode: ``fixed``(v1, 고정 속도 명령) 또는 ``navigation``(v2, 이동 제어기).

    Returns:
        에피소드 계획 목록. ``episode_id`` 순서.

    Raises:
        ValueError: 알 수 없는 모드일 때.
    """
    if mode not in MODES:
        raise ValueError(f"알 수 없는 모드: {mode}")
    kinds = [c for c, n in class_counts(total).items() for _ in range(n)]
    plans = []
    for eid, kind in enumerate(kinds):
        rng = np.random.default_rng([seed, eid])
        fault = sample_fault(kind, rng)
        plan = {"episode_id": eid, "sim_seed": int(rng.integers(2**31 - 1)), "fault": fault}
        if mode == "navigation":
            plan["route"], plan["pauses"] = random_route(rng)
        plans.append(plan)
    return plans


def _motion_fractions(command: np.ndarray) -> dict[str, float]:
    """속도 명령으로 걷기, 제자리 회전, 멈춤 프레임 비율을 센다."""
    if len(command) == 0:
        return {"walk_frac": 0.0, "turn_frac": 0.0, "stop_frac": 0.0}
    vx, wz = np.abs(command[:, 0]), np.abs(command[:, 2])
    walk = vx > 1e-3
    turn = ~walk & (wz > 1e-3)
    return {
        "walk_frac": float(walk.mean()),
        "turn_frac": float(turn.mean()),
        "stop_frac": float((~walk & ~turn).mean()),
    }


def _run_one(job: tuple[str, dict]) -> dict:
    global _WORKER_SIM
    if _WORKER_SIM is None:
        _WORKER_SIM = Go1Sim()
    root, plan = Path(job[0]), job[1]
    fault = plan["fault"]
    follower = None
    if "route" in plan:
        follower = RouteFollower(plan["route"], plan["pauses"])
    log = _WORKER_SIM.run(
        EpisodeConfig(
            seed=plan["sim_seed"], fault=fault, controller=follower, duration=EPISODE_DURATION
        )
    )
    ds.write_episode(root, plan["episode_id"], log.arrays)
    cmd_mean = log.arrays["command"].mean(axis=0) if log.n_frames else np.zeros(3)
    pose = log.arrays["pose"]
    path_m = float(np.sum(np.hypot(*np.diff(pose[:, :2], axis=0).T))) if log.n_frames > 1 else 0.0
    # 고장은 제어 주기(0.02초)에 맞춰 들어가므로, 라벨에는 실제로 주입된 프레임 시각을 쓴다.
    active = np.flatnonzero(log.arrays["fault_active"] > 0)
    onset_effective = float(log.arrays["t"][active[0]]) if active.size else None
    return {
        "episode_id": plan["episode_id"],
        "fault_class": fault.kind,
        "severity": fault.severity if fault.is_fault else None,
        "onset_t": onset_effective,
        "onset_sampled": fault.onset_t if fault.is_fault else None,
        "joint": fault.joint,
        "angle": fault.angle if fault.kind in ("imu_bias", "push") else None,
        "cmd_vx": float(cmd_mean[0]),  # 에피소드 평균 명령
        "cmd_vy": float(cmd_mean[1]),
        "cmd_wz": float(cmd_mean[2]),
        "n_waypoints": len(plan.get("route", [])),
        "n_reached": len(follower.reached) if follower else 0,
        "path_m": path_m,
        **_motion_fractions(log.arrays["command"]),
        "sim_seed": plan["sim_seed"],
        "n_frames": log.n_frames,
        "fell": log.fell,
        "fall_t": log.fall_t,
    }


def summarize(index: pd.DataFrame, splits: dict[str, list[int]]) -> str:
    """클래스별 개수, 낙상 비율, 강도 분포, 분할별 개수를 표로 만든다.

    Args:
        index: 에피소드 목록.
        splits: 에피소드 단위 분할.

    Returns:
        마크다운 표 문자열.
    """
    lines = [
        "| 클래스 | 에피소드 | 낙상 | 낙상 비율 | 강도 최소 | 중앙값 | 최대 | 주입 시점 범위 |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for c in FAULT_CLASSES:
        sub = index[index.fault_class == c]
        if sub.empty:
            continue
        falls = int(sub.fell.sum())
        if c == "normal":
            sev = ("-", "-", "-")
            onset = "-"
        else:
            s = sub.severity
            sev = (f"{s.min():.2f}", f"{s.median():.2f}", f"{s.max():.2f}")
            onset = f"{sub.onset_t.min():.2f}~{sub.onset_t.max():.2f}초"
        lines.append(
            f"| {c} | {len(sub)} | {falls} | {falls / len(sub):.1%} "
            f"| {sev[0]} | {sev[1]} | {sev[2]} | {onset} |"
        )
    lines.append(
        f"| **합계** | {len(index)} | {int(index.fell.sum())} | {index.fell.mean():.1%} "
        "| | | | |"
    )

    joint_rows = index[index.joint.notna()]
    if not joint_rows.empty:
        jc = joint_rows.joint.value_counts().sort_index()
        lines += ["", "대상 관절 분포: " + ", ".join(f"{j} {n}" for j, n in jc.items())]

    lines += ["", "| 분할 | " + " | ".join(FAULT_CLASSES) + " | 합계 |"]
    lines.append("|---" * (len(FAULT_CLASSES) + 2) + "|")
    by_id = index.set_index("episode_id").fault_class
    for s in ds.SPLITS:
        cnt = by_id.loc[splits[s]].value_counts()
        cells = " | ".join(str(int(cnt.get(c, 0))) for c in FAULT_CLASSES)
        lines.append(f"| {s} | {cells} | {len(splits[s])} |")
    return "\n".join(lines)


def generate(total: int, out: Path, seed: int, workers: int, mode: str = "navigation") -> int:
    """데이터셋을 만든다.

    Args:
        total: 전체 에피소드 수.
        out: 저장 폴더. 이미 에피소드가 있으면 중단한다.
        seed: 데이터셋 시드.
        workers: 프로세스 수.
        mode: ``fixed``(v1) 또는 ``navigation``(v2).

    Returns:
        종료 코드. 성공 0, 실패 1.
    """
    if (out / ds.INDEX_FILE).exists():
        print(f"이미 데이터셋이 있다: {out}. 다른 폴더를 쓰거나 지운 뒤 다시 실행한다.")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    plans = plan_episodes(total, seed, mode)
    jobs = [(str(out), p) for p in plans]

    t0 = time.perf_counter()
    rows: list[dict] = []
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            for i, row in enumerate(ex.map(_run_one, jobs, chunksize=8), 1):
                rows.append(row)
                if i % 200 == 0 or i == total:
                    print(f"  {i}/{total} 에피소드 ({time.perf_counter() - t0:.0f}초)", flush=True)
    else:
        rows = [_run_one(j) for j in jobs]
    elapsed = time.perf_counter() - t0

    index = pd.DataFrame(rows).sort_values("episode_id").reset_index(drop=True)
    index.to_csv(out / ds.INDEX_FILE, index=False)
    splits = ds.stratified_split(
        index.episode_id.tolist(), index.fault_class.tolist(), seed=seed
    )
    (out / ds.SPLITS_FILE).write_text(json.dumps(splits), encoding="utf-8")

    nan_eps = []
    for eid in index.episode_id:
        arrays = ds.read_episode(out, int(eid))
        if any(np.isnan(a).any() for a in arrays.values()):
            nan_eps.append(int(eid))

    meta = {
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "episodes": total,
        "seed": seed,
        "mode": mode,
        "duration_s": EPISODE_DURATION,
        "class_counts": class_counts(total),
        "split_counts": {s: len(v) for s, v in splits.items()},
        "frames": int(index.n_frames.sum()),
        "falls": int(index.fell.sum()),
        "nan_episodes": nan_eps,
        "elapsed_s": round(elapsed, 1),
        "workers": workers,
        "platform": platform.platform(),
        "python": platform.python_version(),
        "versions": {p: version(p) for p in ("mujoco", "onnxruntime", "numpy", "pandas")},
    }
    (out / ds.META_FILE).write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(
        f"\n{out}: {total}개 에피소드, {meta['frames']:,}프레임, "
        f"{elapsed:.1f}초 ({workers}프로세스)"
    )
    print(f"에피소드당 평균 {elapsed / total * workers:.3f}초 (프로세스 1개 기준)\n")
    print(summarize(index, splits))
    if mode == "navigation":
        ok = index[~index.fell]
        print(
            f"\n경로 (넘어지지 않은 {len(ok)}개): 경유지 평균 {ok.n_waypoints.mean():.1f}개 중 "
            f"{ok.n_reached.mean():.1f}개 도착, 이동 거리 평균 {ok.path_m.mean():.1f} m, "
            f"프레임 비율 걷기 {ok.walk_frac.mean():.0%} · 제자리 회전 {ok.turn_frac.mean():.0%} "
            f"· 멈춤 {ok.stop_frac.mean():.0%}"
        )
    print(f"\nNaN이 있는 에피소드: {len(nan_eps)}개")
    return 0 if not nan_eps else 1


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="학습 데이터 생성")
    parser.add_argument("--episodes", type=int, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--mode", choices=MODES, default="navigation")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    args = parser.parse_args(argv)
    if args.episodes < len(FAULT_CLASSES):
        parser.error(f"에피소드는 최소 {len(FAULT_CLASSES)}개여야 한다")
    return generate(args.episodes, args.out, args.seed, args.workers, args.mode)


if __name__ == "__main__":
    sys.exit(main())
