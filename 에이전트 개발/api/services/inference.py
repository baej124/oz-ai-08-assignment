"""AI 추론: 로봇별 최근 64프레임 버퍼와 묶음 추론 (SPEC 6.6, 7).

학습과 같은 ``shared.features.frames_to_channels``로 채널을 만들고, 정규화가 들어 있는
``artifacts/monitor.onnx``에 원시 윈도우를 넣는다.
"""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort

from shared import paths
from shared.channels import SUSPECT_JOINTS, WINDOW
from shared.classes import FAULT_CLASSES
from shared.features import REQUIRED_FIELDS, frames_to_channels

OUTPUTS = ("anomaly_score", "channel_error", "fault_probs", "joint_probs", "fall_prob")


@dataclass
class AIResult:
    """윈도우 하나의 AI 결과."""

    anomaly_score: float
    channel_error: np.ndarray  # (57,)
    fault_probs: dict[str, float]
    joint_probs: dict[str, float]
    fall_prob: float
    latency_ms: float

    def to_json(self, thresholds: Mapping[str, float]) -> dict:
        """SPEC 9.4의 AI 결과 형식."""
        top_joint = max(self.joint_probs, key=self.joint_probs.get)
        return {
            "anomaly_score": round(self.anomaly_score, 4),
            "anomaly_threshold": round(float(thresholds["anomaly"]), 4),
            "fault_probs": {k: round(v, 4) for k, v in self.fault_probs.items()},
            "joint_probs": {top_joint: round(self.joint_probs[top_joint], 4)},
            "fall_prob": round(self.fall_prob, 4),
            "fall_threshold": round(float(thresholds["fall"]), 4),
            "latency_ms": round(self.latency_ms, 2),
        }


class FrameBuffer:
    """로봇 한 대의 최근 ``WINDOW``프레임 (57채널)."""

    def __init__(self, size: int = WINDOW) -> None:
        """빈 버퍼를 만든다."""
        self.size = size
        self.data = np.zeros((size, 57), dtype=np.float32)
        self.count = 0

    def clear(self) -> None:
        """비운다 (시연 초기화, 다시 연결)."""
        self.count = 0

    def push(self, samples: Mapping[str, Sequence]) -> None:
        """텔레메트리의 ``samples``(5프레임)를 넣는다.

        Raises:
            KeyError, ValueError: 필드가 없거나 모양이 맞지 않을 때.
        """
        rows = frames_to_channels({k: np.asarray(samples[k]) for k in REQUIRED_FIELDS})
        n = len(rows)
        self.data = np.roll(self.data, -n, axis=0)
        self.data[-n:] = rows
        self.count = min(self.size, self.count + n)

    @property
    def ready(self) -> bool:
        """64프레임이 찼으면 True."""
        return self.count >= self.size

    def window(self) -> np.ndarray:
        """(64, 57) 윈도우."""
        return self.data.copy()


class Monitor:
    """ONNX 모니터 모델 하나로 여러 로봇을 묶어 추론한다."""

    def __init__(self, artifacts: Path = paths.ARTIFACTS, threads: int = 1) -> None:
        """모델과 임계값을 불러온다.

        Raises:
            FileNotFoundError: 모델이나 임계값 파일이 없을 때.
        """
        onnx_path = artifacts / "monitor.onnx"
        thr_path = artifacts / "thresholds.json"
        for p in (onnx_path, thr_path):
            if not p.exists():
                raise FileNotFoundError(f"모델 파일이 없다: {p}")
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = ort.InferenceSession(
            str(onnx_path), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self.thresholds: dict = json.loads(thr_path.read_text(encoding="utf-8"))
        self.metrics_path = artifacts / "metrics.json"

    def infer(self, windows: Mapping[str, np.ndarray]) -> dict[str, AIResult]:
        """로봇 id → (64, 57) 윈도우를 한 번에 추론한다."""
        if not windows:
            return {}
        ids = list(windows)
        x = np.stack([windows[i] for i in ids]).astype(np.float32)
        t0 = time.perf_counter()
        out = self.session.run(list(OUTPUTS), {"x": x})
        ms = (time.perf_counter() - t0) * 1000
        score, ch_err, fault, joint, fall = out
        res = {}
        for k, rid in enumerate(ids):
            res[rid] = AIResult(
                anomaly_score=float(score[k]),
                channel_error=np.asarray(ch_err[k]),
                fault_probs={c: float(p) for c, p in zip(FAULT_CLASSES, fault[k], strict=True)},
                joint_probs={j: float(p) for j, p in zip(SUSPECT_JOINTS, joint[k], strict=True)},
                fall_prob=float(fall[k]),
                latency_ms=ms,
            )
        return res
