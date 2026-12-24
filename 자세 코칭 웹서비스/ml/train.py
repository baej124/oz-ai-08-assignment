"""세 모델을 사람 단위 교차검증으로 비교한다(SPEC 8.3).

    python -m ml.train --cv subject

운동마다 10명 중 1명을 빼고 학습해 뺀 사람으로 평가하는 일을 10번 한다
(같은 사람이 학습과 평가에 동시에 들어가지 않는다).
하이퍼파라미터는 ml.models에 미리 정한 값 그대로이며 이 결과를 보고 고치지 않는다.

지표(운동별): AUROC, Macro-F1(문턱 0.5), Brier 점수, 사람별 AUROC와 그 최솟값,
사람 단위 부트스트랩 95% 신뢰구간, 모델 간 AUROC 차이의 짝지은 부트스트랩 신뢰구간.
선택: 더 단순한 모델에서 시작해, 더 복잡한 모델의 AUROC 차이 신뢰구간 하한이 0보다 클 때만 바꾼다.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import brier_score_loss, f1_score, roc_auc_score

from ml import models as M
from ml import prepare as P
from ml import ui_prmd as U

OUT_DIR = Path(__file__).resolve().parent.parent / "models" / "pose-classifier" / M.VERSION
CV_RESULTS = OUT_DIR / "cv_results.json"
BOOTSTRAP = 2000


def _auroc(y: np.ndarray, p: np.ndarray) -> float:
    return float(roc_auc_score(y, p)) if len(np.unique(y)) == 2 else float("nan")


def cross_validate(
    x: np.ndarray, y: np.ndarray, dur: np.ndarray, subj: np.ndarray, name: str, sid: str
) -> np.ndarray:
    """사람 하나씩 빼고 학습한 모델의 예측(그 사람의 기록에 대한 P(올바름))을 모은다."""
    oof = np.full(len(y), np.nan)
    for s in np.unique(subj):
        test = subj == s
        model = M.make_model(name, sid)
        model.fit(x[~test], y[~test], dur[~test])
        oof[test] = model.predict(x[test], dur[test])
    if not np.isfinite(oof).all():
        raise ValueError(f"{sid}/{name}: 예측에 NaN이 있습니다")
    return oof


def subject_bootstrap(
    y: np.ndarray, subj: np.ndarray, preds: dict[str, np.ndarray], rng: np.random.Generator
) -> dict[str, np.ndarray]:
    """사람을 복원 추출해 AUROC 분포를 만든다.

    모든 모델에 같은 추출을 써서 짝지은 차이를 구할 수 있게 한다.
    """
    people = np.unique(subj)
    idx_of = {s: np.flatnonzero(subj == s) for s in people}
    out: dict[str, list[float]] = {k: [] for k in preds}
    for _ in range(BOOTSTRAP):
        pick = rng.choice(people, size=len(people), replace=True)
        idx = np.concatenate([idx_of[s] for s in pick])
        for k, p in preds.items():
            out[k].append(_auroc(y[idx], p[idx]))
    return {k: np.array(v) for k, v in out.items()}


def _ci(v: np.ndarray) -> list[float]:
    v = v[np.isfinite(v)]
    return [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))]


def evaluate(
    sid: str, x: np.ndarray, y: np.ndarray, dur: np.ndarray, subj: np.ndarray, seed: int
) -> dict[str, Any]:
    preds: dict[str, np.ndarray] = {}
    seconds: dict[str, float] = {}
    for name in M.MODEL_NAMES:
        t0 = time.perf_counter()
        preds[name] = cross_validate(x, y, dur, subj, name, sid)
        seconds[name] = round(time.perf_counter() - t0, 1)

    print(f"  {sid}: 교차검증 " + " · ".join(f"{k} {v}초" for k, v in seconds.items()))
    boot = subject_bootstrap(y, subj, preds, np.random.default_rng(seed))
    result: dict[str, Any] = {
        "n": len(y),
        "n_correct": int(y.sum()),
        "models": {},
        "differences": {},
    }
    for name, p in preds.items():
        per_subject = {int(s): _auroc(y[subj == s], p[subj == s]) for s in np.unique(subj)}
        result["models"][name] = {
            "auroc": _auroc(y, p),
            "auroc_ci95": _ci(boot[name]),
            "macro_f1": float(f1_score(y, (p >= 0.5).astype(int), average="macro")),
            # 규칙 점수는 넘은 정도를 확률 모양으로 바꾼 것일 뿐 확률로 맞춘 값이 아니어서 Brier를
            # 매기지 않는다
            "brier": None if name == "rules" else float(brier_score_loss(y, p)),
            "per_subject_auroc": per_subject,
            "min_subject_auroc": float(min(per_subject.values())),
        }
    names = list(M.MODEL_NAMES)
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            d = boot[b] - boot[a]
            result["differences"][f"{b}-{a}"] = {
                "auroc_diff": result["models"][b]["auroc"] - result["models"][a]["auroc"],
                "ci95": _ci(d),
            }

    def pick(candidates: list[str]) -> str:
        best = candidates[0]
        for c in candidates[1:]:
            key = f"{c}-{best}" if f"{c}-{best}" in result["differences"] else None
            if key is not None and result["differences"][key]["ci95"][0] > 0:
                best = c
        return best

    result["selected"] = pick(names)
    # 섀도 모드로 내보낼 학습 모델(규칙은 이미 화면 엔진에서 돌고 있으므로 학습 모델 중에서 고른다)
    result["shadow_model"] = pick([n for n in names if n != "rules"])
    result["predictions"] = {k: [round(float(v), 6) for v in p] for k, p in preds.items()}
    return result


def _fmt_ci(ci: list[float]) -> str:
    return f"[{ci[0]:.3f}, {ci[1]:.3f}]"


def run(cv: str) -> int:
    if cv != "subject":
        print("지원하는 교차검증은 --cv subject 뿐입니다")
        return 2
    import torch

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    d = P.load_processed()
    out: dict[str, Any] = {
        "feature_schema": "feat-v1",
        "data_hash": str(d["data_hash"]),
        "cv": "leave-one-subject-out (10 folds)",
        "bootstrap": {"resamples": BOOTSTRAP, "unit": "subject"},
        "seed": M.SEED,
        "lgbm_params": M.LGBM_PARAMS,
        "cnn": {"epochs": M.CNN_EPOCHS, "lr": M.CNN_LR, "weight_decay": M.CNN_WEIGHT_DECAY},
        "exercises": {},
    }
    print(
        f"데이터 해시 {out['data_hash'][:16]}… · 기록 {len(d['y'])}개 · 사람 단위 교차검증(10명 "
        "중 1명씩 제외)"
    )
    header = (
        f"{'운동':<13}{'모델':<6}{'AUROC':>7} {'95% CI':<17}{'F1':>6}{'Brier':>7}{'사람별 최저':>9}"
    )
    print(header)
    for mv, (sid, _) in U.MOVEMENTS.items():
        m = d["movement"] == mv
        res = evaluate(sid, d["X"][m], d["y"][m], d["duration_s"][m], d["subject"][m], M.SEED + mv)
        res["episode_keys"] = {
            "subject": d["subject"][m].tolist(),
            "episode": d["episode"][m].tolist(),
            "y": d["y"][m].tolist(),
        }
        out["exercises"][sid] = res
        for name, r in res["models"].items():
            brier = "-" if r["brier"] is None else f"{r['brier']:.3f}"
            print(
                f"{sid:<13}{name:<6}{r['auroc']:>7.3f} {_fmt_ci(r['auroc_ci95']):<17}"
                f"{r['macro_f1']:>6.3f}{brier:>7}{r['min_subject_auroc']:>9.3f}"
            )
        diffs = " · ".join(
            f"{k} {v['auroc_diff']:+.3f} {_fmt_ci(v['ci95'])}"
            for k, v in res["differences"].items()
        )
        print(f"{'':<13}차이 {diffs}")
        print(f"{'':<13}선택 {res['selected']} · 섀도 모드 {res['shadow_model']}")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    CV_RESULTS.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"저장: {CV_RESULTS}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--cv", default="subject", help="교차검증 방식(subject만 지원)")
    return run(ap.parse_args(argv).cv)


if __name__ == "__main__":
    raise SystemExit(main())
