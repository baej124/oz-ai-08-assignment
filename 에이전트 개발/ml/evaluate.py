"""테스트셋 평가 (SPEC 7.3).

임계값은 ``thresholds.json``(validation에서 정함)을 그대로 쓴다. 이 스크립트는 임계값을
바꾸지 않는다.

실행:
    python -m ml.evaluate --data data/v2 --split test
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from sklearn.metrics import (
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    roc_auc_score,
)

from ml.models import ConvAutoencoder, MultiTaskTCN
from ml.train import ae_scores, tcn_predict
from ml.windows import EXCLUDE, WindowSet, load_split
from shared import dataset as ds
from shared.classes import FAULT_CLASSES, SEVERITY_RANGES
from shared.paths import ARTIFACTS

STEP_S = 0.1  # 윈도우 간격
EVENT_CLOSE_S = 2.0  # SPEC 8.2: 2초 동안 정상이면 닫는다
FAULT_FALL_CLASSES = ("motor_weak", "joint_friction", "imu_bias")

#: SPEC 7.3의 잠정 목표: (과제, 지표, 키 경로, 목표, 방향)
TARGETS = [
    ("이상 탐지", "윈도우 AUROC", ("anomaly", "auroc"), 0.95, ">="),
    (
        "이상 탐지",
        "정상 주행 10분당 오경보 이벤트",
        ("anomaly", "false_alarm_per_10min"),
        1.0,
        "<=",
    ),
    ("고장 분류", "Macro-F1", ("classification", "macro_f1"), 0.85, ">="),
    ("의심 관절", "Top-1 정확도", ("joint", "top1"), 0.80, ">="),
    ("낙상 예측 (고장)", "낙상 에피소드 Recall", ("fall", "model", "fault", "recall"), 0.80, ">="),
]

LIMITATIONS = [
    "모든 데이터가 MuJoCo 시뮬레이션이다. 실물 로봇에서 같은 성능을 주장할 수 없다.",
    "고장은 순간적으로 들어가는 단순 모델이다. 서서히 진행되는 고장, 복합 고장은 없다.",
    "로봇 1종, 정책 1개, 평지만 사용했다. 정책이 바뀌면 다시 학습해야 한다.",
    "오토인코더는 학습 범위를 벗어난 정상 동작도 이상으로 볼 수 있다.",
    "외란에 의한 낙상은 0.3초 안팎에 끝나 미리 경고할 근거가 거의 없다.",
]


def load_models(art: Path) -> tuple[ConvAutoencoder, MultiTaskTCN, dict]:
    """학습된 모델과 임계값을 읽는다.

    Raises:
        FileNotFoundError: 학습 결과가 없을 때.
    """
    for name in ("ae.pt", "tcn.pt", "thresholds.json"):
        if not (art / name).exists():
            raise FileNotFoundError(f"{art / name}이 없다. 먼저 python -m ml.train을 실행한다.")
    ae, tcn = ConvAutoencoder(), MultiTaskTCN()
    ae.load_state_dict(torch.load(art / "ae.pt", weights_only=True))
    tcn.load_state_dict(torch.load(art / "tcn.pt", weights_only=True))
    thr = json.loads((art / "thresholds.json").read_text(encoding="utf-8"))
    return ae.eval(), tcn.eval(), thr


# ---------------------------------------------------------------------------
# 실시간 규칙 흉내: 연속 n회 초과 → 이벤트/경고
# ---------------------------------------------------------------------------


def event_opens(t: np.ndarray, above: np.ndarray, consecutive: int) -> list[float]:
    """연속 ``consecutive``회 초과면 이벤트를 열고, 2초 동안 초과가 없으면 닫는다.

    Args:
        t: 윈도우 끝 시각 (오름차순).
        above: 임계값 초과 여부.
        consecutive: 여는 데 필요한 연속 횟수.

    Returns:
        이벤트가 열린 시각 목록.
    """
    opens, run, is_open, quiet = [], 0, False, 0.0
    for ti, a in zip(t, above, strict=True):
        run = run + 1 if a else 0
        if not is_open and run >= consecutive:
            is_open, quiet = True, 0.0
            opens.append(float(ti))
        elif is_open:
            quiet = 0.0 if a else quiet + STEP_S
            if quiet >= EVENT_CLOSE_S - 1e-6:
                is_open = False
    return opens


def _severity_bin(cls: str, s: float) -> str:
    lo, hi = SEVERITY_RANGES[cls]
    k = min(2, int(3 * (s - lo) / (hi - lo)))
    return ("약", "중", "강")[k]


def _auroc(y: np.ndarray, s: np.ndarray) -> float | None:
    return float(roc_auc_score(y, s)) if len(np.unique(y)) == 2 else None


# ---------------------------------------------------------------------------
# 평가
# ---------------------------------------------------------------------------


def evaluate(data: Path, split: str, art: Path) -> dict:
    """분할 하나를 평가해 지표 사전을 만든다."""
    ae, tcn, thr = load_models(art)
    ws: WindowSet = load_split(data, split)
    index = ds.read_index(data).set_index("episode_id")
    splits = ds.read_splits(data)
    if split == "test" and set(splits["test"]) & set(splits["train"]):
        raise RuntimeError("test와 train이 에피소드를 공유한다")

    all_idx = np.arange(len(ws))
    score = ae_scores(ae, ws, all_idx)
    fault_p, joint_p, fall_p = tcn_predict(tcn, ws, all_idx)
    meta = index.loc[ws.episode]
    cls_w = meta.fault_class.to_numpy()
    sev_w = meta.severity.to_numpy()

    out: dict = {
        "split": split,
        "data": str(data),
        "created_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "windows": int(len(ws)),
        "episodes": int(len(np.unique(ws.episode))),
        "thresholds": thr,
    }

    # ---- 이상 탐지 -----------------------------------------------------------
    lab = ws.anomaly >= 0
    y, s = ws.anomaly[lab], score[lab]
    anom: dict = {"auroc": _auroc(y, s)}
    neg = lab & (ws.anomaly == 0)
    anom["auroc_by_class"] = {}
    anom["auroc_by_severity"] = {}
    for c in FAULT_CLASSES[1:]:
        pos = lab & (ws.anomaly == 1) & (cls_w == c)
        m = neg | pos
        anom["auroc_by_class"][c] = _auroc(ws.anomaly[m], score[m])
        anom["auroc_by_severity"][c] = {}
        bins = np.array(
            [_severity_bin(c, v) if c == cw else "" for cw, v in zip(cls_w, sev_w, strict=True)]
        )
        for b in ("약", "중", "강"):
            mb = neg | (pos & (bins == b))
            anom["auroc_by_severity"][c][b] = _auroc(ws.anomaly[mb], score[mb])

    tau_a, n_a = thr["anomaly"], thr.get("anomaly_consecutive", 3)
    false_events, normal_s = 0, 0.0
    det: dict[str, list] = {c: [] for c in FAULT_CLASSES[1:]}
    pre_onset_false = 0
    for eid in np.unique(ws.episode):
        m = ws.episode == eid
        row = index.loc[eid]
        opens = event_opens(ws.t_end[m], score[m] > tau_a, n_a)
        if row.fault_class == "normal":
            false_events += len(opens)
            normal_s += m.sum() * STEP_S
        else:
            onset = float(row.onset_t)
            pre_onset_false += sum(o < onset for o in opens)
            after = [o - onset for o in opens if o >= onset]
            det[row.fault_class].append(
                {
                    "delay": after[0] if after else None,
                    "sev": _severity_bin(row.fault_class, row.severity),
                }
            )
    anom["false_alarm_events"] = false_events
    anom["normal_minutes"] = round(normal_s / 60.0, 2)
    anom["false_alarm_per_10min"] = false_events / (normal_s / 600.0) if normal_s else None
    anom["false_alarm_before_onset_in_fault_episodes"] = int(pre_onset_false)
    anom["detection"] = {}
    for c, rows in det.items():
        delays = [r["delay"] for r in rows if r["delay"] is not None]
        anom["detection"][c] = {
            "episodes": len(rows),
            "rate": len(delays) / len(rows) if rows else None,
            "median_delay_s": float(np.median(delays)) if delays else None,
            "rate_by_severity": {
                b: (
                    sum(r["delay"] is not None for r in rows if r["sev"] == b)
                    / max(1, sum(r["sev"] == b for r in rows))
                )
                for b in ("약", "중", "강")
            },
        }
    out["anomaly"] = anom

    # ---- 고장 분류 -----------------------------------------------------------
    fm = ws.fault != EXCLUDE
    yt, yp = ws.fault[fm], fault_p[fm].argmax(1)
    labels = list(range(len(FAULT_CLASSES)))
    p, r, f, n = precision_recall_fscore_support(
        yt, yp, labels=labels, average=None, zero_division=0
    )
    clf: dict = {
        "macro_f1": float(f1_score(yt, yp, labels=labels, average="macro")),
        "labels": list(FAULT_CLASSES),
        "confusion": confusion_matrix(yt, yp, labels=labels).tolist(),
        "per_class": {
            c: {"precision": float(p[i]), "recall": float(r[i]), "f1": float(f[i]), "n": int(n[i])}
            for i, c in enumerate(FAULT_CLASSES)
        },
        "accuracy_by_severity": {},
    }
    for c in FAULT_CLASSES[1:]:
        ci = FAULT_CLASSES.index(c)
        clf["accuracy_by_severity"][c] = {}
        for b in ("약", "중", "강"):
            mb = (
                fm
                & (ws.fault == ci)
                & np.array(
                    [
                        cw == c and _severity_bin(c, v) == b
                        for cw, v in zip(cls_w, sev_w, strict=True)
                    ]
                )
            )
            clf["accuracy_by_severity"][c][b] = (
                float((fault_p[mb].argmax(1) == ci).mean()) if mb.any() else None
            )
    out["classification"] = clf

    # ---- 의심 관절 -----------------------------------------------------------
    jm = ws.joint >= 0
    out["joint"] = {
        "top1": float((joint_p[jm].argmax(1) == ws.joint[jm]).mean()) if jm.any() else None,
        "windows": int(jm.sum()),
    }

    # ---- 낙상 예측: 모델 vs 기울기 규칙 ---------------------------------------
    def fall_eval(signal: np.ndarray, tau: float, consecutive: int) -> dict:
        res = {"fault": [], "push": [], "false_warning": [], "no_fall_episodes": 0}
        for eid in np.unique(ws.episode):
            m = ws.episode == eid
            row = index.loc[eid]
            warns = event_opens(ws.t_end[m], signal[m] > tau, consecutive)
            onset = float(row.onset_t) if not _nan(row.onset_t) else 0.0
            if row.fell:
                after = [w for w in warns if w >= onset and w < row.fall_t]
                lead = float(row.fall_t - after[0]) if after else None
                key = "push" if row.fault_class == "push" else "fault"
                if row.fault_class in FAULT_FALL_CLASSES or row.fault_class == "push":
                    res[key].append(lead)
            else:
                res["no_fall_episodes"] += 1
                res["false_warning"].append(bool(warns))

        def summ(leads: list) -> dict:
            got = [x for x in leads if x is not None]
            return {
                "fall_episodes": len(leads),
                "recall": len(got) / len(leads) if leads else None,
                "median_lead_s": float(np.median(got)) if got else None,
            }

        return {
            "fault": summ(res["fault"]),
            "push": summ(res["push"]),
            "false_warning_rate": float(np.mean(res["false_warning"]))
            if res["false_warning"]
            else None,
            "no_fall_episodes": res["no_fall_episodes"],
        }

    out["fall"] = {
        "model": fall_eval(fall_p, thr["fall"], thr.get("fall_consecutive", 2)),
        "tilt_rule": fall_eval(ws.tilt, thr["tilt_rule_rad"], thr.get("fall_consecutive", 2)),
        "window_auroc_model": _auroc(ws.fall, fall_p),
        "window_auroc_tilt": _auroc(ws.fall, ws.tilt),
    }

    # ---- 목표 대비 ------------------------------------------------------------
    out["targets"] = []
    for task, metric, path, target, op in TARGETS:
        v = out
        for k in path:
            v = v.get(k) if isinstance(v, dict) else None
        met = None if v is None else (v >= target if op == ">=" else v <= target)
        out["targets"].append(
            {"task": task, "metric": metric, "target": f"{op} {target}", "value": v, "met": met}
        )
    out["limitations"] = LIMITATIONS
    return out


def _nan(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def _fmt(v, digits=3) -> str:
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.{digits}f}"
    return str(v)


def report(m: dict) -> str:
    """지표를 마크다운 표로 만든다."""
    lines = [
        f"## {m['split']} 분할 평가 ({m['episodes']}개 에피소드, 윈도우 {m['windows']:,}개)",
        "",
    ]
    lines += ["| 과제 | 지표 | 목표 | 결과 | 달성 |", "|---|---|---|---|---|"]
    for t in m["targets"]:
        ok = "-" if t["met"] is None else ("달성" if t["met"] else "미달")
        lines.append(f"| {t['task']} | {t['metric']} | {t['target']} | {_fmt(t['value'])} | {ok} |")
    fm, ft = m["fall"]["model"], m["fall"]["tilt_rule"]
    lines += [
        "",
        "### 낙상 예측: 모델과 기울기 규칙 비교",
        "",
        "| 방법 | 고장 낙상 Recall | 고장 선행 시간 중앙값 | 외란 낙상 Recall "
        "| 외란 선행 시간 중앙값 | 넘어지지 않은 에피소드 경고 비율 |",
        "|---|---|---|---|---|---|",
    ]
    for name, f in (("모델 (TCN)", fm), ("기울기 규칙", ft)):
        lines.append(
            f"| {name} | {_fmt(f['fault']['recall'])} ({f['fault']['fall_episodes']}개) "
            f"| {_fmt(f['fault']['median_lead_s'], 2)}초 | {_fmt(f['push']['recall'])} "
            f"({f['push']['fall_episodes']}개) | {_fmt(f['push']['median_lead_s'], 2)}초 "
            f"| {_fmt(f['false_warning_rate'])} |"
        )
    a = m["anomaly"]
    lines += [
        "",
        "### 이상 탐지 세부",
        "",
        f"- 정상 에피소드 {a['normal_minutes']}분에서 오경보 이벤트 {a['false_alarm_events']}건, "
        f"고장 에피소드의 주입 전 구간에서 {a['false_alarm_before_onset_in_fault_episodes']}건",
        "",
        "| 고장 | AUROC | AUROC 약/중/강 | 이벤트 탐지율 | 탐지율 약/중/강 | 탐지 지연 중앙값 |",
        "|---|---|---|---|---|---|",
    ]
    for c in FAULT_CLASSES[1:]:
        sv = a["auroc_by_severity"][c]
        d = a["detection"][c]
        rs = d["rate_by_severity"]
        lines.append(
            f"| {c} | {_fmt(a['auroc_by_class'][c])} "
            f"| {_fmt(sv['약'])} / {_fmt(sv['중'])} / {_fmt(sv['강'])} "
            f"| {_fmt(d['rate'])} "
            f"| {_fmt(rs['약'], 2)} / {_fmt(rs['중'], 2)} / {_fmt(rs['강'], 2)} "
            f"| {_fmt(d['median_delay_s'], 2)}초 |"
        )
    c = m["classification"]
    lines += ["", "### 고장 분류 혼동 행렬 (행: 실제, 열: 예측)", ""]
    lines.append("| 실제 \\ 예측 | " + " | ".join(c["labels"]) + " | F1 |")
    lines.append("|---" * (len(c["labels"]) + 2) + "|")
    for i, lab in enumerate(c["labels"]):
        lines.append(
            f"| {lab} | "
            + " | ".join(str(v) for v in c["confusion"][i])
            + f" | {c['per_class'][lab]['f1']:.3f} |"
        )
    lines += [
        "",
        "강도 구간별 분류 정확도 (약/중/강): "
        + ", ".join(
            f"{k} {_fmt(v['약'], 2)}/{_fmt(v['중'], 2)}/{_fmt(v['강'], 2)}"
            for k, v in c["accuracy_by_severity"].items()
        ),
    ]
    lines += [f"\n의심 관절 Top-1: {_fmt(m['joint']['top1'])} (윈도우 {m['joint']['windows']:,}개)"]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="모델 평가")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--split", default="test", choices=ds.SPLITS)
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    args = parser.parse_args(argv)
    t0 = time.perf_counter()
    m = evaluate(args.data, args.split, args.artifacts)
    name = "metrics.json" if args.split == "test" else f"metrics_{args.split}.json"
    (args.artifacts / name).write_text(
        json.dumps(m, indent=2, ensure_ascii=False, default=_json_default), encoding="utf-8"
    )
    print(report(m))
    print(f"\n저장: {args.artifacts / name} ({time.perf_counter() - t0:.0f}초)")
    return 0


def _json_default(o):
    if isinstance(o, np.generic):
        return o.item()
    raise TypeError(type(o))


if __name__ == "__main__":
    sys.exit(main())
