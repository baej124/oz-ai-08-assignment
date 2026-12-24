"""UI-PRMD 준비(PLAN P5).

    python -m ml.prepare             # 8채널 학습 데이터 만들기(ml/data/processed/feat-v1.npz)
    python -m ml.prepare --check     # 기록 수, 형식, 전신 좌표 합성, 학습 데이터 확인
    python -m ml.prepare --figures   # 사람이 확인할 뼈대 그림(ml/figures/)
    python -m ml.prepare --fixture   # 화면과 같은 결과인지 보는 공용 예제(tests/fixtures/features/)

뼈대 그림은 2026-12-24 사용자가 확인했다(SPEC 8.2 주의, PLAN P5).
"""

from __future__ import annotations

import argparse
import hashlib
import sys
from pathlib import Path

import numpy as np

from ml import features as F
from ml import ui_prmd as U

ROOT = Path(__file__).resolve().parent
RAW = ROOT / "data" / "raw"
FIGURES = ROOT / "figures"
FIXTURE = ROOT.parent / "tests" / "fixtures" / "features" / f"{F.FEATURE_SCHEMA}.json"
PROCESSED = ROOT / "data" / "processed" / f"{F.FEATURE_SCHEMA}.npz"
EXPECTED = len(U.MOVEMENTS) * 10 * 10 * 2  # 6종 × 10명 × 10회 × 올바름·잘못됨


def stance_sides(ep: U.Episode) -> tuple[str, ...]:
    """동작 중 바닥에 머무는 발. 양발 운동은 둘 다, 한쪽 운동은 움직이지 않는 쪽"""
    side = U.table4_side(ep.movement, ep.subject)
    if side is None:
        return ("left", "right")
    return ("right",) if side == "left" else ("left",)


def stance_drift(ep: U.Episode, world: U.Array) -> float:
    """바닥에 머무는 발목의 흔들림(cm, 축별 표준편차의 크기). 작을수록 합성이 그럴듯하다."""
    return float(max(np.linalg.norm(world[:, U.ANKLE[s]].std(0)) for s in stance_sides(ep)))


def data_hash(eps: list[U.Episode]) -> str:
    """쓰는 파일 전체의 SHA-256(파일 이름 + 내용). 모델 카드에 적는다."""
    h = hashlib.sha256()
    for ep in eps:
        for f in (ep.positions, ep.angles):
            h.update(f.name.encode())
            h.update(f.read_bytes())
    return h.hexdigest()


def check() -> int:
    eps = U.find_episodes(RAW)
    print(f"기록 파일: {len(eps)}개 (기대 {EXPECTED}개) · 위치 {RAW}")
    if not eps:
        print("UI-PRMD Kinect 파일이 없습니다. README의 P5 안내대로 ml/data/raw에 풀어 주세요.")
        return 1
    problems: list[str] = []
    seen = {(e.movement, e.subject, e.episode, e.correct) for e in eps}
    for m in U.MOVEMENTS:
        for s in range(1, 11):
            for e in range(1, 11):
                for c in (True, False):
                    if (m, s, e, c) not in seen:
                        problems.append(f"없음: m{m:02d}_s{s:02d}_e{e:02d}{'' if c else '_inc'}")

    frames: dict[int, list[int]] = {m: [] for m in U.MOVEMENTS}
    drift_new: dict[int, list[float]] = {m: [] for m in U.MOVEMENTS}
    drift_old: dict[int, list[float]] = {m: [] for m in U.MOVEMENTS}
    shank: list[float] = []
    for ep in eps:
        if not ep.angles.exists():
            problems.append(f"각도 파일 없음: {ep.angles.name}")
            continue
        p, a = U.load_raw(ep)
        frames[ep.movement].append(len(p))
        w = U.to_world(p, a)
        drift_new[ep.movement].append(stance_drift(ep, w))
        drift_old[ep.movement].append(stance_drift(ep, U.to_world(p, a, order="zyx")))
        for side in ("left", "right"):
            leg = w[:, U.ANKLE[side]] - w[:, U.KNEE[side]]
            shank.append(float(np.linalg.norm(leg, axis=1).mean()))
        if not np.isfinite(w).all():
            problems.append(f"숫자가 아닌 값: {ep.key}")

    print("\n운동별 프레임 수와 서 있는 발목의 흔들림(cm, 가운데값 [90% 분위])")
    print("  운동            기록  프레임(최소~최대)  채택 Rz·Rx·Ry      저자 코드 Rz·Ry·Rx")
    for m, (sid, _name) in U.MOVEMENTS.items():
        n, o = np.array(drift_new[m]), np.array(drift_old[m])
        f = frames[m]
        print(
            f"  m{m:02d} {sid:12s} {len(f):4d}  {min(f):4d}~{max(f):4d}"
            f"          {np.median(n):5.1f} [{np.quantile(n, 0.9):5.1f}]"
            f"      {np.median(o):5.1f} [{np.quantile(o, 0.9):5.1f}]"
        )
    sh = np.array(shank)
    print(
        f"\n정강이 길이(무릎-발목) 평균 {sh.mean():.1f} cm, 범위 {sh.min():.1f}~{sh.max():.1f} cm"
    )
    print(f"데이터 해시(SHA-256): {data_hash(eps)}")
    problems += check_processed(eps)
    if problems:
        print(f"\n문제 {len(problems)}건")
        for x in problems[:30]:
            print("  " + x)
        return 1
    print("\n문제 0건")
    return 0


def build_arrays(eps: list[U.Episode]) -> dict[str, np.ndarray]:
    """기록 → X [N, 64, 8] float32, y(1 = 올바른 동작), 사람, 운동, 회차, 움직이는 쪽, 반복 시간"""
    xs, ys, subj, mov, epi, side, dur = [], [], [], [], [], [], []
    for ep in eps:
        sid = U.MOVEMENTS[ep.movement][0]
        p8 = U.joints8(U.load_world(ep))
        t = np.arange(len(p8)) / U.FPS
        ch, s = F.channels(p8, sid)
        x = F.resample(ch, t)
        if x is None:
            raise ValueError(f"{ep.key}: 특징을 만들 수 없습니다")
        xs.append(x.astype(np.float32))
        ys.append(1 if ep.correct else 0)
        subj.append(ep.subject)
        mov.append(ep.movement)
        epi.append(ep.episode)
        side.append({"left": 1, "right": 2}.get(s or "", 0))
        dur.append(float(t[-1]))
    return {
        "X": np.stack(xs),
        "y": np.array(ys, dtype=np.int8),
        "subject": np.array(subj, dtype=np.int8),
        "movement": np.array(mov, dtype=np.int8),
        "episode": np.array(epi, dtype=np.int8),
        "side": np.array(side, dtype=np.int8),  # 0 양쪽, 1 왼쪽, 2 오른쪽
        "duration_s": np.array(dur, dtype=np.float32),
    }


def build() -> int:
    eps = U.find_episodes(RAW)
    if len(eps) != EXPECTED:
        print(f"기록 파일이 {len(eps)}개입니다(기대 {EXPECTED}개). 먼저 --check를 보세요.")
        return 1
    arrays = build_arrays(eps)
    PROCESSED.parent.mkdir(parents=True, exist_ok=True)
    arrays["data_hash"] = np.array(data_hash(eps))
    np.savez_compressed(PROCESSED, allow_pickle=False, **arrays)
    print(f"저장: {PROCESSED} · X {arrays['X'].shape}")
    return 0


def load_processed() -> dict[str, np.ndarray]:
    with np.load(PROCESSED) as z:
        return {k: z[k] for k in z.files}


def check_processed(eps: list[U.Episode]) -> list[str]:
    if not PROCESSED.exists():
        return [f"학습 데이터가 없습니다: {PROCESSED} (python -m ml.prepare)"]
    d = load_processed()
    out: list[str] = []
    if str(d["data_hash"]) != data_hash(eps):
        out.append("학습 데이터가 지금 원본과 다릅니다. python -m ml.prepare로 다시 만드세요.")
    if d["X"].shape != (EXPECTED, F.STEPS, F.CHANNELS):
        out.append(f"학습 데이터 모양이 다릅니다: {d['X'].shape}")
    if not np.isfinite(d["X"]).all():
        out.append("학습 데이터에 NaN이 있습니다")
    if not out:
        x = d["X"]
        print(f"\n학습 데이터 {PROCESSED.name}: X {x.shape}, 올바름 {int(d['y'].sum())}개")
        print(
            "  채널별 범위(도): "
            + ", ".join(
                f"{n} {x[..., i].min():.0f}~{x[..., i].max():.0f}"
                for i, n in enumerate(F.CHANNEL_NAMES)
            )
        )
    return out


# 공용 예제에 넣는 기록: 양쪽 운동, 한쪽 운동(오른쪽·왼쪽), 런지
FIXTURE_EPISODES = (
    (1, 1, 1, True),
    (6, 1, 2, False),
    (6, 7, 1, True),
    (3, 2, 1, True),
    (4, 5, 3, False),
)


def _case(name: str, exercise_id: str, p8: np.ndarray, t: np.ndarray) -> dict[str, object]:
    p8 = np.round(p8, 3)
    t = np.round(t, 4)
    ch, side = F.channels(p8, exercise_id)
    out = F.resample(ch, t)
    return {
        "name": name,
        "exercise_id": exercise_id,
        "t": t.tolist(),
        "joints": [[[None if not np.isfinite(v) else float(v) for v in j] for j in f] for f in p8],
        "side": side,
        "expected": None if out is None else np.round(out, 6).tolist(),
    }


def fixture() -> int:
    """UI-PRMD 몇 회와 경계 사례로 공용 예제를 만든다. 입력을 소수 3자리로 자른 뒤 계산한다."""
    import json

    eps = {(e.movement, e.subject, e.episode, e.correct): e for e in U.find_episodes(RAW)}
    cases = []
    for key in FIXTURE_EPISODES:
        ep = eps[key]
        sid = U.MOVEMENTS[ep.movement][0]
        p8 = U.joints8(U.load_world(ep))
        cases.append(_case(ep.key, sid, p8, np.arange(len(p8)) / U.FPS))
    # 경계 사례: 계산할 수 없는 프레임(NaN)이 섞인 경우, 시각 간격이 고르지 않은 경우, 프레임이
    # 모자란 경우
    base = U.joints8(U.load_world(eps[(5, 3, 4, True)]))
    holes = base.copy()
    holes[5:9, 2] = np.nan
    cases.append(_case("nan_frames", "sit_to_stand", holes, np.arange(len(holes)) / U.FPS))
    rng = np.random.default_rng(0)
    t = np.cumsum(rng.uniform(0.02, 0.06, len(base)))
    cases.append(_case("uneven_time", "sit_to_stand", base, t))
    cases.append(_case("too_short", "squat", base[:7], np.arange(7) / U.FPS))
    doc = {
        "schema": F.FEATURE_SCHEMA,
        "note": "ml/features.py와 apps/web/src/engine/features.ts가 "
        "같은 결과를 내는지 보는 공용 예제. "
        "python -m ml.prepare --fixture로 다시 만든다. UI-PRMD(PDDL 1.0) Kinect 기록에서 관절 "
        "8개만 뽑았다.",
        "joints": list(F.JOINTS8),
        "channels": list(F.CHANNEL_NAMES),
        "tolerance": 1e-4,
        "cases": cases,
    }
    FIXTURE.parent.mkdir(parents=True, exist_ok=True)
    FIXTURE.write_text(json.dumps(doc, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"저장: {FIXTURE} · 사례 {len(cases)}개")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m ml.prepare", description=__doc__)
    ap.add_argument("--check", action="store_true", help="기록 수·형식·좌표 합성 확인")
    ap.add_argument("--figures", action="store_true", help="뼈대 그림 저장(ml/figures)")
    ap.add_argument(
        "--fixture", action="store_true", help="공용 예제 저장(tests/fixtures/features)"
    )
    args = ap.parse_args(argv)
    code = 0
    if args.check:
        code |= check()
    if args.figures:
        from ml import figures

        code |= figures.main(RAW, FIGURES)
    if args.fixture:
        code |= fixture()
    if not (args.check or args.figures or args.fixture):
        return build()
    return code


if __name__ == "__main__":
    sys.exit(main())
