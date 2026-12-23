"""에피소드를 640×480 MP4로 저장한다.

제어 주기(50 Hz)마다 한 장씩 그리므로 영상 1프레임이 센서 기록 1프레임과 같은 시각이다.

실행:
    python -m sim.render --fault none --seed 0 --out data/preview.mp4
    python -m sim.render --route square --seed 0 --out data/preview_route.mp4
"""

from __future__ import annotations

import argparse
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import imageio.v2 as imageio
import mujoco
import numpy as np

from shared import channels as ch
from shared.classes import FAULT_CLASSES, SEVERITY_RANGES
from sim.faults import FaultSpec
from sim.navigation import RouteFollower, square_route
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


@dataclass(frozen=True)
class CameraSpec:
    """영상 카메라 설정.

    Attributes:
        azimuth: 방위각 (도). 90이면 로봇 옆에서 본다.
        distance: 거리 (m).
        elevation: 내려다보는 각도 (도, 음수).
        lookat: 고정 카메라가 바라보는 점. None이면 몸통을 따라간다.
    """

    azimuth: float = CAMERA_AZIMUTH
    distance: float = CAMERA_DISTANCE
    elevation: float = CAMERA_ELEVATION
    lookat: tuple[float, float, float] | None = None


def _add_marker(scene: mujoco.MjvScene, x: float, y: float) -> None:
    """바닥에 경유지 표시(납작한 원판)를 그린다."""
    if scene.ngeom >= scene.maxgeom:
        return
    mujoco.mjv_initGeom(
        scene.geoms[scene.ngeom],
        type=mujoco.mjtGeom.mjGEOM_CYLINDER,
        size=np.array([0.12, 0.004, 0.0]),
        pos=np.array([x, y, 0.004]),
        mat=np.eye(3).flatten(),
        rgba=np.array([0.11, 0.36, 0.53, 0.9], dtype=np.float32),  # --signal
    )
    scene.ngeom += 1


def render_episode(
    sim: Go1Sim,
    cfg: EpisodeConfig,
    out: Path,
    camera: CameraSpec | None = None,
    markers: list[tuple[float, float]] | None = None,
) -> EpisodeLog:
    """에피소드를 실행하면서 영상으로 저장한다.

    Args:
        sim: 시뮬레이터.
        cfg: 실행 설정.
        out: 저장할 MP4 경로. 상위 폴더가 없으면 만든다.
        camera: 카메라 설정. None이면 옆에서 따라가는 기본 카메라.
        markers: 바닥에 표시할 경유지 좌표.

    Returns:
        에피소드 기록.

    Raises:
        RuntimeError: OpenGL 렌더러를 만들지 못했을 때.
    """
    camera = camera or CameraSpec()
    out.parent.mkdir(parents=True, exist_ok=True)
    model = sim.model
    model.vis.global_.offwidth = max(model.vis.global_.offwidth, WIDTH)
    model.vis.global_.offheight = max(model.vis.global_.offheight, HEIGHT)
    try:
        renderer = mujoco.Renderer(model, height=HEIGHT, width=WIDTH)
    except Exception as exc:  # noqa: BLE001 - OpenGL 백엔드별 예외가 달라 모두 잡는다
        raise RuntimeError(f"렌더러를 만들지 못했다: {exc}") from exc

    cam = mujoco.MjvCamera()
    if camera.lookat is None:
        cam.type = mujoco.mjtCamera.mjCAMERA_TRACKING
        cam.trackbodyid = mujoco.mj_name2id(model, mujoco.mjtObj.mjOBJ_BODY, "trunk")
    else:
        cam.type = mujoco.mjtCamera.mjCAMERA_FREE
        cam.lookat[:] = camera.lookat
    cam.distance = camera.distance
    cam.azimuth = camera.azimuth
    cam.elevation = camera.elevation

    writer = imageio.get_writer(
        str(out), fps=FPS, codec="libx264", quality=7, pixelformat="yuv420p", macro_block_size=16
    )

    def on_frame(m: mujoco.MjModel, d: mujoco.MjData, _k: int) -> None:
        renderer.update_scene(d, camera=cam)
        for x, y in markers or []:
            _add_marker(renderer.scene, x, y)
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
    parser.add_argument("--duration", type=float, default=None, help="기본: 10초, 경로는 40초")
    parser.add_argument(
        "--route", choices=["square"], default=None, help="속도 명령 대신 경로를 따라간다"
    )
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

    follower = None
    markers: list[tuple[float, float]] = []
    camera = CameraSpec(azimuth=args.azimuth, distance=args.distance)
    if args.route == "square":
        markers = square_route(3.0)
        follower = RouteFollower(markers)
        # 사각형 전체가 보이도록 위쪽에서 고정해서 본다
        camera = CameraSpec(azimuth=120.0, distance=6.5, elevation=-45.0, lookat=(1.5, 1.5, 0.0))
    duration = args.duration or (40.0 if follower else 10.0)
    cfg = EpisodeConfig(
        seed=args.seed,
        fault=spec,
        command=None if args.random_command else tuple(args.command),
        controller=follower,
        duration=duration,
        noise_level=args.noise,
        post_fall_s=1.0,
    )
    log = render_episode(Go1Sim(), cfg, args.out, camera, markers)
    size_kb = args.out.stat().st_size / 1024
    print(
        f"저장: {args.out} ({log.n_frames}프레임, {log.n_frames / FPS:.1f}초, {size_kb:.0f} KB)\n"
        f"명령 {'경로 ' + args.route if follower else tuple(round(c, 2) for c in log.command)}, "
        f"고장 {spec.kind}, 넘어짐 {'예' if log.fell else '아니오'}"
    )
    if follower:
        print("도착: " + ", ".join(f"{i + 1}번 {t:.1f}초" for i, t in follower.reached))
    return 0


if __name__ == "__main__":
    sys.exit(main())
