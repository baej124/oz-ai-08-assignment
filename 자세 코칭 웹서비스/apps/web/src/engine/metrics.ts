// 프레임 하나에서 지표를 잰다(SPEC 7.2). 품질이 낮은 관절은 쓰지 않고, 측정하지 못한 값은 추측하지 않는다.
import { angleFromVerticalDeg, distance, flexionDeg, lineTiltDeg, midpoint, toPixels, type Point } from "./geometry";
import { JOINT_INDEX, otherSide, SIDES } from "./landmarks";
import type { Joint, PoseFrame, Side, View } from "./types";

export type Metric = "knee_flexion" | "hip_flexion" | "trunk_forward" | "pelvis_tilt" | "pelvis_shift";
export type SideMode = "nearest" | "left" | "right" | "moving";

export const FRAME_VARIABLES = [
  "trunk_forward_deg",
  "pelvis_tilt_deg",
  "knee_flexion_deg",
  "hip_flexion_deg",
  "knee_inward_ratio",
  "pelvis_shift_ratio",
] as const;
export type FrameVarName = (typeof FRAME_VARIABLES)[number];
export type FrameVars = Partial<Record<FrameVarName, number>>;

export interface MeasureSpec {
  view: View;
  metric: Metric;
  side: SideMode;
  required: readonly Joint[];
  minVisibility: number;
}

export interface MeasureRefs {
  /** nearest일 때 기준 측정에서 정한 쪽. 정하기 전에는 null */
  fixedSide: Side | null;
  /** 골반 이동을 나눌 다리 길이(픽셀). 기준 측정 전에는 null → 그 프레임의 다리 길이 */
  legLengthPx: number | null;
  /** 골반 이동의 기준 위치(골반 중심의 가로 픽셀). 없으면 0 */
  originXPx?: number | null;
}

export interface FrameMeasure {
  /** 필수 관절이 모두 보여 횟수 신호를 쓸 수 있는가 */
  ok: boolean;
  missing: Joint[];
  side: Side | null;
  /**
   * 횟수 신호의 원래 값. pelvis_shift는 (골반 중심의 가로 위치 − 기준 위치) ÷ 다리 길이(부호 있음).
   * 절대 위치가 아니라 기준 위치와의 차이를 나누므로 다리 길이의 흔들림이 크게 번지지 않는다.
   */
  primary: number | null;
  vars: FrameVars;
  /** 앞모습: 이 프레임의 골반 중심 가로 위치와 다리 길이(픽셀). 기준 측정에 쓴다. */
  hipMidXPx?: number;
  legLengthPx?: number;
}

type Px = Partial<Record<Joint, Point>>;

function visiblePoints(frame: PoseFrame, side: Side, minVisibility: number): Px {
  const out: Px = {};
  const lms = frame.landmarks;
  if (!lms) return out;
  for (const joint of Object.keys(JOINT_INDEX[side]) as Joint[]) {
    const lm = lms[JOINT_INDEX[side][joint]];
    if (!lm) continue;
    const inFrame = lm.x >= 0 && lm.x <= 1 && lm.y >= 0 && lm.y <= 1;
    if (inFrame && (lm.visibility ?? 1) >= minVisibility) out[joint] = toPixels(lm, frame.width, frame.height);
  }
  return out;
}

const missingOf = (p: Px, required: readonly Joint[]) => required.filter((j) => !p[j]);

/** 필수 관절의 평균 visibility가 높은 쪽 */
export function chooseNearestSide(frame: PoseFrame, required: readonly Joint[]): Side | null {
  const lms = frame.landmarks;
  if (!lms) return null;
  const score = (side: Side) =>
    required.reduce((sum, j) => sum + (lms[JOINT_INDEX[side][j]]?.visibility ?? 0), 0);
  return score("right") > score("left") ? "right" : "left";
}

/** 앞모습 다리 길이: 양쪽 엉덩이-발목 거리의 평균(픽셀) */
export function legLengthPx(frame: PoseFrame): number | null {
  const lms = frame.landmarks;
  if (!lms) return null;
  const lens = SIDES.map((s) => {
    const h = lms[JOINT_INDEX[s].hip];
    const a = lms[JOINT_INDEX[s].ankle];
    return h && a ? distance(toPixels(h, frame.width, frame.height), toPixels(a, frame.width, frame.height)) : null;
  }).filter((v): v is number => v !== null);
  return lens.length ? lens.reduce((a, b) => a + b, 0) / lens.length : null;
}

function sideVars(p: Px): FrameVars {
  const vars: FrameVars = {};
  const knee = p.hip && p.knee && p.ankle ? flexionDeg(p.hip, p.knee, p.ankle) : null;
  const hip = p.shoulder && p.hip && p.knee ? flexionDeg(p.shoulder, p.hip, p.knee) : null;
  const trunk = p.hip && p.shoulder ? angleFromVerticalDeg(p.hip, p.shoulder) : null;
  if (knee !== null) vars.knee_flexion_deg = knee;
  if (hip !== null) vars.hip_flexion_deg = hip;
  if (trunk !== null) vars.trunk_forward_deg = trunk;
  return vars;
}

function primaryOf(metric: Metric, vars: FrameVars, shift: number | undefined): number | null {
  switch (metric) {
    case "knee_flexion":
      return vars.knee_flexion_deg ?? null;
    case "hip_flexion":
      return vars.hip_flexion_deg ?? null;
    case "trunk_forward":
      return vars.trunk_forward_deg ?? null;
    case "pelvis_tilt":
      return vars.pelvis_tilt_deg ?? null;
    case "pelvis_shift":
      return shift ?? null;
  }
}

function measureSide(frame: PoseFrame, spec: MeasureSpec, refs: MeasureRefs): FrameMeasure {
  const pts = { left: visiblePoints(frame, "left", spec.minVisibility), right: visiblePoints(frame, "right", spec.minVisibility) };
  const result = (side: Side): FrameMeasure => {
    const missing = missingOf(pts[side], spec.required);
    const vars = sideVars(pts[side]);
    const ok = missing.length === 0;
    return { ok, missing, side, primary: ok ? primaryOf(spec.metric, vars, undefined) : null, vars };
  };

  if (spec.side === "moving") {
    const candidates = SIDES.map(result);
    let best: FrameMeasure | null = null;
    for (const c of candidates) {
      if (c.ok && c.primary !== null && (best?.primary == null || c.primary > best.primary)) best = c;
    }
    return best ?? candidates.reduce((a, b) => (b.missing.length < a.missing.length ? b : a));
  }
  const side = spec.side === "nearest" ? (refs.fixedSide ?? chooseNearestSide(frame, spec.required)) : spec.side;
  return side ? result(side) : { ok: false, missing: [...spec.required], side: null, primary: null, vars: {} };
}

function measureFront(frame: PoseFrame, spec: MeasureSpec, refs: MeasureRefs): FrameMeasure {
  const pts = { left: visiblePoints(frame, "left", spec.minVisibility), right: visiblePoints(frame, "right", spec.minVisibility) };
  const missing = spec.required.filter((j) => !pts.left[j] || !pts.right[j]);
  const vars: FrameVars = {};
  const { left: L, right: R } = pts;

  if (L.hip && R.hip) {
    const tilt = lineTiltDeg(L.hip, R.hip);
    if (tilt !== null) vars.pelvis_tilt_deg = tilt;
  }
  if (L.hip && R.hip && L.shoulder && R.shoulder) {
    const trunk = angleFromVerticalDeg(midpoint(L.hip, R.hip), midpoint(L.shoulder, R.shoulder));
    if (trunk !== null) vars.trunk_forward_deg = trunk;
  }

  let shift: number | undefined;
  let side: Side | null = null;
  let hipMidXPx: number | undefined;
  let frameLeg: number | undefined;
  if (L.hip && R.hip && L.ankle && R.ankle) {
    const legs = {
      left: { hip: L.hip, knee: L.knee, ankle: L.ankle },
      right: { hip: R.hip, knee: R.knee, ankle: R.ankle },
    };
    const mid = midpoint(L.hip, R.hip);
    frameLeg = (distance(L.hip, L.ankle) + distance(R.hip, R.ankle)) / 2;
    hipMidXPx = mid.x;
    const leg = refs.legLengthPx ?? frameLeg;
    if (leg > 0) shift = (mid.x - (refs.originXPx ?? 0)) / leg;
    // 골반이 옮겨 간 쪽의 다리가 굽는다: 발목이 골반 중심에 더 가까운 쪽
    side = Math.abs(R.ankle.x - mid.x) < Math.abs(L.ankle.x - mid.x) ? "right" : "left";
    const bent = legs[side];
    const otherHip = legs[otherSide(side)].hip;
    if (bent.knee) {
      const knee = flexionDeg(bent.hip, bent.knee, bent.ankle);
      if (knee !== null) vars.knee_flexion_deg = knee;
      const inward = kneeInwardRatio(bent.hip, bent.knee, bent.ankle, otherHip, leg);
      if (inward !== undefined) vars.knee_inward_ratio = inward;
    }
  }

  const ok = missing.length === 0;
  const out: FrameMeasure = { ok, missing, side, primary: ok ? primaryOf(spec.metric, vars, shift) : null, vars };
  if (hipMidXPx !== undefined) out.hipMidXPx = hipMidXPx;
  if (frameLeg !== undefined) out.legLengthPx = frameLeg;
  return out;
}

/** 엉덩이-발목 선에서 무릎이 몸 안쪽(반대쪽 엉덩이 방향)으로 벗어난 거리 ÷ 다리 길이 */
function kneeInwardRatio(hip: Point, knee: Point, ankle: Point, otherHip: Point, leg: number): number | undefined {
  if (ankle.y === hip.y || leg <= 0) return undefined;
  const lineX = hip.x + ((ankle.x - hip.x) * (knee.y - hip.y)) / (ankle.y - hip.y);
  const inwardDir = Math.sign(otherHip.x - hip.x) || 1;
  return ((knee.x - lineX) * inwardDir) / leg;
}

export function measureFrame(frame: PoseFrame, spec: MeasureSpec, refs: MeasureRefs): FrameMeasure {
  if (!frame.landmarks) return { ok: false, missing: [...spec.required], side: null, primary: null, vars: {} };
  return spec.view === "front" ? measureFront(frame, spec, refs) : measureSide(frame, spec, refs);
}
