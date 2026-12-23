"""에피소드를 640×480 MP4로 저장한다.

제어 주기(50 Hz)마다 한 장씩 그리므로 영상 1프레임이 센서 기록 1프레임과 같은 시각이다.

실행:
    python -m sim.render --fault none --seed 0 --out data/preview.mp4
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np

from shared import channels as ch
from shared.classes import FAULT_CLASSES, SEVERITY_RANGES
from sim.faults import FaultSpec
from sim.rollout import EpisodeConfig, EpisodeLog, Go1Sim

WIDTH, HEIGHT = 640, 480
FPS = int(round(1.0 / ch.CTRL_DT))  # 50

#: 영상용 카메라. 옆에서 따라가며 보면 다리 움직임이 가장 잘 보인다.
CAMERA_AZIMUTH = 90.0
CAMERA_DISTANCE = 1.3
CAMERA_ELEVATION = -15.0

#: 미리보기 기본 명령. 직진이어야 보행이 자연스럽게 보인다.
#: 학습 데이터의 명령은 여기와 무관하게 SPEC 6.1 범위에서 무작위로 뽑는다.
PREVIEW_COMMAND = (0.6, 0.0, 0.0)


def render_episode(
    sim: Go1Sim,
    cfg: EpisodeConfig,
    out: Path,
    azimuth: float = CAMERA_AZIMUTH,
    distance: float = CAMERA_DISTANCE,
) -> EpisodeLog:
    """에피소드를 실행하면서 영상으로 저장한다.

    Args:
        sim: 시뮬레이터.
        cfg: 실행 설정.
        out: 저장할 MP4 경로. 상위 폴더가 없으면 만든다.
        azimuth: 카메라 방위각 (도). 90이면 로봇 옆에서 본다.
        distance: 카메라 거리 (m).

    Returns:
        에피소드 기록.

    Raises:
        RuntimeError: OpenGL 렌더러를 만들지 못했을 때.
    """
    out.parent.mkdir(parents=True, exist_ok=True)
    model = sim.model
    model.vis.global_.offwidth = max(model.vis.global_.offwidth, WIDTH)
    model.vis.global_.offheight = max(model.vis.global_.offheight, HEIGHT)
    try:
        renderer = mujoco.Renderer(model, height=HEIGHT, width=WIDTH)
    except Exception as exc:  # noqa: BLE001 - OpenGL 백엔드별 예외가 달라 모두 잡는다
        raise RuntimeError(f"렌더러를 만들지 못했다: {exc}") from exc

    cam = mujoco.MjvCamera()
    cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
    cam.trackbodyid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "trunk")
    cam.distance = distance
    cam.azimuth = azimuth
    cam.elevation = CAMERA_ELEVATION

    writer = imageio.get_writer(
        str(out), fps=FPS, codec="libx264", quality=7, pixelformat="yuv420p", macro_block_size=16
    )

    def on_frame(m: mujoco.MjModel, d: mujoco.MjData, _k: int) -> None:
        renderer.update_scene(d, camera=cam)
        writer.append_data(np.asarray(renderer.render()))

    try:
        log = sim.run(cfg, on_frame=on_frame)
    finally:
        writer.close()
        renderer.close()
    return log


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="에피소드 영상 저장")
    parser.add_argument("--fault", default="none", choices=["none", *FAULT_CLASSES[1:]])
    parser.add_argument("--severity", type=float, default=None, help="기본값: 범위의 최댓값")
    parser.add_argument("--joint", default="FL_calf", choices=ch.SUSPECT_JOINTS)
    parser.add_argument("--onset", type=float, default=3.0)
    parser.add_argument("--angle", type=float, default=math.pi / 2, help="imu_bias, push 방향")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--duration", type=float, default=10.0)
    parser.add_argument(
        "--command",
        type=float,
        nargs=3,
        default=PREVIEW_COMMAND,
        metavar=("VX", "VY", "WZ"),
        help="속도 명령. 기본값은 직진 0.6 m/s",
    )
    parser.add_argument(
        "--random-command", action="store_true", help="SPEC 6.1 범위에서 시드로 명령을 뽑는다"
    )
    parser.add_argument("--noise", type=float, default=1.0, help="센서 노이즈 배율 (SPEC: 1.0)")
    parser.add_argument("--azimuth", type=float, default=CAMERA_AZIMUTH)
    parser.add_argument("--distance", type=float, default=CAMERA_DISTANCE)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)

    if args.fault == "none":
        spec = FaultSpec()
    else:
        sev = args.severity if args.severity is not None else SEVERITY_RANGES[args.fault][1]
        joint = args.joint if args.fault in ("motor_weak", "joint_friction") else None
        spec = FaultSpec(args.fault, sev, args.onset, joint, args.angle)

    cfg = EpisodeConfig(
        seed=args.seed,
        fault=spec,
        command=None if args.random_command else tuple(args.command),
        duration=args.duration,
        noise_level=args.noise,
        post_fall_s=1.0,
    )
    log = render_episode(Go1Sim(), cfg, args.out, args.azimuth, args.distance)
    size_kb = args.out.stat().st_size / 1024
    print(
        f"저장: {args.out} ({log.n_frames}프레임, {log.n_frames / FPS:.1f}초, {size_kb:.0f} KB)\n"
        f"명령 {tuple(round(c, 2) for c in log.command)}, 고장 {spec.kind}, "
        f"넘어짐 {'예' if log.fell else '아니오'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
