// 8채널 반복 특징 feat-v1(SPEC 8.2). 학습 쪽 ml/features.py와 같은 계산이다.
// 두 구현이 같은 결과를 내는지 공용 예제(tests/fixtures/features/feat-v1.json)로 양쪽에서 시험한다.
// 정의와 이유는 ml/features.py의 설명을 본다. 규칙을 바꾸면 FEATURE_SCHEMA를 올리고 함께 바꾼다.
//
// 입력: 관절 8개(JOINTS8 순서)의 [x, y, z], +Y가 위인 오른손 좌표계. 계산할 수 없으면 NaN.
// MediaPipe 월드 좌표는 toCanonical로 (x, -y, -z)로 바꿔 넣는다.

export const FEATURE_SCHEMA = "feat-v1";
export const STEPS = 64;
export const CHANNELS = 8;
export const MIN_FRAMES = 8;

export const JOINTS8 = ["left_shoulder", "right_shoulder", "left_hip", "right_hip", "left_knee", "right_knee", "left_ankle", "right_ankle"] as const;
export const CHANNEL_NAMES = ["knee_a", "knee_b", "hip_a", "hip_b", "trunk_forward", "trunk_lateral", "pelvis_tilt", "shank"] as const;
/** 한쪽 다리로 하는 운동. 나머지는 양쪽 운동 */
export const UNILATERAL: ReadonlySet<string> = new Set(["knee_raise", "split_lunge", "side_lunge", "leg_raise"]);

export type Vec3 = readonly [number, number, number];
/** 한 프레임의 관절 8개 */
export type Joints8 = readonly Vec3[];

const LS = 0,
  RS = 1,
  LH = 2,
  RH = 3,
  LK = 4,
  RK = 5,
  LA = 6,
  RA = 7;
const DEG = 180 / Math.PI;
const NAN3: Vec3 = [NaN, NaN, NaN];

/** 배열의 i번째 값. 없으면 NaN(그 프레임은 계산에서 빠진다) */
function num(a: readonly number[] | undefined, i: number): number {
  return a?.[i] ?? NaN;
}

function sub(a: Vec3, b: Vec3): Vec3 {
  return [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
}
function dot(a: Vec3, b: Vec3): number {
  return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
function norm(a: Vec3): number {
  return Math.sqrt(dot(a, a));
}
function mid(a: Vec3, b: Vec3): Vec3 {
  return [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, (a[2] + b[2]) / 2];
}

function flexion(a: Vec3, b: Vec3, c: Vec3): number {
  const u = sub(a, b);
  const v = sub(c, b);
  const cos = dot(u, v) / (norm(u) * norm(v));
  return 180 - Math.acos(Math.min(1, Math.max(-1, cos))) * DEG;
}

/** 벡터 v의 (axis, 위) 평면 안 각도. axis 쪽으로 기울면 + */
function planeAngle(v: Vec3, axis: Vec3): number {
  return Math.atan2(dot(v, axis), v[1]) * DEG;
}

/** 벡터 v가 (위, 좌우) 평면에서 앞으로 기운 각도(−90°~90°) */
function lean(v: Vec3, fwd: Vec3, left: Vec3): number {
  return Math.atan2(dot(v, fwd), Math.hypot(v[1], dot(v, left))) * DEG;
}

export interface FrameSignals {
  kneeL: number;
  kneeR: number;
  hipL: number;
  hipR: number;
  trunkForward: number;
  trunkLateral: number;
  pelvisTilt: number;
  shankL: number;
  shankR: number;
  /** 왼발목이 오른발목보다 몸 앞쪽에 있는 거리 */
  ankleLeadL: number;
}

/** 한 프레임의 신호(도). 몸의 좌우 축을 정할 수 없으면 축에 기대는 값은 NaN */
export function frameSignals(p: Joints8): FrameSignals {
  const [ls, rs, lh, rh, lk, rk, la, ra] = [LS, RS, LH, RH, LK, RK, LA, RA].map((i) => p[i] ?? NAN3) as [Vec3, Vec3, Vec3, Vec3, Vec3, Vec3, Vec3, Vec3];
  const lat = sub(lh, rh);
  const latH: Vec3 = [lat[0], 0, lat[2]];
  const n = norm(latH);
  const left: Vec3 = n > 1e-9 ? [latH[0] / n, 0, latH[2] / n] : [NaN, NaN, NaN];
  // fwd = left × up(0, 1, 0)
  const fwd: Vec3 = [-left[2], 0, left[0]];
  const trunk = sub(mid(ls, rs), mid(lh, rh));
  return {
    kneeL: flexion(lh, lk, la),
    kneeR: flexion(rh, rk, ra),
    hipL: flexion(ls, lh, lk),
    hipR: flexion(rs, rh, rk),
    trunkForward: planeAngle(trunk, fwd),
    trunkLateral: planeAngle(trunk, left),
    pelvisTilt: Math.atan2(lat[1], n) * DEG,
    shankL: lean(sub(lk, la), fwd, left),
    shankR: lean(sub(rk, ra), fwd, left),
    ankleLeadL: dot(sub(la, ra), fwd),
  };
}

function range(xs: readonly number[]): number {
  let lo = Infinity;
  let hi = -Infinity;
  for (const x of xs) {
    if (!Number.isFinite(x)) continue;
    if (x < lo) lo = x;
    if (x > hi) hi = x;
  }
  return hi >= lo ? hi - lo : 0;
}

export type Side = "left" | "right";

/** 움직이는 쪽. 런지는 앞다리, 그 밖은 엉덩관절 + 무릎 굽힘의 변화 폭이 큰 쪽. 같으면 왼쪽 */
export function movingSide(s: readonly FrameSignals[], exerciseId: string): Side {
  if (exerciseId === "split_lunge") {
    let sum = 0;
    let count = 0;
    for (const f of s) {
      if (Number.isFinite(f.ankleLeadL)) {
        sum += f.ankleLeadL;
        count += 1;
      }
    }
    return count > 0 && sum / count < 0 ? "right" : "left";
  }
  const left = range(s.map((f) => f.hipL)) + range(s.map((f) => f.kneeL));
  const right = range(s.map((f) => f.hipR)) + range(s.map((f) => f.kneeR));
  return right > left ? "right" : "left";
}

/** 프레임마다 8채널(feat-v1 순서)과 움직이는 쪽 */
export function channels(frames: readonly Joints8[], exerciseId: string): { rows: number[][]; side: Side | null } {
  const s = frames.map(frameSignals);
  if (UNILATERAL.has(exerciseId)) {
    const side = movingSide(s, exerciseId);
    const l = side === "left";
    const sign = l ? 1 : -1;
    const rows = s.map((f) => [
      l ? f.kneeL : f.kneeR,
      l ? f.kneeR : f.kneeL,
      l ? f.hipL : f.hipR,
      l ? f.hipR : f.hipL,
      f.trunkForward,
      sign * f.trunkLateral,
      sign * f.pelvisTilt,
      l ? f.shankL : f.shankR,
    ]);
    return { rows, side };
  }
  const rows = s.map((f) => [f.kneeL, f.kneeR, f.hipL, f.hipR, f.trunkForward, f.trunkLateral, f.pelvisTilt, (f.shankL + f.shankR) / 2]);
  return { rows, side: null };
}

/** numpy.interp와 같은 선형 보간(xs는 증가 순서) */
function interp(x: number, xs: readonly number[], ys: readonly number[]): number {
  const n = xs.length;
  if (x <= num(xs, 0)) return num(ys, 0);
  if (x >= num(xs, n - 1)) return num(ys, n - 1);
  let lo = 0;
  let hi = n - 1;
  while (hi - lo > 1) {
    const m = (lo + hi) >> 1;
    if (num(xs, m) <= x) lo = m;
    else hi = m;
  }
  const x0 = num(xs, lo);
  const x1 = num(xs, hi);
  return num(ys, lo) + ((num(ys, hi) - num(ys, lo)) * (x - x0)) / (x1 - x0);
}

/** [T][C] (시각 t, 초) → 64 시점 [64 × C] 행 우선. 계산할 수 없는 프레임은 뺀다. */
export function resample(rows: readonly (readonly number[])[], t: readonly number[]): Float64Array | null {
  const keep: number[] = [];
  for (let i = 0; i < rows.length; i++) {
    if (Number.isFinite(t[i]) && rows[i]?.every(Number.isFinite) === true) keep.push(i);
  }
  if (keep.length < MIN_FRAMES) return null;
  const ts = keep.map((i) => num(t, i));
  const t0 = num(ts, 0);
  const t1 = num(ts, ts.length - 1);
  if (!(t1 > t0)) return null;
  const c = rows[keep[0] ?? 0]?.length ?? 0;
  const out = new Float64Array(STEPS * c);
  const step = (t1 - t0) / (STEPS - 1);
  for (let ch = 0; ch < c; ch++) {
    const ys = keep.map((i) => num(rows[i], ch));
    for (let k = 0; k < STEPS; k++) {
      const g = k === STEPS - 1 ? t1 : t0 + k * step;
      out[k * c + ch] = interp(g, ts, ys);
    }
  }
  return out;
}

/** 반복 1회의 관절 8개와 시각(초) → feat-v1 [64 × 8] float32(행 우선). 만들 수 없으면 null */
export function repFeatures(frames: readonly Joints8[], t: readonly number[], exerciseId: string): Float32Array | null {
  const { rows } = channels(frames, exerciseId);
  const out = resample(rows, t);
  return out ? Float32Array.from(out) : null;
}

/** MediaPipe 월드 좌표(x 오른쪽, y 아래, z 카메라에서 멀어짐) → 입력 규약(+Y 위). x축 기준 180° 회전 */
export function toCanonical(p: { x: number; y: number; z: number }): Vec3 {
  return [p.x, -p.y, -p.z];
}

/** 서버로 보내는 형식(SPEC 10): float32 리틀 엔디언을 base64로 */
export function encodeFeatures(f: Float32Array): {
  schema: typeof FEATURE_SCHEMA;
  shape: [64, 8];
  encoding: "f32-base64";
  data: string;
} {
  const bytes = new Uint8Array(f.length * 4);
  const view = new DataView(bytes.buffer);
  f.forEach((v, i) => view.setFloat32(i * 4, v, true));
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return {
    schema: FEATURE_SCHEMA,
    shape: [STEPS, CHANNELS],
    encoding: "f32-base64",
    data: btoa(bin),
  };
}
