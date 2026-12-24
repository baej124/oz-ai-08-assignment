// 시험용 자세 만들기. 픽셀 공간에서 막대 인형을 세운 뒤 영상 크기로 나눠 정규화한다.
import { JOINT_INDEX, POSE_LANDMARK_COUNT } from "../landmarks";
import type { Joint, Landmark, PoseFrame, Side } from "../types";

export interface Px {
  x: number;
  y: number;
}

const DEG = Math.PI / 180;

export interface SidePoseOptions {
  /** 무릎 굽힘(°) */
  kneeFlexionDeg: number;
  /** 상체 앞 숙임(°), 화면 수직선 기준 */
  trunkLeanDeg?: number;
  /** 엉덩관절 추가 굽힘(°): 허벅지를 앞으로 든다(무릎 들기 등) */
  thighRaiseDeg?: number;
  /** 사람 키에 해당하는 픽셀 */
  heightPx?: number;
  /** 발목 위치(픽셀) */
  anklePx?: Px;
}

/** 옆모습 관절의 픽셀 좌표. 발목에서 위로 쌓는다(y는 아래로 증가). */
export function sidePosePx(o: SidePoseOptions): Record<Joint, Px> {
  const h = o.heightPx ?? 600;
  const shin = 0.25 * h;
  const thigh = 0.25 * h;
  const trunk = 0.3 * h;
  const a = (o.kneeFlexionDeg / 2) * DEG;
  const ankle = o.anklePx ?? { x: 400, y: 650 };
  const knee = { x: ankle.x + shin * Math.sin(a), y: ankle.y - shin * Math.cos(a) };
  const hip = { x: knee.x - thigh * Math.sin(a), y: knee.y - thigh * Math.cos(a) };
  const lean = (o.trunkLeanDeg ?? 0) * DEG;
  const shoulder = { x: hip.x + trunk * Math.sin(lean), y: hip.y - trunk * Math.cos(lean) };
  let kneeOut = knee;
  if (o.thighRaiseDeg) {
    // 엉덩이를 중심으로 허벅지와 정강이를 앞으로 돌린다.
    const r = -o.thighRaiseDeg * DEG;
    const rot = (p: Px): Px => {
      const dx = p.x - hip.x;
      const dy = p.y - hip.y;
      return { x: hip.x + dx * Math.cos(r) - dy * Math.sin(r), y: hip.y + dx * Math.sin(r) + dy * Math.cos(r) };
    };
    kneeOut = rot(knee);
    const ankleOut = rot(ankle);
    return { shoulder, hip, knee: kneeOut, ankle: ankleOut, heel: ankleOut, foot_index: ankleOut };
  }
  return { shoulder, hip, knee: kneeOut, ankle, heel: ankle, foot_index: { x: ankle.x + 0.05 * h, y: ankle.y } };
}

export interface FrameOptions {
  width?: number;
  height?: number;
  /** 카메라에 가까운 쪽 */
  near?: Side;
  nearVisibility?: number;
  farVisibility?: number;
  /** 보이지 않게 할 관절(양쪽) */
  hidden?: readonly Joint[];
}

/** 픽셀 좌표 → 정규화된 33개 관절. 먼 쪽 다리는 같은 자리에 겹쳐 둔다. */
export function toFrame(
  tMs: number,
  px: Record<Joint, Px> | { left: Record<Joint, Px>; right: Record<Joint, Px> },
  o: FrameOptions = {},
): PoseFrame {
  const width = o.width ?? 1280;
  const height = o.height ?? 720;
  const near = o.near ?? "left";
  const lms: Landmark[] = Array.from({ length: POSE_LANDMARK_COUNT }, () => ({ x: 0.5, y: 0.5, visibility: 0 }));
  const perSide = "left" in px ? px : { left: px, right: px };
  for (const side of ["left", "right"] as const) {
    const vis = side === near ? (o.nearVisibility ?? 0.95) : (o.farVisibility ?? 0.7);
    for (const joint of Object.keys(JOINT_INDEX[side]) as Joint[]) {
      const p = perSide[side][joint];
      const hidden = o.hidden?.includes(joint) ?? false;
      lms[JOINT_INDEX[side][joint]] = { x: p.x / width, y: p.y / height, visibility: hidden ? 0.05 : vis };
    }
  }
  return { tMs, width, height, landmarks: lms };
}

export interface FrontPoseOptions {
  /** 골반 가로 이동(픽셀, +는 화면 오른쪽) */
  shiftPx?: number;
  /** 골반 기울기(°) */
  pelvisTiltDeg?: number;
  /** 굽힌 쪽 무릎을 몸 안쪽으로 보내는 정도(픽셀) */
  kneeInwardPx?: number;
}

/**
 * 앞모습. 사람의 왼쪽이 화면 오른쪽에 온다(거울 뒤집기 전 원본 영상).
 * 옆 런지: 골반이 이동한 쪽의 다리가 굽는다.
 */
export function frontPosePx(o: FrontPoseOptions = {}): { left: Record<Joint, Px>; right: Record<Joint, Px> } {
  const cx = 640;
  const shift = o.shiftPx ?? 0;
  const tilt = (o.pelvisTiltDeg ?? 0) * DEG;
  const halfHip = 60;
  const hipY = 380;
  const ankleY = 660;
  const footHalf = 160;
  const mid = { x: cx + shift, y: hipY };
  const hip = (sign: number): Px => ({ x: mid.x + sign * halfHip * Math.cos(tilt), y: mid.y + sign * halfHip * Math.sin(tilt) });
  const leg = (sign: number): Record<Joint, Px> => {
    const h = hip(sign);
    const ankle = { x: cx + sign * footHalf, y: ankleY };
    const bent = Math.sign(shift) === sign;
    const k = { x: (h.x + ankle.x) / 2, y: (h.y + ankle.y) / 2 };
    // 몸 안쪽 = 화면 가운데 쪽
    const knee = bent && o.kneeInwardPx ? { x: k.x - sign * o.kneeInwardPx, y: k.y } : k;
    const shoulder = { x: h.x, y: h.y - 200 };
    return { shoulder, hip: h, knee, ankle, heel: ankle, foot_index: ankle };
  };
  // 화면 오른쪽(+) = 사람의 왼쪽
  return { left: leg(+1), right: leg(-1) };
}
