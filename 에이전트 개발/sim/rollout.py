"""보행 정책으로 Go1 에피소드를 실행한다 (SPEC 6.1).

관측과 모델 설정은 정책을 학습한 환경(MuJoCo Playground ``Go1JoystickFlatTerrain``)과
그 환경을 옮긴 quant-control-bench의 ``web/src/sim.js``를 그대로 따른다.

* XML을 불러온 뒤 ``scene.json``의 timestep, ccd_iterations, 관절 감쇠, 액추에이터 게인을
  다시 적용한다. XML에는 이 값이 들어 있지 않다.
* 중력 방향은 ``site_xmat[imu].T @ [0, 0, -1]``, 즉 IMU 회전행렬 셋째 행의 부호를 바꾼 값이다.
* 정책 ONNX 안에 정규화가 들어 있으므로 원시 관측 48차원을 그대로 넣는다.

실행:
    python -m sim.rollout --check
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import sys
import time
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field

import mujoco
import numpy as np
import onnxruntime as ort

from shared import channels as ch
from shared import paths
from shared.dataset import LOG_FIELDS, field_shape
from sim.faults import FaultInjector, FaultSpec

#: 제어기 콜백: (시각, (x, y, yaw), 제어 주기) → (vx, vy, wz).
Controller = Callable[[float, tuple[float, float, float], float], tuple[float, float, float]]


@dataclass
class EpisodeConfig:
    """에피소드 실행 설정.

    Attributes:
        seed: 속도 명령과 센서 노이즈의 시드.
        fault: 주입할 고장.
        command: 고정 속도 명령 (vx, vy, wz). None이면 SPEC 6.1 범위에서 뽑는다.
            ``controller``가 있으면 쓰지 않는다.
        controller: 제어 주기마다 ``controller(t, pose, dt) -> (vx, vy, wz)``로 명령을
            정하는 함수 (예: ``sim.navigation.RouteFollower``).
        duration: 최대 길이 (초).
        noise_level: 센서 노이즈 배율. 0이면 노이즈 없음.
        stop_on_fall: 넘어지면 멈출지 여부.
        post_fall_s: 넘어진 뒤 더 진행할 시간 (영상용).
    """

    seed: int = 0
    fault: FaultSpec = field(default_factory=FaultSpec)
    command: tuple[float, float, float] | None = None
    controller: Controller | None = None
    duration: float = 10.0
    noise_level: float = 1.0
    stop_on_fall: bool = True
    post_fall_s: float = 0.0


@dataclass
class EpisodeLog:
    """에피소드 하나의 기록.

    Attributes:
        arrays: ``LOG_FIELDS``의 이름 → (프레임 수, ...) 배열.
        seed: 시드.
        command: 속도 명령.
        fault: 고장 정보 사전.
        fall_t: 처음 넘어진 시각 (초). 넘어지지 않았으면 None.
    """

    arrays: dict[str, np.ndarray]
    seed: int
    command: tuple[float, float, float]
    fault: dict
    fall_t: float | None

    @property
    def n_frames(self) -> int:
        """프레임 수."""
        return int(self.arrays["t"].shape[0])

    @property
    def fell(self) -> bool:
        """넘어졌으면 True."""
        return self.fall_t is not None

    def tracking_error(self, t_from: float = 0.0) -> float:
        """속도 추종 오차의 평균.

        ``|(vx - cx, vy - cy, wz - cz)|``를 ``t_from`` 이후, 넘어지기 전까지 평균한다.
        quant-control-bench의 정의와 같다.

        Args:
            t_from: 평균을 시작할 시각 (초).

        Returns:
            평균 오차. 해당 구간에 프레임이 없으면 NaN.
        """
        a = self.arrays
        mask = a["t"] >= t_from - 1e-9
        if self.fall_t is not None:
            mask &= a["t"] < self.fall_t
        if not mask.any():
            return math.nan
        cmd = a["command"][mask]
        err = np.stack(
            [
                a["linvel_true"][mask, 0] - cmd[:, 0],
                a["linvel_true"][mask, 1] - cmd[:, 1],
                a["gyro_true"][mask, 2] - cmd[:, 2],
            ],
            axis=1,
        )
        return float(np.linalg.norm(err, axis=1).mean())


FrameCallback = Callable[[mujoco.MjModel, mujoco.MjData, int], None]


def sample_command(rng: np.random.Generator) -> tuple[float, float, float]:
    """SPEC 6.1 범위에서 속도 명령을 뽑는다.

    Args:
        rng: 난수 생성기.

    Returns:
        (vx, vy, wz).
    """
    r = ch.COMMAND_RANGES
    return (
        float(rng.uniform(*r["vx"])),
        float(rng.uniform(*r["vy"])),
        float(rng.uniform(*r["wz"])),
    )


def build_obs(
    linvel: np.ndarray,
    gyro: np.ndarray,
    gravity: np.ndarray,
    q: np.ndarray,
    dq: np.ndarray,
    last_action: np.ndarray,
    command: np.ndarray,
) -> np.ndarray:
    """정책 입력 48차원을 SPEC 6.1 순서로 만든다.

    Args:
        linvel: 몸통 선속도 측정값 (3,).
        gyro: 자이로 측정값 (3,).
        gravity: 중력 방향 측정값 (3,).
        q: 관절각 측정값 (12,), 시뮬레이터 순서.
        dq: 관절속도 측정값 (12,).
        last_action: 직전 액션 (12,).
        command: 속도 명령 (3,).

    Returns:
        float32 (48,) 배열.
    """
    obs = np.concatenate(
        [linvel, gyro, gravity, q - np.asarray(ch.DEFAULT_POSE), dq, last_action, command]
    ).astype(np.float32)
    if obs.shape != (ch.POLICY_OBS_DIM,):
        raise ValueError(f"관측 차원이 {ch.POLICY_OBS_DIM}이 아니다: {obs.shape}")
    return obs


class Go1Sim:
    """Go1 모델과 보행 정책을 묶은 시뮬레이터."""

    def __init__(self, threads: int = 1) -> None:
        """모델과 정책을 불러온다.

        Args:
            threads: ONNX Runtime 스레드 수. 결과 재현을 위해 기본 1.

        Raises:
            FileNotFoundError: 에셋 파일이 없을 때.
            RuntimeError: 모델 모양이 ``scene.json``과 다를 때.
        """
        for p in (paths.SCENE_XML, paths.SCENE_JSON, paths.POLICY_ONNX):
            if not p.exists():
                raise FileNotFoundError(f"에셋이 없다: {p}")
        self.scene = json.loads(paths.SCENE_JSON.read_text(encoding="utf-8"))
        self.model = mujoco.MjModel.from_xml_path(str(paths.SCENE_XML))
        self._check_shape()
        self._apply_overrides()
        self.data = mujoco.MjData(self.model)

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.policy = ort.InferenceSession(
            str(paths.POLICY_ONNX), sess_options=opts, providers=["CPUExecutionProvider"]
        )
        self._in_name = self.policy.get_inputs()[0].name

        m = self.model
        self._gyro_adr = self._sensor_adr("gyro", 3)
        self._linvel_adr = self._sensor_adr("local_linvel", 3)
        # 접촉 센서는 XML에서 FR, FL, RL, RR 순서이므로 이름으로 찾는다.
        self._contact_adr = [self._sensor_adr(f"{leg}_floor_found", 1) for leg in ch.SIM_LEGS]
        self._imu_site = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_SITE, "imu")
        self._trunk = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_BODY, "trunk")
        self._home = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, "home")
        self._q0 = np.asarray(ch.DEFAULT_POSE)

    # ------------------------------------------------------------------ setup

    def _check_shape(self) -> None:
        m, s = self.model, self.scene
        if (m.nq, m.nv, m.nu) != (s["nq"], s["nv"], s["nu"]):
            raise RuntimeError(
                f"모델 nq/nv/nu {(m.nq, m.nv, m.nu)}가 scene.json "
                f"{(s['nq'], s['nv'], s['nu'])}과 다르다"
            )
        for i, name in enumerate(ch.JOINT_NAMES):
            if m.actuator(i).name != name:
                raise RuntimeError(f"액추에이터 {i}가 {name}이 아니다: {m.actuator(i).name}")

    def _apply_overrides(self) -> None:
        """학습 환경이 XML을 불러온 뒤 바꾸는 값을 다시 적용한다."""
        m, s = self.model, self.scene
        m.opt.timestep = s["timestep"]
        m.opt.ccd_iterations = s["ccd_iterations"]
        m.dof_damping[:] = s["dof_damping"]
        m.actuator_gainprm[:, 0] = s["actuator_gainprm_col0"]
        m.actuator_biasprm[:, 1] = s["actuator_biasprm_col1"]

    def _sensor_adr(self, name: str, dim: int) -> int:
        sid = mujoco.mj_name2id(self.model, mujoco.mjtObj.mjOBJ_SENSOR, name)
        if sid < 0 or self.model.sensor_dim[sid] != dim:
            raise RuntimeError(f"센서 {name}(dim {dim})를 찾지 못했다")
        return int(self.model.sensor_adr[sid])

    # ------------------------------------------------------------------ state

    def reset(self) -> None:
        """``home`` keyframe으로 초기화한다."""
        mujoco.mj_resetDataKeyframe(self.model, self.data, self._home)
        mujoco.mj_forward(self.model, self.data)

    def gravity(self) -> np.ndarray:
        """IMU 좌표계의 중력 방향 (참값)."""
        return -self.data.site_xmat[self._imu_site].reshape(3, 3)[2].copy()

    def up_z(self) -> float:
        """몸통 up 벡터의 z 성분."""
        return float(self.data.xmat[self._trunk].reshape(3, 3)[2, 2])

    def height(self) -> float:
        """몸통 높이 (m)."""
        return float(self.data.xpos[self._trunk][2])

    def contacts(self) -> np.ndarray:
        """발 접촉 여부 (시뮬레이터 다리 순서)."""
        sd = self.data.sensordata
        return np.array([1.0 if sd[a] > 0 else 0.0 for a in self._contact_adr])

    def pose(self) -> tuple[float, float, float]:
        """월드 좌표의 몸통 위치와 방향 (x, y, yaw)."""
        w, x, y, z = self.data.qpos[3:7]
        yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
        return (float(self.data.qpos[0]), float(self.data.qpos[1]), yaw)

    def mech_power(self) -> float:
        """관절 기계 출력 Σ|τ·q̇| (W). 참값으로 계산한다."""
        return float(np.abs(self.data.actuator_force * self.data.qvel[6:18]).sum())

    def is_fallen(self) -> bool:
        """SPEC 6.1의 낙상 정의를 충족하면 True."""
        return self.up_z() < ch.FALL_UP_Z_MIN or self.height() < ch.FALL_HEIGHT_MIN

    def act(self, obs: np.ndarray) -> np.ndarray:
        """정책 추론 1회.

        Args:
            obs: (48,) 관측.

        Returns:
            (12,) 액션.
        """
        out = self.policy.run(None, {self._in_name: obs[None, :]})[0]
        return np.asarray(out[0], dtype=np.float64)

    # ---------------------------------------------------------------- episode

    def place(self, x: float, y: float, yaw: float) -> None:
        """``home`` 자세로 초기화한 뒤 몸통을 (x, y)에 ``yaw`` 방향으로 놓는다."""
        self.reset()
        self.data.qpos[0] = x
        self.data.qpos[1] = y
        self.data.qpos[3:7] = (math.cos(yaw / 2), 0.0, 0.0, math.sin(yaw / 2))
        mujoco.mj_forward(self.model, self.data)

    def run(self, cfg: EpisodeConfig, on_frame: FrameCallback | None = None) -> EpisodeLog:
        """에피소드 하나를 실행한다.

        Args:
            cfg: 실행 설정.
            on_frame: 제어 스텝마다 물리 스텝 전에 부르는 함수 (영상 저장용).

        Returns:
            에피소드 기록.
        """
        rng = np.random.default_rng(cfg.seed)
        if cfg.controller is not None:
            command: tuple[float, float, float] = (0.0, 0.0, 0.0)
        elif cfg.command is not None:
            command = cfg.command
        else:
            command = sample_command(rng)
        cmd = np.asarray(command, dtype=np.float64)

        self.reset()
        walker = Walker(self, cfg.fault, rng, cfg.noise_level)
        n_max = int(round(cfg.duration / ch.CTRL_DT))
        buf = {k: np.zeros((n_max, *field_shape(k))) for k in LOG_FIELDS}
        fall_t: float | None = None
        n = 0
        try:
            for k in range(n_max):
                t = k * ch.CTRL_DT
                walker.inject(t)
                if fall_t is None and self.is_fallen():
                    fall_t = t
                if fall_t is not None and cfg.stop_on_fall and t >= fall_t + cfg.post_fall_s:
                    break

                if cfg.controller is not None:
                    cmd = np.asarray(cfg.controller(t, self.pose(), ch.CTRL_DT), dtype=np.float64)
                row = walker.observe(t, cmd)
                for key, val in row.items():
                    buf[key][k] = val
                n = k + 1

                if on_frame is not None:
                    on_frame(self.model, self.data, k)
                walker.advance()
        finally:
            walker.injector.restore()

        arrays = {k: v[:n] for k, v in buf.items()}
        return EpisodeLog(
            arrays=arrays,
            seed=cfg.seed,
            command=(float(cmd[0]), float(cmd[1]), float(cmd[2])),
            fault=cfg.fault.to_dict(),
            fall_t=fall_t,
        )


class Walker:
    """제어 주기 한 번씩 보행을 진행한다.

    ``Go1Sim.run``(학습 데이터)과 ``fleet``(실시간 관제)이 같은 코드로 관측, 노이즈,
    고장, 정책 추론을 처리하도록 한 곳에 모았다. 한 주기는 ``inject`` → ``observe`` →
    ``advance`` 순서로 부른다.
    """

    def __init__(
        self,
        sim: Go1Sim,
        fault: FaultSpec,
        rng: np.random.Generator,
        noise_level: float = 1.0,
    ) -> None:
        """보행기를 만든다. ``sim``은 이미 초기 자세여야 한다.

        Args:
            sim: 시뮬레이터.
            fault: 주입할 고장.
            rng: 센서 노이즈 난수 생성기.
            noise_level: 센서 노이즈 배율.
        """
        self.sim = sim
        self.injector = FaultInjector(sim.model, fault)
        self.rng = rng
        self.noise_level = noise_level
        self.last_action = np.zeros(12)
        self._q_target: np.ndarray | None = None
        self._action: np.ndarray | None = None

    def _noisy(self, x: np.ndarray, key: str) -> np.ndarray:
        scale = self.noise_level * ch.NOISE_SCALES[key]
        return x + self.rng.uniform(-1.0, 1.0, size=x.shape) * scale

    def inject(self, t: float) -> bool:
        """시각 ``t``에 고장 주입 조건을 확인한다. 주입했으면 True."""
        injected = self.injector.update(self.sim.data, t)
        if injected and self.injector.spec.kind == "push":
            mujoco.mj_forward(self.sim.model, self.sim.data)  # 바뀐 속도를 센서 값에 반영
        return injected

    def observe(self, t: float, cmd: np.ndarray) -> dict[str, np.ndarray | float]:
        """센서를 읽고 정책을 돌려 이번 주기의 기록 한 줄을 만든다.

        Args:
            t: 시각 (초).
            cmd: 속도 명령 (3,).

        Returns:
            ``LOG_FIELDS`` 이름 → 값.
        """
        sim, d = self.sim, self.sim.data
        linvel = d.sensordata[sim._linvel_adr : sim._linvel_adr + 3].copy()
        gyro = d.sensordata[sim._gyro_adr : sim._gyro_adr + 3].copy()
        q = d.qpos[7:19].copy()
        dq = d.qvel[6:18].copy()
        linvel_m = self._noisy(linvel, "linvel")
        gyro_m = self._noisy(gyro, "gyro")
        grav_m = self.injector.bias_gravity(self._noisy(sim.gravity(), "gravity"))
        q_m = self._noisy(q, "joint_pos")
        dq_m = self._noisy(dq, "joint_vel")

        obs = build_obs(linvel_m, gyro_m, grav_m, q_m, dq_m, self.last_action, cmd)
        action = sim.act(obs)
        q_target = sim._q0 + ch.ACTION_SCALE * action
        self._action, self._q_target = action, q_target
        return {
            "t": t,
            "q": q_m,
            "dq": dq_m,
            "tau": d.actuator_force.copy(),
            "q_target": q_target,
            "action": action,
            "gyro": gyro_m,
            "gravity": grav_m,
            "command": cmd,
            "linvel_true": linvel,
            "gyro_true": gyro,
            "pose": sim.pose(),
            "mech_power": sim.mech_power(),
            "height": sim.height(),
            "up_z": sim.up_z(),
            "contact": sim.contacts(),
            "fault_active": 1.0 if self.injector.active else 0.0,
        }

    def advance(self) -> None:
        """``observe``에서 정한 목표 관절각으로 물리를 한 제어 주기만큼 진행한다."""
        if self._q_target is None:
            raise RuntimeError("observe를 먼저 불러야 한다")
        d = self.sim.data
        d.ctrl[:] = self._q_target
        self.last_action = self._action
        for _ in range(ch.N_SUBSTEPS):
            mujoco.mj_step(self.sim.model, d)


# ---------------------------------------------------------------------------
# --check: SPEC 3장과 같은 조건으로 실행해 표로 출력
# ---------------------------------------------------------------------------

#: (표시 이름, 고장 종류, 강도). SPEC 3장의 고장 주입 결과 표와 같은 조건.
CHECK_CONDITIONS: list[tuple[str, str, float]] = [
    ("정상", "normal", 0.0),
    ("모터 약화 50%", "motor_weak", 0.5),
    ("모터 약화 70%", "motor_weak", 0.7),
    ("모터 약화 90%", "motor_weak", 0.9),
    ("관절 마찰 +5", "joint_friction", 5.0),
    ("관절 마찰 +15", "joint_friction", 15.0),
    ("IMU 편향 0.4", "imu_bias", 0.4),
    ("IMU 편향 0.6", "imu_bias", 0.6),
    ("외란 2 m/s", "push", 2.0),
    ("외란 3 m/s", "push", 3.0),
]
CHECK_ONSET = 3.0

_WORKER_SIM: Go1Sim | None = None


def _check_spec(kind: str, severity: float, seed: int) -> FaultSpec:
    """--check용 고장. 관절과 방향은 시드로 정하고 주입 시점은 3초로 고정한다."""
    if kind == "normal":
        return FaultSpec()
    rng = np.random.default_rng(10_000 + seed)
    joint = str(rng.choice(ch.SUSPECT_JOINTS)) if kind in ("motor_weak", "joint_friction") else None
    angle = float(rng.uniform(-math.pi, math.pi))
    return FaultSpec(kind=kind, severity=severity, onset_t=CHECK_ONSET, joint=joint, angle=angle)


def _check_job(job: tuple[str, float, int]) -> tuple[str, float, int, float | None, float]:
    global _WORKER_SIM
    if _WORKER_SIM is None:
        _WORKER_SIM = Go1Sim()
    kind, severity, seed = job
    log = _WORKER_SIM.run(EpisodeConfig(seed=seed, fault=_check_spec(kind, severity, seed)))
    return kind, severity, seed, log.fall_t, log.tracking_error(CHECK_ONSET)


def gait_stats(log: EpisodeLog, t_from: float = 2.0) -> dict[str, float]:
    """발 접촉 기록으로 보행 주파수와 대각선 다리 동기화를 계산한다.

    Args:
        log: 넘어지지 않은 에피소드.
        t_from: 계산을 시작할 시각 (초). 출발 직후는 뺀다.

    Returns:
        ``freq_hz``(앞왼쪽 발 착지 빈도), ``diag_sync``(대각선 쌍 접촉 일치율),
        ``lateral_sync``(좌우 쌍 접촉 일치율). trot이면 대각선이 높고 좌우가 낮다.
    """
    a = log.arrays
    mask = a["t"] >= t_from
    c = a["contact"][mask]  # FR, FL, RR, RL
    fr, fl, rr, rl = c[:, 0], c[:, 1], c[:, 2], c[:, 3]
    touchdowns = int(np.sum((fl[1:] > 0) & (fl[:-1] == 0)))
    span = float(a["t"][mask][-1] - a["t"][mask][0]) if mask.sum() > 1 else math.nan
    diag = float(np.mean(np.concatenate([fl == rr, fr == rl])))
    lateral = float(np.mean(np.concatenate([fl == fr, rl == rr])))
    return {"freq_hz": touchdowns / span, "diag_sync": diag, "lateral_sync": lateral}


def run_check(runs: int, workers: int) -> int:
    """SPEC 3장 조건을 재현해 표로 출력한다.

    Args:
        runs: 조건당 실행 횟수.
        workers: 프로세스 수.

    Returns:
        완료 조건을 모두 만족하면 0, 아니면 1.
    """
    jobs = [(kind, sev, seed) for _, kind, sev in CHECK_CONDITIONS for seed in range(runs)]
    t0 = time.perf_counter()
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(_check_job, jobs, chunksize=4))
    else:
        results = [_check_job(j) for j in jobs]
    elapsed = time.perf_counter() - t0

    print(
        f"\n조건당 {runs}회, {CHECK_ONSET:.0f}초에 주입, 10초 실행 "
        f"(총 {len(jobs)}회, {elapsed:.1f}초)\n"
    )
    print("| 조건 | 낙상 | 주입 후 낙상까지 중앙값 | 속도 추종 오차 |")
    print("|---|---|---|---|")
    summary: dict[tuple[str, float], tuple[int, int]] = {}
    for name, kind, sev in CHECK_CONDITIONS:
        rows = [r for r in results if r[0] == kind and r[1] == sev]
        falls = [r[3] - CHECK_ONSET for r in rows if r[3] is not None]
        errs = [r[4] for r in rows if not math.isnan(r[4])]
        med = f"{statistics.median(falls):.2f}초" if falls else "해당 없음"
        err = f"{statistics.mean(errs):.3f}" if errs else "-"
        print(f"| {name} | {len(falls)}/{len(rows)} | {med} | {err} |")
        summary[(kind, sev)] = (len(falls), len(rows))

    sim = Go1Sim()
    print("\n보행 패턴 (정상, 노이즈 포함, 직진 명령, 2~10초)\n")
    print("| 명령 vx | 넘어짐 | 보행 주파수 | 대각선 일치율 | 좌우 일치율 |")
    print("|---|---|---|---|---|")
    for vx in (0.5, 1.0):
        log = sim.run(EpisodeConfig(seed=0, command=(vx, 0.0, 0.0)))
        g = gait_stats(log)
        print(
            f"| {vx:.1f} m/s | {'예' if log.fell else '아니오'} | {g['freq_hz']:.2f} Hz "
            f"| {g['diag_sync']:.2f} | {g['lateral_sync']:.2f} |"
        )

    normal_falls, normal_n = summary[("normal", 0.0)]
    checks = [
        (f"정상 {normal_n}회 중 {normal_n - 1}회 이상 넘어지지 않음", normal_falls <= 1),
        ("모터 약화 90%에서 낙상 발생", summary[("motor_weak", 0.9)][0] > 0),
        ("IMU 편향 0.6에서 낙상 발생", summary[("imu_bias", 0.6)][0] > 0),
    ]
    print("\n완료 조건")
    for text, ok in checks:
        print(f"- [{'통과' if ok else '실패'}] {text}")
    return 0 if all(ok for _, ok in checks) else 1


def main(argv: list[str] | None = None) -> int:
    """명령행 진입점."""
    parser = argparse.ArgumentParser(description="Go1 보행 에피소드 실행")
    parser.add_argument("--check", action="store_true", help="SPEC 3장 조건 재현")
    parser.add_argument("--runs", type=int, default=20, help="조건당 실행 횟수")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)

    if args.check:
        return run_check(args.runs, args.workers)
    log = Go1Sim().run(EpisodeConfig(seed=args.seed))
    print(
        f"seed={log.seed} command={tuple(round(c, 3) for c in log.command)} "
        f"frames={log.n_frames} fell={log.fell} tracking={log.tracking_error():.3f}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
