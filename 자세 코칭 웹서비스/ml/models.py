"""비교 모델 세 가지(SPEC 8.3): ① 규칙만 ② 요약 통계 + LightGBM ③ 소형 1D-CNN.

하이퍼파라미터는 미리 정한 값을 그대로 쓴다. 평가용(남겨 둔 사람) 데이터를 보면서 고치지 않는다.
모든 모델은 운동마다 따로 만들고, "올바른 동작일 확률"(P(올바름))을 낸다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
import yaml
from numpy.typing import NDArray

F32 = NDArray[np.float32]
F64 = NDArray[np.float64]

SEED = 20261224
# 모델 묶음 버전. 바꾸면 models/pose-classifier/<버전>/ 에 따로 저장되어 이전 버전으로 되돌릴 수
# 있다.
VERSION = "v1"
EXERCISES_DIR = Path(__file__).resolve().parent.parent / "exercises"

# 채널 번호(ml.features.CHANNEL_NAMES)
KNEE_A, KNEE_B, HIP_A, HIP_B, TRUNK_FWD, TRUNK_LAT, PELVIS, SHANK = range(8)


class Model(Protocol):
    def fit(self, x: F32, y: NDArray[np.int8], duration: F32) -> None: ...
    def predict(self, x: F32, duration: F32) -> F64: ...


# ── ① 규칙만 ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class RuleCheck:
    """운동 정의 YAML의 규칙 하나를 8채널로 옮긴 것. 반복 첫 시점을 기준값으로 본다."""

    rule_id: str
    channel: int | None  # None이면 반복 시간 규칙
    threshold: float
    absolute: bool = False  # 기준값과의 차이를 절댓값으로 본다(골반처럼 방향이 정해지지 않은 것)


# YAML 규칙 이름 → 채널. 8채널로 옮길 수 없는 규칙(목표 대비 깊이, 무릎 안쪽 비율)은 쓰지 않는다.
_RULE_CHANNEL: dict[str, tuple[int | None, bool]] = {
    "trunk_lean": (TRUNK_FWD, False),
    "trunk_upright": (TRUNK_FWD, False),
    "knee_straight": (KNEE_A, False),
    "pelvis_tilt": (PELVIS, True),
    "too_fast": (None, False),
}


def rule_checks(exercise_id: str) -> list[RuleCheck]:
    """exercises/<id>.yaml에서 옮길 수 있는 규칙과 임계값을 읽는다(임계값은 고치지 않는다)."""
    doc = yaml.safe_load((EXERCISES_DIR / f"{exercise_id}.yaml").read_text(encoding="utf-8"))
    out: list[RuleCheck] = []
    for r in doc["rules"]:
        if r["id"] not in _RULE_CHANNEL:
            continue
        channel, absolute = _RULE_CHANNEL[r["id"]]
        when = r["when"]
        if channel is None:  # "rep_duration_s < 1.5"
            out.append(RuleCheck(r["id"], None, float(when.split("<")[1])))
        else:  # "<metric> > baseline.<metric> + 15"
            out.append(RuleCheck(r["id"], channel, float(when.split("+")[1]), absolute))
    return out


class RulesModel:
    """규칙을 넘은 정도(넘은 양 ÷ 임계값)의 최댓값 m으로 점수를 낸다.

    P(올바름) = 1 / (1 + e^(4(m−1))).

    m > 1이면 규칙 하나 이상을 넘은 것(P < 0.5). 학습하지 않는다.
    """

    def __init__(self, exercise_id: str) -> None:
        self.checks = rule_checks(exercise_id)

    def fit(self, x: F32, y: NDArray[np.int8], duration: F32) -> None:
        return None

    def margin(self, x: F32, duration: F32) -> F64:
        m = np.zeros(len(x))
        for c in self.checks:
            if c.channel is None:
                v = (c.threshold - duration.astype(np.float64)) / c.threshold + 1.0
            else:
                d = x[:, :, c.channel].astype(np.float64) - x[:, :1, c.channel]
                v = (np.abs(d) if c.absolute else d).max(axis=1) / c.threshold
            m = np.maximum(m, v)
        return m

    def predict(self, x: F32, duration: F32) -> F64:
        return 1.0 / (1.0 + np.exp(4.0 * (self.margin(x, duration) - 1.0)))


# ── ② 요약 통계 + LightGBM ────────────────────────────────────────────────

STAT_NAMES = (
    "mean",
    "std",
    "min",
    "max",
    "range",
    "start",
    "end",
    "argmax",
    "argmin",
    "q1",
    "q2",
    "q3",
)


def summary_stats(x: F32) -> F32:
    """[N, 64, 8] → [N, 96]

    채널마다 평균, 표준편차, 최소, 최대, 범위, 처음, 끝, 최대·최소 시점(0~1),
    1/4·2/4·3/4 시점의 값. ONNX 그래프(ml.export)도 같은 계산을 한다.
    """
    x = x.astype(np.float32)
    steps = x.shape[1]
    feats = [
        x.mean(1),
        x.std(1),
        x.min(1),
        x.max(1),
        x.max(1) - x.min(1),
        x[:, 0],
        x[:, -1],
        x.argmax(1).astype(np.float32) / (steps - 1),
        x.argmin(1).astype(np.float32) / (steps - 1),
        x[:, 16],
        x[:, 32],
        x[:, 48],
    ]
    # [stat, N, C] → [N, stat × C] (통계 하나에 채널 8개씩)
    return np.stack(feats, axis=1).reshape(len(x), -1).astype(np.float32)


LGBM_PARAMS: dict[str, Any] = {
    "n_estimators": 200,
    "learning_rate": 0.05,
    "num_leaves": 7,
    "min_child_samples": 10,
    "subsample": 0.8,
    "subsample_freq": 1,
    "colsample_bytree": 0.8,
    "reg_lambda": 1.0,
    "random_state": SEED,
    "n_jobs": 1,
    "verbose": -1,
}


class LgbmModel:
    def __init__(self) -> None:
        import lightgbm as lgb

        self.clf = lgb.LGBMClassifier(**LGBM_PARAMS)

    def fit(self, x: F32, y: NDArray[np.int8], duration: F32) -> None:
        self.clf.fit(summary_stats(x), y)

    def predict(self, x: F32, duration: F32) -> F64:
        proba = np.asarray(self.clf.predict_proba(summary_stats(x)), dtype=np.float64)
        return proba[:, 1]


# ── ③ 소형 1D-CNN ─────────────────────────────────────────────────────────

CNN_EPOCHS = 300
CNN_LR = 1e-3
CNN_WEIGHT_DECAY = 1e-3


def make_cnn(mean: F32, std: F32) -> Any:
    """입력 정규화(학습 데이터의 채널별 평균·표준편차)를 모델 안에 넣는다. 출력은 P(올바름)."""
    import torch
    from torch import nn

    class Cnn(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.register_buffer("mean", torch.tensor(mean).view(1, 1, -1))
            self.register_buffer("std", torch.tensor(std).view(1, 1, -1))
            self.net = nn.Sequential(
                nn.Conv1d(8, 16, 5, padding=2),
                nn.ReLU(),
                nn.MaxPool1d(2),
                nn.Conv1d(16, 16, 5, padding=2),
                nn.ReLU(),
                nn.AdaptiveAvgPool1d(1),
                nn.Flatten(),
                nn.Dropout(0.2),
                nn.Linear(16, 1),
            )

        mean: torch.Tensor
        std: torch.Tensor

        def forward(self, x: torch.Tensor) -> torch.Tensor:  # x: [N, 64, 8]
            z = ((x - self.mean) / self.std).transpose(1, 2)
            return torch.sigmoid(self.net(z)).squeeze(1)

    return Cnn()


class CnnModel:
    def __init__(self) -> None:
        self.net: Any = None

    def fit(self, x: F32, y: NDArray[np.int8], duration: F32) -> None:
        import torch

        torch.manual_seed(SEED)
        mean = x.reshape(-1, x.shape[2]).mean(0).astype(np.float32)
        std = (x.reshape(-1, x.shape[2]).std(0) + 1e-3).astype(np.float32)
        self.net = make_cnn(mean, std)
        opt = torch.optim.AdamW(self.net.parameters(), lr=CNN_LR, weight_decay=CNN_WEIGHT_DECAY)
        xt = torch.tensor(x, dtype=torch.float32)
        yt = torch.tensor(y, dtype=torch.float32)
        loss_fn = torch.nn.BCELoss()
        self.net.train()
        for _ in range(CNN_EPOCHS):
            opt.zero_grad()
            loss = loss_fn(self.net(xt), yt)
            loss.backward()
            opt.step()
        self.net.eval()

    def predict(self, x: F32, duration: F32) -> F64:
        import torch

        with torch.no_grad():
            return np.asarray(
                self.net(torch.tensor(x, dtype=torch.float32)).numpy(), dtype=np.float64
            )


MODEL_NAMES = ("rules", "lgbm", "cnn")
# 단순한 순서(차이가 불확실하면 앞쪽을 고른다, SPEC 8.3)
SIMPLICITY = {"rules": 0, "lgbm": 1, "cnn": 2}


def make_model(name: str, exercise_id: str) -> Model:
    if name == "rules":
        return RulesModel(exercise_id)
    if name == "lgbm":
        return LgbmModel()
    if name == "cnn":
        return CnnModel()
    raise ValueError(name)
