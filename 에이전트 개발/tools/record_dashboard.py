"""대시보드 메시지 녹화 (P6 저장용, P9 시연 모드용).

로봇마다 대시보드 연결을 하나씩 열어 모든 로봇의 ``detail``을 받는다. ``fleet``, ``log``,
``command_update``는 첫 연결 것만 저장한다. ``--script``를 주면 정해진 시각에 명령을
보낸다 (명령 왕복 확인).

실행 (api와 fleet이 떠 있어야 한다):
    python -m tools.record_dashboard --seconds 600 --out data/record.jsonl --script
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx
import websockets

#: (시각 초, 로봇, 명령, 목적지)
DEMO_SCRIPT: list[tuple[float, str, str, list[float] | None]] = [
    (60.0, "go1-b", "goto", [10.0, 12.0]),
    (75.0, "go1-a", "stop", None),
    (85.0, "go1-a", "resume", None),
    (95.0, "go1-d", "resume", None),  # 충전 중이라 거절된다
    (110.0, "go1-b", "resume", None),
]


async def login(base: str, user: str, pw: str) -> str:
    """토큰을 받는다."""
    async with httpx.AsyncClient(base_url=base) as c:
        r = await c.post("/api/auth/login", json={"username": user, "password": pw})
        r.raise_for_status()
        return r.json()["access_token"]


async def main_async(args: argparse.Namespace) -> int:
    """녹화한다."""
    base = args.base.rstrip("/")
    ws_base = base.replace("http", "ws", 1)
    token = await login(base, args.user, os.environ[args.password_env])
    async with httpx.AsyncClient(base_url=base) as c:
        robots = [
            r["id"]
            for r in (
                await c.get("/api/robots", headers={"Authorization": f"Bearer {token}"})
            ).json()["robots"]
        ]
    out = args.out.open("w", encoding="utf-8")
    t0 = time.time()
    counts: dict[str, int] = {}
    stop = asyncio.Event()

    async def listen(rid: str, primary: bool) -> None:
        async with websockets.connect(f"{ws_base}/ws/dashboard", max_size=2**22) as ws:
            await ws.send(json.dumps({"type": "auth", "token": token}))
            await ws.send(json.dumps({"type": "subscribe", "robot_id": rid}))
            while not stop.is_set():
                try:
                    raw = await asyncio.wait_for(ws.recv(), timeout=1.0)
                except TimeoutError:
                    continue
                m = json.loads(raw)
                kind = m.get("type")
                if kind == "detail" or primary:
                    m["_rx_ms"] = time.time() * 1000
                    m["_t"] = round(time.time() - t0, 3)
                    out.write(json.dumps(m, ensure_ascii=False) + "\n")
                    counts[kind] = counts.get(kind, 0) + 1

    async def run_script() -> None:
        hdr = {"Authorization": f"Bearer {token}"}
        async with httpx.AsyncClient(base_url=base) as c:
            for at, rid, action, target in DEMO_SCRIPT:
                await asyncio.sleep(max(0.0, at - (time.time() - t0)))
                body = {"action": action, "target": target}
                r = await c.post(f"/api/robots/{rid}/commands", json=body, headers=hdr)
                print(f"t={time.time() - t0:6.1f} {rid} {action} → HTTP {r.status_code}")

    tasks = [asyncio.create_task(listen(rid, i == 0)) for i, rid in enumerate(robots)]
    if args.script:
        tasks.append(asyncio.create_task(run_script()))
    await asyncio.sleep(args.seconds)
    stop.set()
    await asyncio.gather(*tasks, return_exceptions=True)
    out.close()
    print("녹화:", counts, "→", args.out)
    return 0


def main(argv: list[str] | None = None) -> int:
    """명령줄 진입점."""
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="http://localhost:8000")
    ap.add_argument("--user", default=os.environ.get("ADMIN_USERNAME", "admin"))
    ap.add_argument("--password-env", default="ADMIN_PASSWORD")
    ap.add_argument("--seconds", type=float, default=600)
    ap.add_argument("--out", type=Path, default=Path("data/record.jsonl"))
    ap.add_argument("--script", action="store_true", help="정해진 시각에 명령을 보낸다")
    args = ap.parse_args(argv)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    return asyncio.run(main_async(args))


if __name__ == "__main__":
    sys.exit(main())
