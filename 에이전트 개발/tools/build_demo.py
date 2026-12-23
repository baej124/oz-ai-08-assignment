"""시연 모드 묶음 만들기 (P9, SPEC F13).

녹화(``tools.record_dashboard``)를 줄여 ``web/public/demo/record.jsonl``로 저장하고, 같은
실행의 지도·모델 성능·이상 이벤트를 ``rest.json``으로 저장한다. 토큰이나 비밀 값은 넣지 않는다.

실행 (api가 떠 있어야 한다):
    python -m tools.build_demo --raw data/record_demo_raw.jsonl --base http://localhost:8080
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

import httpx

MAX_BYTES = 10 * 1024 * 1024  # SPEC 12: 압축 전 10 MB 이하
DROP = {"_rx_ms", "received_ms", "server_ms"}
#: 엉덩이 토크는 화면에서 기본으로 숨긴다 (DESIGN 6 차트). 시뮬레이터 관절 순서의 엉덩이 위치.
HIP_INDEX = (0, 3, 6, 9)
#: fleet 메시지는 2개에 1개만 남긴다 (0.4초 간격). 화면이 위치를 보간한다.
FLEET_EVERY = 2


def _r(v: float, nd: int) -> float:
    x = round(v, nd)
    return 0.0 if x == 0 else x


def trim(m: dict) -> dict:
    """필요 없는 키를 빼고 숫자 자릿수를 줄인다."""
    out = {k: v for k, v in m.items() if k not in DROP}
    if out["type"] == "detail":
        s = out["samples"]
        s["tau"] = [
            [0 if i in HIP_INDEX else _r(v, 1) for i, v in enumerate(row)] for row in s["tau"]
        ]
        ai = out.get("ai")
        if ai:
            ai.pop("latency_ms", None)
            for k in ("anomaly_score", "fall_prob", "anomaly_threshold", "fall_threshold"):
                ai[k] = _r(ai[k], 3)
            ai["fault_probs"] = {k: _r(v, 3) for k, v in ai["fault_probs"].items()}
            ai["joint_probs"] = {k: _r(v, 3) for k, v in ai["joint_probs"].items()}
        ev = out.get("event")
        if ev:
            ev["fault_probs"] = {k: _r(v, 3) for k, v in ev["fault_probs"].items()}
    if out["type"] == "fleet":
        for r in out["robots"]:
            r.pop("received_ms", None)
            r.pop("last_seen_s", None)
    return out


def main(argv: list[str] | None = None) -> int:
    """명령줄 진입점."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--raw", type=Path, default=Path("data/record_demo_raw.jsonl"))
    ap.add_argument("--base", default="http://localhost:8080")
    ap.add_argument("--out", type=Path, default=Path("web/public/demo"))
    args = ap.parse_args(argv)
    args.out.mkdir(parents=True, exist_ok=True)

    lines = []
    n_fleet = 0
    for raw in args.raw.read_text(encoding="utf-8").splitlines():
        m = json.loads(raw)
        if m["type"] in ("hello", "error"):
            continue
        if m["type"] == "fleet":
            n_fleet += 1
            if n_fleet % FLEET_EVERY:
                continue
        lines.append(json.dumps(trim(m), ensure_ascii=False, separators=(",", ":")))
    body = "\n".join(lines) + "\n"
    size = len(body.encode("utf-8"))
    if size > MAX_BYTES:
        print(f"녹화가 {size / 1e6:.1f} MB로 10 MB를 넘는다", file=sys.stderr)
        return 1
    (args.out / "record.jsonl").write_text(body, encoding="utf-8")

    c = httpx.Client(base_url=args.base)
    tok = c.post(
        "/api/auth/login",
        json={"username": os.environ["ADMIN_USERNAME"], "password": os.environ["ADMIN_PASSWORD"]},
    ).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    rest = {
        "map": c.get("/api/map", headers=h).json(),
        "metrics": c.get("/api/metrics", headers=h).json(),
        "anomalies": c.get("/api/anomalies?limit=200", headers=h).json(),
    }
    (args.out / "rest.json").write_text(
        json.dumps(rest, ensure_ascii=False, separators=(",", ":")), encoding="utf-8"
    )
    print(f"record.jsonl {size / 1e6:.2f} MB, 메시지 {len(lines)}개 → {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
