"""학습된 모델을 정규화까지 포함한 ONNX 하나로 변환한다.

입력 ``x``: (batch, 64, 57) float32 원시 윈도우. 출력은 ``MonitorModel.OUTPUTS`` 순서다.
변환 뒤 PyTorch와 출력을 비교하고, 로봇 4대 묶음 추론 지연을 잰다.

실행:
    python -m ml.export
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import onnxruntime as ort
import torch

from ml.evaluate import load_models
from ml.models import MonitorModel
from ml.windows import load_split
from shared.paths import ARTIFACTS, DATA

ONNX_NAME = "monitor.onnx"
OPSET = 17
TOLERANCE = 1e-4


def build_monitor(art: Path) -> MonitorModel:
    """학습 결과로 서빙용 묶음 모델을 만든다."""
    ae, tcn, _ = load_models(art)
    return MonitorModel(ae, tcn).eval()


def export_onnx(model: MonitorModel, path: Path) -> None:
    """ONNX로 저장한다. 배치 크기는 가변이다.

    torch 2.16의 기본 내보내기(dynamo)는 onnxscript가 필요하다. 의존성을 늘리지 않으려고
    TorchScript 기반 내보내기(``dynamo=False``)를 쓴다.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        torch.onnx.export(
            model,
            (torch.zeros(4, 64, 57),),
            str(path),
            dynamo=False,
            opset_version=OPSET,
            input_names=["x"],
            output_names=list(MonitorModel.OUTPUTS),
            dynamic_axes={"x": {0: "batch"}, **{o: {0: "batch"} for o in MonitorModel.OUTPUTS}},
        )


def session(path: Path, threads: int = 1) -> ort.InferenceSession:
    """CPU 추론 세션."""
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = threads
    opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), sess_options=opts, providers=["CPUExecutionProvider"])


def max_abs_error(model: MonitorModel, sess: ort.InferenceSession, x: np.ndarray) -> dict:
    """PyTorch와 ONNX 출력의 최대 절대 오차 (출력별)."""
    with torch.no_grad():
        ref = [t.numpy() for t in model(torch.from_numpy(x))]
    got = sess.run(None, {"x": x})
    return {
        name: float(np.max(np.abs(r - g)))
        for name, r, g in zip(MonitorModel.OUTPUTS, ref, got, strict=True)
    }


def latency(sess: ort.InferenceSession, x: np.ndarray, runs: int = 1000) -> dict:
    """묶음 추론 1회의 지연 (ms)."""
    for _ in range(50):
        sess.run(None, {"x": x})
    ts = []
    for _ in range(runs):
        t0 = time.perf_counter()
        sess.run(None, {"x": x})
        ts.append((time.perf_counter() - t0) * 1000)
    return {
        "batch": int(x.shape[0]),
        "runs": runs,
        "p50_ms": float(np.percentile(ts, 50)),
        "p95_ms": float(np.percentile(ts, 95)),
    }


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="ONNX 변환")
    parser.add_argument("--artifacts", type=Path, default=ARTIFACTS)
    parser.add_argument("--data", type=Path, default=DATA / "v2", help="비교용 실제 윈도우")
    args = parser.parse_args(argv)

    model = build_monitor(args.artifacts)
    path = args.artifacts / ONNX_NAME
    export_onnx(model, path)
    sess = session(path)

    ws = load_split(args.data, "test")
    rng = np.random.default_rng(0)
    x = ws.batch(np.sort(rng.choice(len(ws), 256, replace=False)))
    err = max_abs_error(model, sess, x)
    lat = latency(sess, x[:4])
    info = {
        "onnx": ONNX_NAME,
        "opset": OPSET,
        "input": {"name": "x", "shape": ["batch", 64, 57], "dtype": "float32", "normalized": False},
        "outputs": list(MonitorModel.OUTPUTS),
        "max_abs_error_vs_torch": err,
        "tolerance": TOLERANCE,
        "latency_4_robots": lat,
        "onnxruntime_threads": 1,
        "size_kb": round(path.stat().st_size / 1024, 1),
    }
    (args.artifacts / "export.json").write_text(json.dumps(info, indent=2), encoding="utf-8")

    worst = max(err.values())
    print(f"저장: {path} ({info['size_kb']} KB, opset {OPSET})")
    print("PyTorch 대비 최대 절대 오차 (실제 test 윈도우 256개):")
    for k, v in err.items():
        print(f"  {k:14s} {v:.2e}")
    print(
        f"로봇 4대 묶음 추론 (스레드 1, {lat['runs']}회): "
        f"p50 {lat['p50_ms']:.2f} ms, p95 {lat['p95_ms']:.2f} ms"
    )
    ok = worst <= TOLERANCE and lat["p95_ms"] <= 50.0
    print(
        f"\n완료 조건: 오차 ≤ {TOLERANCE:g} {'통과' if worst <= TOLERANCE else '실패'}, "
        f"p95 ≤ 50 ms {'통과' if lat['p95_ms'] <= 50 else '실패'}"
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
