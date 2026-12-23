"""오토인코더와 멀티태스크 TCN 학습 (SPEC 7.1, 7.2).

임계값은 validation에서만 정해 ``thresholds.json``에 저장한다. test는 보지 않는다.

실행:
    python -m ml.train --data data/v2 --max-epochs 1
    python -m ml.train --data data/v2
"""

from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import torch
from torch import nn

from ml.models import ConvAutoencoder, MultiTaskTCN, Normalizer
from ml.windows import EXCLUDE, WindowSet, load_split
from shared.classes import FAULT_CLASSES
from shared.paths import ARTIFACTS

#: 이상 임계값 백분위수 (SPEC 7.1)
ANOMALY_PERCENTILE = 99.5
#: 표준편차 하한. 항상 0인 채널(예: 속도 명령 vy)이 0으로 나뉘지 않게 한다.
STD_FLOOR = 1e-2


def set_seed(seed: int) -> None:
    """모든 난수 시드를 고정한다."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def norm_stats(ws: WindowSet, max_windows: int, rng: np.random.Generator) -> tuple:
    """정상 train 윈도우의 채널별 평균과 표준편차.

    Args:
        ws: train 윈도우.
        max_windows: 통계에 쓸 최대 윈도우 수.
        rng: 표본 추출용 난수 생성기.

    Returns:
        (평균, 표준편차) 각각 (57,) 텐서.
    """
    idx = np.flatnonzero(ws.pure_normal)
    if len(idx) > max_windows:
        idx = rng.choice(idx, max_windows, replace=False)
    x = ws.batch(np.sort(idx)).reshape(-1, ws.frames.shape[1]).astype(np.float64)
    mean, std = x.mean(0), np.maximum(x.std(0), STD_FLOOR)
    return torch.tensor(mean, dtype=torch.float32), torch.tensor(std, dtype=torch.float32)


def _batches(n: int, size: int, rng: np.random.Generator | None):
    order = rng.permutation(n) if rng is not None else np.arange(n)
    for i in range(0, n, size):
        yield order[i : i + size]


# ---------------------------------------------------------------------------
# 오토인코더
# ---------------------------------------------------------------------------


def ae_loss(model: ConvAutoencoder, x: torch.Tensor) -> torch.Tensor:
    """정규화 공간의 평균 제곱 복원 오차."""
    z, r = model.reconstruct(x)
    return ((z - r) ** 2).mean()


@torch.no_grad()
def ae_scores(model: ConvAutoencoder, ws: WindowSet, idx: np.ndarray, batch: int = 1024):
    """윈도우들의 이상 점수."""
    model.eval()
    out = []
    for b in _batches(len(idx), batch, None):
        out.append(model(torch.from_numpy(ws.batch(idx[b])))[0].numpy())
    return np.concatenate(out) if out else np.zeros(0)


def train_ae(
    train: WindowSet, val: WindowSet, normalizer: Normalizer, args, log: dict
) -> ConvAutoencoder:
    """정상 윈도우만으로 오토인코더를 학습한다 (조기 종료)."""
    rng = np.random.default_rng(args.seed)
    model = ConvAutoencoder()
    model.norm.load_state_dict(normalizer.state_dict())
    opt = torch.optim.Adam(model.parameters(), lr=1e-3)
    tr_idx = np.flatnonzero(train.pure_normal)
    max_epochs = args.ae_epochs or args.max_epochs
    va_idx = np.flatnonzero(val.pure_normal)
    best, best_state, bad = float("inf"), None, 0
    for epoch in range(1, max_epochs + 1):
        t0 = time.perf_counter()
        model.train()
        total = 0.0
        for b in _batches(len(tr_idx), args.batch, rng):
            x = torch.from_numpy(train.batch(tr_idx[b]))
            loss = ae_loss(model, x)
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(b)
        val_loss = float(ae_scores(model, val, va_idx).mean())
        tr_loss = total / len(tr_idx)
        log["ae"].append({"epoch": epoch, "train": tr_loss, "val": val_loss})
        print(
            f"  AE  epoch {epoch:2d}  train {tr_loss:.4f}  val {val_loss:.4f}  "
            f"({time.perf_counter() - t0:.0f}초)",
            flush=True,
        )
        if val_loss < best - 1e-5:
            best, bad = val_loss, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= args.patience:
                break
    model.load_state_dict(best_state)
    return model.eval()


# ---------------------------------------------------------------------------
# 멀티태스크 TCN
# ---------------------------------------------------------------------------


class TCNLoss:
    """SPEC 7.2의 손실: 고장 CE + λj·m·관절 CE + λf·낙상 BCE."""

    def __init__(
        self,
        train: WindowSet,
        lambda_j: float = 1.0,
        lambda_f: float = 1.0,
        class_weight: str = "sqrt",
    ):
        """클래스 가중치와 낙상 양성 가중치를 train 분포로 정한다.

        Args:
            train: train 윈도우.
            lambda_j: 관절 손실 가중치.
            lambda_f: 낙상 손실 가중치.
            class_weight: ``inverse``(빈도의 역수) 또는 ``sqrt``(역수의 제곱근, 완화).
        """
        labels = train.fault[train.fault != EXCLUDE]
        counts = np.bincount(labels, minlength=len(FAULT_CLASSES)).astype(np.float64)
        w = counts.sum() / np.maximum(counts, 1)
        if class_weight == "sqrt":
            w = np.sqrt(w)
        elif class_weight != "inverse":
            raise ValueError(f"알 수 없는 클래스 가중치: {class_weight}")
        w = w / w.mean()
        self.class_weight = torch.tensor(w, dtype=torch.float32)
        pos = max(int(train.fall.sum()), 1)
        neg = len(train) - pos
        self.pos_weight = torch.tensor(min(neg / pos, 50.0), dtype=torch.float32)
        self.lambda_j, self.lambda_f = lambda_j, lambda_f
        self.fault_ce = nn.CrossEntropyLoss(weight=self.class_weight, ignore_index=EXCLUDE)
        self.joint_ce = nn.CrossEntropyLoss(ignore_index=-1)
        self.fall_bce = nn.BCEWithLogitsLoss(pos_weight=self.pos_weight)

    def __call__(self, out, fault, joint, fall) -> torch.Tensor:
        """배치 손실."""
        f_logit, j_logit, fall_logit = out
        loss = self.fault_ce(f_logit, fault) + self.lambda_f * self.fall_bce(fall_logit, fall)
        if (joint >= 0).any():
            loss = loss + self.lambda_j * self.joint_ce(j_logit, joint)
        return loss


def _labels(ws: WindowSet, idx: np.ndarray):
    return (
        torch.from_numpy(ws.fault[idx].astype(np.int64)),
        torch.from_numpy(ws.joint[idx].astype(np.int64)),
        torch.from_numpy(ws.fall[idx].astype(np.float32)),
    )


@torch.no_grad()
def tcn_predict(model: MultiTaskTCN, ws: WindowSet, idx: np.ndarray, batch: int = 1024):
    """확률 예측 (고장 (N,5), 관절 (N,8), 낙상 (N,))."""
    model.eval()
    fs, js, ps = [], [], []
    for b in _batches(len(idx), batch, None):
        f, j, p = model(torch.from_numpy(ws.batch(idx[b])))
        fs.append(f.softmax(-1).numpy())
        js.append(j.softmax(-1).numpy())
        ps.append(torch.sigmoid(p).numpy())
    return np.concatenate(fs), np.concatenate(js), np.concatenate(ps)


@torch.no_grad()
def tcn_val_loss(model, ws: WindowSet, crit: TCNLoss, batch: int = 1024) -> float:
    """Validation 손실."""
    model.eval()
    total = 0.0
    for b in _batches(len(ws), batch, None):
        out = model(torch.from_numpy(ws.batch(b)))
        total += crit(out, *_labels(ws, b)).item() * len(b)
    return total / len(ws)


def train_tcn(
    train: WindowSet, val: WindowSet, normalizer: Normalizer, args, log: dict
) -> MultiTaskTCN:
    """멀티태스크 TCN을 학습한다 (조기 종료)."""
    rng = np.random.default_rng(args.seed + 1)
    model = MultiTaskTCN(dropout=args.dropout)
    model.norm.load_state_dict(normalizer.state_dict())
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    crit = TCNLoss(train, class_weight=args.class_weight)
    max_epochs = args.tcn_epochs or args.max_epochs
    log["tcn_class_weight"] = crit.class_weight.tolist()
    log["tcn_fall_pos_weight"] = float(crit.pos_weight)
    best, best_state, bad = float("inf"), None, 0
    for epoch in range(1, max_epochs + 1):
        t0 = time.perf_counter()
        model.train()
        total = 0.0
        for b in _batches(len(train), args.batch, rng):
            out = model(torch.from_numpy(train.batch(b)))
            loss = crit(out, *_labels(train, b))
            opt.zero_grad()
            loss.backward()
            opt.step()
            total += loss.item() * len(b)
        val_loss = tcn_val_loss(model, val, crit)
        tr_loss = total / len(train)
        log["tcn"].append({"epoch": epoch, "train": tr_loss, "val": val_loss})
        print(
            f"  TCN epoch {epoch:2d}  train {tr_loss:.4f}  val {val_loss:.4f}  "
            f"({time.perf_counter() - t0:.0f}초)",
            flush=True,
        )
        if val_loss < best - 1e-5:
            best, bad = val_loss, 0
            best_state = {k: v.clone() for k, v in model.state_dict().items()}
        else:
            bad += 1
            if bad >= args.patience:
                break
    model.load_state_dict(best_state)
    return model.eval()


# ---------------------------------------------------------------------------
# 임계값 (validation만 사용)
# ---------------------------------------------------------------------------


def best_f1_threshold(score: np.ndarray, label: np.ndarray) -> tuple[float, float]:
    """F1이 가장 높은 임계값.

    Args:
        score: 점수 (클수록 양성).
        label: 0/1 라벨.

    Returns:
        (임계값, F1).
    """
    cands = np.unique(np.quantile(score, np.linspace(0.5, 0.9995, 400)))
    best_t, best_f1 = float(cands[-1]), -1.0
    pos = label.sum()
    for t in cands:
        pred = score > t
        tp = float((pred & (label == 1)).sum())
        fp = float((pred & (label == 0)).sum())
        f1 = 2 * tp / max(2 * tp + fp + (pos - tp), 1e-9)
        if f1 > best_f1:
            best_t, best_f1 = float(t), f1
    return best_t, best_f1


def thresholds_from_val(ae: ConvAutoencoder, tcn: MultiTaskTCN, val: WindowSet) -> dict:
    """validation으로 이상·낙상 임계값과 기울기 규칙 임계값을 정한다."""
    normal_idx = np.flatnonzero(val.pure_normal)
    tau_a = float(np.percentile(ae_scores(ae, val, normal_idx), ANOMALY_PERCENTILE))
    _, _, fall_p = tcn_predict(tcn, val, np.arange(len(val)))
    tau_f, f1_f = best_f1_threshold(fall_p, val.fall)
    tilt_t, f1_t = best_f1_threshold(val.tilt, val.fall)
    return {
        "anomaly": tau_a,
        "anomaly_rule": f"정상 validation 윈도우 {len(normal_idx)}개 점수의 "
        f"{ANOMALY_PERCENTILE} 백분위수",
        "fall": tau_f,
        "fall_rule": f"validation 윈도우 낙상 F1 최대 (F1 {f1_f:.3f})",
        "tilt_rule_rad": tilt_t,
        "tilt_rule": f"비교용 기울기 규칙. validation 윈도우 낙상 F1 최대 (F1 {f1_t:.3f})",
        "anomaly_consecutive": 3,
        "fall_consecutive": 2,
    }


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="모델 학습")
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=ARTIFACTS)
    parser.add_argument("--max-epochs", type=int, default=30, help="두 모델 공통 최대 에포크")
    parser.add_argument("--ae-epochs", type=int, default=0, help="0이면 --max-epochs")
    parser.add_argument("--tcn-epochs", type=int, default=0, help="0이면 --max-epochs")
    parser.add_argument("--lr", type=float, default=1e-3, help="TCN 학습률")
    parser.add_argument("--weight-decay", type=float, default=0.0, help="TCN weight decay")
    parser.add_argument("--dropout", type=float, default=0.1, help="TCN dropout")
    parser.add_argument("--class-weight", choices=["inverse", "sqrt"], default="inverse")
    parser.add_argument("--patience", type=int, default=4)
    parser.add_argument("--batch", type=int, default=256)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--threads", type=int, default=0, help="0이면 PyTorch 기본값")
    args = parser.parse_args(argv)

    set_seed(args.seed)
    if args.threads:
        torch.set_num_threads(args.threads)
    t0 = time.perf_counter()
    train, val = load_split(args.data, "train"), load_split(args.data, "validation")
    print(
        f"윈도우: train {len(train):,} (정상 {int(train.pure_normal.sum()):,}), "
        f"validation {len(val):,} ({time.perf_counter() - t0:.0f}초)"
    )
    if set(np.unique(train.episode)) & set(np.unique(val.episode)):
        print("오류: train과 validation이 에피소드를 공유한다")
        return 1

    mean, std = norm_stats(train, 20_000, np.random.default_rng(args.seed))
    normalizer = Normalizer(mean, std)
    log: dict = {"ae": [], "tcn": [], "args": {k: str(v) for k, v in vars(args).items()}}

    ae = train_ae(train, val, normalizer, args, log)
    tcn = train_tcn(train, val, normalizer, args, log)
    thr = thresholds_from_val(ae, tcn, val)

    args.out.mkdir(parents=True, exist_ok=True)
    torch.save(ae.state_dict(), args.out / "ae.pt")
    torch.save(tcn.state_dict(), args.out / "tcn.pt")
    (args.out / "thresholds.json").write_text(
        json.dumps(thr, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    log["finished_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    log["elapsed_s"] = round(time.perf_counter() - t0, 1)
    log["data"] = str(args.data)
    (args.out / "train_log.json").write_text(
        json.dumps(log, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    print(f"\n저장: {args.out} ({log['elapsed_s']:.0f}초)")
    print(
        f"이상 임계값 {thr['anomaly']:.4f}, 낙상 임계값 {thr['fall']:.3f}, "
        f"기울기 규칙 {np.degrees(thr['tilt_rule_rad']):.1f}°"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
