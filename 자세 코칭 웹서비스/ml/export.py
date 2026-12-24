"""운동마다 섀도 모드 모델을 전체 데이터로 다시 학습해 ONNX로 내보내고 모델 카드를 만든다.

    python -m ml.export        (먼저 python -m ml.train --cv subject)

계약: 입력 "features" float32 [N, 64, 8](feat-v1), 출력 "p_correct" float32 [N](올바른 동작일 확률).
내보낸 뒤 ONNX Runtime 결과와 파이썬 모델 결과의 최대 차이가 1e-4 이하인지 확인하고, 넘으면 종료
코드 1로 끝낸다.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np

from ml import features as F
from ml import models as M
from ml import prepare as P
from ml import ui_prmd as U
from ml.train import CV_RESULTS, OUT_DIR

MAX_DIFF = 1e-4
# 추적 튐: 이웃한 64시점 사이에서 이보다 크게 바뀌면 센다(모델 카드 한계)
JUMP_DEG = 45.0
OPSET = 15  # onnxmltools 1.17의 LightGBM 변환이 지원하는 최고 버전
METADATA = OUT_DIR / "metadata.json"
MODEL_CARD = OUT_DIR / "MODEL_CARD.md"


def model_version(sid: str, kind: str, data_hash: str) -> str:
    return f"pose-{M.VERSION}-{sid}-{kind}-{data_hash[:8]}"


# ── LightGBM: 요약 통계 그래프 + LightGBM 그래프 ───────────────────────────


def _stats_nodes() -> tuple[list[Any], list[Any]]:
    """features [N, 64, 8] → stats [N, 96]. ml.models.summary_stats와 같은 순서·같은 계산."""
    from onnx import TensorProto, helper

    last = F.STEPS - 1

    def const(name: str, value: Any, dtype: int) -> Any:
        arr = np.asarray(value)
        return helper.make_tensor(name, dtype, arr.shape, arr.flatten().tolist())

    inits = [
        const("c_last", float(last), TensorProto.FLOAT),
        *[const(f"c_i{i}", i, TensorProto.INT64) for i in (0, 16, 32, 48, last)],
    ]
    n = helper.make_node
    nodes = [
        n("ReduceMean", ["features"], ["s_mean"], axes=[1], keepdims=0),
        n("ReduceMean", ["features"], ["s_mean_k"], axes=[1], keepdims=1),
        n("Sub", ["features", "s_mean_k"], ["s_dev"]),
        n("Mul", ["s_dev", "s_dev"], ["s_dev2"]),
        n("ReduceMean", ["s_dev2"], ["s_var"], axes=[1], keepdims=0),
        n("Sqrt", ["s_var"], ["s_std"]),
        n("ReduceMin", ["features"], ["s_min"], axes=[1], keepdims=0),
        n("ReduceMax", ["features"], ["s_max"], axes=[1], keepdims=0),
        n("Sub", ["s_max", "s_min"], ["s_range"]),
        n("ArgMax", ["features"], ["s_amax_i"], axis=1, keepdims=0),
        n("Cast", ["s_amax_i"], ["s_amax_f"], to=TensorProto.FLOAT),
        n("Div", ["s_amax_f", "c_last"], ["s_amax"]),
        n("ArgMin", ["features"], ["s_amin_i"], axis=1, keepdims=0),
        n("Cast", ["s_amin_i"], ["s_amin_f"], to=TensorProto.FLOAT),
        n("Div", ["s_amin_f", "c_last"], ["s_amin"]),
        *[
            n("Gather", ["features", f"c_i{i}"], [f"s_at{i}"], axis=1)
            for i in (0, last, 16, 32, 48)
        ],
        n(
            "Concat",
            [
                "s_mean",
                "s_std",
                "s_min",
                "s_max",
                "s_range",
                "s_at0",
                f"s_at{last}",
                "s_amax",
                "s_amin",
                "s_at16",
                "s_at32",
                "s_at48",
            ],
            ["stats"],
            axis=1,
        ),
    ]
    return nodes, inits


def lgbm_onnx(model: M.LgbmModel) -> Any:
    import onnx
    from onnx import TensorProto, helper
    from onnxmltools import convert_lightgbm
    from onnxmltools.convert.common.data_types import FloatTensorType

    lg = convert_lightgbm(
        model.clf,
        initial_types=[("stats", FloatTensorType([None, len(M.STAT_NAMES) * F.CHANNELS]))],
        zipmap=False,
        target_opset=OPSET,
    )
    prob = next(o.name for o in lg.graph.output if o.name != lg.graph.output[0].name)
    stats_nodes, stats_inits = _stats_nodes()
    tail = [
        helper.make_node("Gather", [prob, "c_one"], ["p_correct"], axis=1),
    ]
    graph = helper.make_graph(
        stats_nodes + list(lg.graph.node) + tail,
        "pose_lgbm",
        [helper.make_tensor_value_info("features", TensorProto.FLOAT, ["N", F.STEPS, F.CHANNELS])],
        [helper.make_tensor_value_info("p_correct", TensorProto.FLOAT, ["N"])],
        initializer=stats_inits
        + list(lg.graph.initializer)
        + [helper.make_tensor("c_one", TensorProto.INT64, [], [1])],
    )
    out = helper.make_model(graph, opset_imports=list(lg.opset_import), producer_name="ml.export")
    out.ir_version = lg.ir_version
    onnx.checker.check_model(out, full_check=True)
    return out


def cnn_onnx(model: M.CnnModel, path: Path) -> Any:
    import onnx
    import torch

    dummy = torch.zeros(2, F.STEPS, F.CHANNELS)
    torch.onnx.export(
        model.net,
        (dummy,),
        str(path),
        input_names=["features"],
        output_names=["p_correct"],
        dynamic_axes={"features": {0: "N"}, "p_correct": {0: "N"}},
        opset_version=OPSET,
        dynamo=False,
    )
    out = onnx.load(str(path))
    onnx.checker.check_model(out, full_check=True)
    return out


def ort_predict(path: Path, x: np.ndarray) -> np.ndarray:
    import onnxruntime as ort

    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    (out,) = sess.run(["p_correct"], {"features": x.astype(np.float32)})
    return np.asarray(out, dtype=np.float64)


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export() -> int:
    import onnx
    import torch

    torch.set_num_threads(1)
    torch.use_deterministic_algorithms(True)
    if not CV_RESULTS.exists():
        print(f"교차검증 결과가 없습니다: {CV_RESULTS} (python -m ml.train --cv subject)")
        return 1
    cv = json.loads(CV_RESULTS.read_text(encoding="utf-8"))
    d = P.load_processed()
    data_hash = str(d["data_hash"])
    if cv["data_hash"] != data_hash:
        print("교차검증 결과와 학습 데이터의 해시가 다릅니다. 교차검증을 다시 돌리세요.")
        return 1
    meta: dict[str, Any] = {
        "version": M.VERSION,
        "feature_schema": F.FEATURE_SCHEMA,
        "input": {"name": "features", "dtype": "float32", "shape": ["N", F.STEPS, F.CHANNELS]},
        "output": {"name": "p_correct", "dtype": "float32", "shape": ["N"]},
        "data_hash": data_hash,
        "shadow": True,
        "max_diff_limit": MAX_DIFF,
        "models": {},
        "tracking_jumps": {},
    }
    problems = 0
    print(f"{'운동':<13}{'모델':<6}{'파일':<22}{'최대 차이':>12}  {'1개씩':>10}")
    for mv, (sid, _) in U.MOVEMENTS.items():
        m = d["movement"] == mv
        x, y, dur = d["X"][m], d["y"][m], d["duration_s"][m]
        jumps = np.abs(np.diff(x, axis=1)).max(axis=(1, 2)) > JUMP_DEG
        meta["tracking_jumps"][sid] = int(jumps.sum())
        kind = cv["exercises"][sid]["shadow_model"]
        model = M.make_model(kind, sid)
        model.fit(x, y, dur)
        ref = model.predict(x, dur)
        path = OUT_DIR / f"{sid}.onnx"
        if isinstance(model, M.LgbmModel):
            onnx.save(lgbm_onnx(model), str(path))
        elif isinstance(model, M.CnnModel):
            cnn_onnx(model, path)
        else:
            raise ValueError(kind)
        got = ort_predict(path, x)
        diff = float(np.max(np.abs(got - ref)))
        single = max(
            float(abs(ort_predict(path, x[i : i + 1])[0] - ref[i])) for i in range(0, len(x), 17)
        )
        ok = diff <= MAX_DIFF and single <= MAX_DIFF
        problems += 0 if ok else 1
        print(
            f"{sid:<13}{kind:<6}{path.name:<22}{diff:>12.2e}  "
            f"{single:>10.2e}{'' if ok else '  ← 기준 넘음'}"
        )
        cvm = cv["exercises"][sid]["models"][kind]
        meta["models"][sid] = {
            "model_version": model_version(sid, kind, data_hash),
            "kind": kind,
            "file": path.name,
            "sha256": sha256(path),
            "selected_in_cv": cv["exercises"][sid]["selected"],
            "train_n": len(y),
            "max_abs_diff": diff,
            "max_abs_diff_batch1": single,
            "cv": {
                k: cvm[k] for k in ("auroc", "auroc_ci95", "macro_f1", "brier", "min_subject_auroc")
            },
        }
    METADATA.write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    MODEL_CARD.write_text(model_card(cv, meta), encoding="utf-8")
    print(f"저장: {METADATA}")
    print(f"저장: {MODEL_CARD}")
    if problems:
        print(f"변환 오차가 {MAX_DIFF:g}를 넘은 모델이 {problems}개입니다.")
        return 1
    print(f"변환 오차 기준({MAX_DIFF:g}) 이내: {len(meta['models'])}개 모델")
    return 0


# ── 모델 카드 ────────────────────────────────────────────────────────────

_NAMES = {"rules": "규칙만", "lgbm": "요약 통계 + LightGBM", "cnn": "소형 1D-CNN"}
_PRMD = {sid: en for sid, en in U.MOVEMENTS.values()}


def _ko(sid: str) -> str:
    """서비스 운동 이름(운동 정의 YAML의 name)과 대응한 UI-PRMD 동작 이름"""
    import yaml

    doc = yaml.safe_load((M.EXERCISES_DIR / f"{sid}.yaml").read_text(encoding="utf-8"))
    return f"{doc['name']} ← {_PRMD[sid]}"


def _ci(ci: list[float]) -> str:
    return f"{ci[0]:.3f} ~ {ci[1]:.3f}"


def model_card(cv: dict[str, Any], meta: dict[str, Any]) -> str:
    L: list[str] = []
    a = L.append
    a(f"# 자세 분류 모델 카드 ({meta['version']})")
    a("")
    a(
        "> 이 파일은 `python -m ml.export`가 `cv_results.json`과 `metadata.json`의 숫자로 "
        "만듭니다. 손으로 고치지 않습니다."
    )
    a("")
    a("## 요약")
    a("")
    a(
        "- **상태: 섀도 모드.** 결과를 서버에 저장만 하고 회원·코치 화면에는 보여주지 "
        "않습니다(SPEC 8.1)."
    )
    a(
        "- 승격 조건(SPEC 8.4)의 웹캠 검증 세트가 아직 없으므로 어떤 운동도 승격 조건을 충족하지 "
        "않습니다."
    )
    a(
        "- 역할: 반복 1회가 기준 동작과 비슷한지 확률(`p_correct`)로 나타냅니다. 이유는 말하지 "
        "않으며, 이유는 규칙이 설명합니다."
    )
    a(
        f"- 입력: `{meta['feature_schema']}` 8채널 × 64시점(어깨·엉덩이·무릎·발목 좌표에서 계산). "
        "출력: `p_correct` [N]."
    )
    a(f"- 학습 데이터: UI-PRMD Kinect 좌표(PDDL 1.0), 데이터 해시 `{meta['data_hash']}`.")
    a("")
    a(
        "| 운동 | 섀도 모델 | 버전 | 교차검증 AUROC (95% CI) | 사람별 최저 AUROC | 교차검증 선택 "
        "| 변환 최대 차이 |"
    )
    a("|---|---|---|---|---|---|---|")
    for sid, mm in meta["models"].items():
        c = mm["cv"]
        a(
            f"| {_ko(sid)} (`{sid}`) | {_NAMES[mm['kind']]} | `{mm['model_version']}` | "
            f"{c['auroc']:.3f} ({_ci(c['auroc_ci95'])}) "
            f"| {c['min_subject_auroc']:.3f} | {_NAMES[mm['selected_in_cv']]} | "
            f"{max(mm['max_abs_diff'], mm['max_abs_diff_batch1']):.1e} |"
        )
    a("")
    a(
        "교차검증 선택은 SPEC 8.3의 규칙(차이가 불확실하면 더 단순한 모델)을 따릅니다. 더 복잡한 "
        "모델의 AUROC 차이에 대한 "
        "사람 단위 부트스트랩 95% 신뢰구간 하한이 0보다 클 때만 더 복잡한 모델을 고릅니다. 규칙은 "
        "이미 화면 엔진에서 돌고 있으므로 "
        "섀도 모드로 내보내는 모델은 학습 모델(LightGBM, 1D-CNN) 중에서 같은 규칙으로 고릅니다. "
        "교차검증에서 규칙이 선택된 운동은 "
        "학습 모델이 규칙보다 낫다는 근거가 없다는 뜻입니다."
    )
    a("")
    a("## 평가 방법")
    a("")
    a(
        "- 사람 단위 교차검증: 운동마다 10명 중 1명을 빼고 학습해 뺀 사람으로 평가하기를 10번 "
        f"합니다. 기록 {sum(e['n'] for e in cv['exercises'].values())}개."
    )
    a(
        f"- 신뢰구간: 사람을 복원 추출하는 부트스트랩 {cv['bootstrap']['resamples']}회의 2.5·97.5 "
        "백분위. "
        "모델 간 차이는 같은 추출에서 짝지어 계산합니다."
    )
    a(
        "- Macro-F1은 문턱 0.5 기준입니다. Brier 점수는 확률을 내는 학습 모델에만 매깁니다(규칙 "
        "점수는 확률로 맞춘 값이 아닙니다)."
    )
    a(
        "- 하이퍼파라미터는 미리 정한 값 그대로입니다(평가 데이터를 보고 고치지 않음). LightGBM: "
        f"`{json.dumps(cv['lgbm_params'])}`. "
        f"1D-CNN: 합성곱 2층(16채널), 전체 배치 AdamW, `{json.dumps(cv['cnn'])}`. 난수 시드 "
        f"{cv['seed']}."
    )
    a(
        "- 규칙 모델: 운동 정의 YAML의 임계값 중 8채널로 옮길 수 있는 것(상체 앞 기울기, 다리 "
        "들기의 무릎 굽힘, 옆 런지의 골반 기울기, "
        "반복 시간)만 씁니다. 반복 첫 시점을 기준값으로 보고, 넘은 정도의 최댓값으로 점수를 "
        "냅니다. 목표 대비 깊이·높이와 무릎 안쪽 비율 규칙은 "
        "개인 목표나 화면 좌표가 필요해 넣지 않았습니다."
    )
    a("")
    a("## 운동별 결과")
    for sid, e in cv["exercises"].items():
        a("")
        a(f"### {_ko(sid)} (`{sid}`) · 기록 {e['n']}개(올바른 동작 {e['n_correct']}개)")
        a("")
        a("| 모델 | AUROC | 95% CI | Macro-F1 | Brier | 사람별 최저 AUROC |")
        a("|---|---|---|---|---|---|")
        for k, r in e["models"].items():
            brier = "-" if r["brier"] is None else f"{r['brier']:.3f}"
            a(
                f"| {_NAMES[k]} | {r['auroc']:.3f} | {_ci(r['auroc_ci95'])} | {r['macro_f1']:.3f} "
                f"| {brier} | {r['min_subject_auroc']:.3f} |"
            )
        a("")
        a("| AUROC 차이 | 값 | 95% CI |")
        a("|---|---|---|")
        for k, v in e["differences"].items():
            b, c = k.split("-")
            a(f"| {_NAMES[b]} − {_NAMES[c]} | {v['auroc_diff']:+.3f} | {_ci(v['ci95'])} |")
        a("")
        subjects = sorted(e["models"]["rules"]["per_subject_auroc"], key=int)
        a("| 사람 | " + " | ".join(_NAMES[k] for k in e["models"]) + " |")
        a("|---|" + "---|" * len(e["models"]))
        for s in subjects:
            a(
                f"| s{int(s):02d} | "
                + " | ".join(f"{e['models'][k]['per_subject_auroc'][s]:.2f}" for k in e["models"])
                + " |"
            )
    a("")
    a("## 변환 오차")
    a("")
    a(
        f"전체 데이터로 다시 학습한 모델을 ONNX(opset {OPSET})로 바꾼 뒤, 같은 운동의 기록 전부를 "
        "ONNX Runtime과 파이썬 모델에 넣어 "
        f"`p_correct`의 최대 절대 차이를 쟀습니다(기준 {meta['max_diff_limit']:g} 이하). 한 개씩 "
        "넣는 경우도 따로 확인했습니다."
    )
    a("")
    a("| 운동 | 파일 | SHA-256 | 묶음 최대 차이 | 1개씩 최대 차이 |")
    a("|---|---|---|---|---|")
    for sid, mm in meta["models"].items():
        a(
            f"| `{sid}` | `{mm['file']}` | `{mm['sha256'][:16]}…` | {mm['max_abs_diff']:.1e} | "
            f"{mm['max_abs_diff_batch1']:.1e} |"
        )
    a("")
    a("## 한계")
    a("")
    for item in LIMITATIONS:
        a(f"- {item}")
    jumps = " · ".join(f"`{k}` {v}개" for k, v in meta["tracking_jumps"].items())
    a(
        f"- **추적 튐:** 64시점 사이에 한 채널이라도 {JUMP_DEG:g}°를 넘게 바뀐 기록 수"
        f"(운동마다 200개 중): "
        f"{jumps}. 거르지 않고 그대로 학습했습니다."
    )
    a("")
    a("## 되돌리기")
    a("")
    a(
        "모델 묶음은 `models/pose-classifier/<버전>/`에 버전별로 저장합니다. 서버는 저장하는 "
        "점수마다 `model_version`을 함께 남기므로, "
        "버전 폴더를 이전 것으로 바꾸면 이전 모델로 돌아갑니다. 새 버전은 `ml/models.py`의 "
        "`VERSION`을 올려 만듭니다."
    )
    a("")
    return "\n".join(L)


LIMITATIONS = (
    "**센서 차이:** 학습은 Kinect v2 깊이 센서 좌표, 사용은 웹캠 MediaPipe 월드 좌표입니다. 관절 "
    "위치의 정의와 잡음이 달라 "
    "교차검증 숫자가 웹캠에서 그대로 나온다는 보장이 없습니다. 그래서 승격 전에는 웹캠 검증 "
    "세트가 반드시 필요합니다.",
    "**사람 수:** 건강한 성인 10명뿐입니다. 사람별 결과의 편차가 크고 신뢰구간이 넓습니다. 나이, "
    "체형, 이동 능력이 다른 회원에게 "
    "일반화된다는 근거가 없습니다.",
    "**잘못된 동작은 연기입니다:** UI-PRMD의 잘못된 동작은 참가자가 일부러 흉내 낸 것이라 실제 "
    "회원의 서툰 동작과 모양과 정도가 "
    "다를 수 있습니다.",
    "**운동 대응:** UI-PRMD 동작을 서비스 운동에 대응시켰습니다(Deep squat→스쿼트, Hurdle "
    "step→무릎 높이 들기, Inline lunge→제자리 런지, "
    "Side lunge→옆 런지, Sit to stand→앉았다 일어서기, Standing active straight leg raise→다리 "
    "앞으로 들기). 서비스의 동작 안내와 "
    "완전히 같지 않습니다.",
    "**좌표 합성:** 원본은 허리만 절대 좌표이고 나머지는 부모 관절 기준 값입니다. 회전 순서 후보 "
    "12개를 디딤발 발목의 흔들림으로 비교해 "
    "고른 방식(ADR 0005)으로 전신 좌표를 만들었습니다. 디딤발 흔들림 중앙값은 1~4 cm이지만 0이 "
    "아닙니다.",
    "**단위:** 논문은 mm라고 적었지만 실제 값은 cm 단위로 보입니다(정강이 길이 평균 38 cm). "
    "각도만 쓰므로 결과에는 영향이 없습니다.",
    "**움직이는 다리:** 논문 표 4의 다리 기록과 자동 판정을 비교했습니다. 제자리 런지는 표 4가 "
    "뒷다리를 적은 것으로 해석하고 앞다리를 "
    "움직이는 쪽으로 판정했으며, s01의 기록은 이 해석과 맞지 않습니다(200개 중 20개).",
    "**반복 분할:** UI-PRMD는 사람이 미리 나눈 반복 1회 단위입니다. 서비스는 횟수 상태 머신이 "
    "반복을 나누므로 시작·끝 시점이 다를 수 있습니다.",
    "**규칙 비교의 범위:** 규칙 모델은 8채널로 옮길 수 있는 규칙만 썼으므로 화면 엔진의 규칙 "
    "전체와 같지 않습니다.",
)


def main() -> int:
    return export()


if __name__ == "__main__":
    raise SystemExit(main())
