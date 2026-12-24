// 카메라 준비 확인(DESIGN 7.2, SPEC U3). 지금 고쳐야 할 것 하나만 고른다.
// 순수 함수다. 밝기는 호출하는 쪽에서 영상 일부를 줄여 읽은 평균 밝기(0~255)를 넘긴다.
import type { Landmark, View } from "../engine/types";

export type CheckId = "no_person" | "multiple_people" | "dark" | "body_cut" | "wrong_direction" | "ok";

export const CHECK_MESSAGES = {
  no_person: "화면 안으로 들어와 주세요",
  multiple_people: "한 사람만 화면에 있어야 해요",
  dark: "불을 켜거나 창 쪽을 바라봐 주세요",
  body_cut: "두 걸음 뒤로 가 주세요",
  wrong_direction_side: "오른쪽 어깨가 카메라를 향하게 서 주세요",
  wrong_direction_front: "카메라를 정면으로 바라봐 주세요",
  ok: "좋아요. 이제 시작할게요",
} as const;

/** 이보다 어두우면 안내한다(평균 밝기 0~255). 개발용 초기값 */
export const DARK_LUMA = 50;
/** 어깨 너비 ÷ 상체 길이. 옆모습은 이보다 작아야 한다 */
export const SIDE_MAX_SHOULDER_RATIO = 0.45;
/** 앞모습은 이보다 커야 한다 */
export const FRONT_MIN_SHOULDER_RATIO = 0.55;
/** 두 사람의 골반 중심이 이보다 가까우면 같은 사람을 두 번 찾은 것으로 본다(정규화 좌표) */
export const SAME_PERSON_DISTANCE = 0.1;
const MIN_VISIBILITY = 0.5;

const NOSE = 0;
const L_SHOULDER = 11;
const R_SHOULDER = 12;
const L_HIP = 23;
const R_HIP = 24;
const L_ANKLE = 27;
const R_ANKLE = 28;

export interface CameraCheckInput {
  poses: readonly (readonly Landmark[])[];
  width: number;
  height: number;
  /** 평균 밝기 0~255. 아직 모르면 null */
  luma: number | null;
  view: View;
}

export interface CameraCheckResult {
  id: CheckId;
  message: string;
}

const visible = (lm: Landmark | undefined): lm is Landmark =>
  lm !== undefined && (lm.visibility ?? 1) >= MIN_VISIBILITY && lm.x >= 0 && lm.x <= 1 && lm.y >= 0 && lm.y <= 1;

function hipCenter(p: readonly Landmark[]): { x: number; y: number } | null {
  const l = p[L_HIP];
  const r = p[R_HIP];
  if (!l || !r) return null;
  return { x: (l.x + r.x) / 2, y: (l.y + r.y) / 2 };
}

/** 같은 사람을 두 번 찾은 결과를 하나로 본다. */
export function countPeople(poses: readonly (readonly Landmark[])[]): number {
  const centers: { x: number; y: number }[] = [];
  for (const p of poses) {
    const c = hipCenter(p);
    if (!c) continue;
    if (!centers.some((o) => Math.hypot(o.x - c.x, o.y - c.y) < SAME_PERSON_DISTANCE)) centers.push(c);
  }
  return centers.length;
}

/** 어깨 너비 ÷ 상체 길이(픽셀). 계산할 수 없으면 null */
export function shoulderRatio(p: readonly Landmark[], width: number, height: number): number | null {
  const ls = p[L_SHOULDER];
  const rs = p[R_SHOULDER];
  const lh = p[L_HIP];
  const rh = p[R_HIP];
  if (!visible(ls) || !visible(rs) || !lh || !rh) return null;
  const sx = ((ls.x + rs.x) / 2) * width;
  const sy = ((ls.y + rs.y) / 2) * height;
  const hx = ((lh.x + rh.x) / 2) * width;
  const hy = ((lh.y + rh.y) / 2) * height;
  const torso = Math.hypot(sx - hx, sy - hy);
  if (torso === 0) return null;
  return Math.abs(ls.x - rs.x) * width / torso;
}

export function evaluateCamera(input: CameraCheckInput): CameraCheckResult {
  const result = (id: Exclude<CheckId, "wrong_direction">): CameraCheckResult => ({ id, message: CHECK_MESSAGES[id] });
  const people = countPeople(input.poses);
  if (people === 0) return result("no_person");
  if (people > 1) return result("multiple_people");
  if (input.luma !== null && input.luma < DARK_LUMA) return result("dark");

  const p = input.poses[0] ?? [];
  const headIn = visible(p[NOSE]);
  const feetIn = visible(p[L_ANKLE]) || visible(p[R_ANKLE]);
  if (!headIn || !feetIn) return result("body_cut");

  const ratio = shoulderRatio(p, input.width, input.height);
  const wrong =
    input.view === "side"
      ? ratio !== null && ratio > SIDE_MAX_SHOULDER_RATIO
      : ratio === null || ratio < FRONT_MIN_SHOULDER_RATIO;
  if (wrong) {
    return {
      id: "wrong_direction",
      message: input.view === "side" ? CHECK_MESSAGES.wrong_direction_side : CHECK_MESSAGES.wrong_direction_front,
    };
  }
  return result("ok");
}

/**
 * 안내가 깜박이지 않도록 같은 결과가 stableMs 이어져야 화면의 안내를 바꾸고,
 * 통과 상태가 passMs(2초) 이어지면 다음 단계로 간다(DESIGN 7.2).
 */
export class ReadinessTracker {
  private shown: CameraCheckResult | null = null;
  private candidate: CameraCheckResult | null = null;
  private candidateSince = 0;
  private okSince: number | null = null;

  constructor(
    private readonly passMs = 2000,
    private readonly stableMs = 500,
  ) {}

  push(tMs: number, r: CameraCheckResult): { shown: CameraCheckResult; changed: boolean; ready: boolean; okForMs: number } {
    if (r.id === "ok") this.okSince ??= tMs;
    else this.okSince = null;

    let changed = false;
    if (this.shown === null) {
      this.shown = r;
      changed = true;
    } else if (r.id !== this.shown.id || r.message !== this.shown.message) {
      if (this.candidate?.id !== r.id || this.candidate.message !== r.message) {
        this.candidate = r;
        this.candidateSince = tMs;
      }
      // 통과는 바로 보여준다. 문제 안내는 잠깐 이어질 때만 바꾼다.
      if (r.id === "ok" || tMs - this.candidateSince >= this.stableMs) {
        this.shown = r;
        this.candidate = null;
        changed = true;
      }
    } else {
      this.candidate = null;
    }
    const okForMs = this.okSince === null ? 0 : tMs - this.okSince;
    return { shown: this.shown, changed, ready: okForMs >= this.passMs, okForMs };
  }

  reset(): void {
    this.shown = null;
    this.candidate = null;
    this.okSince = null;
  }
}

/** RGBA 픽셀 배열의 평균 밝기(BT.601 근사, 0~255) */
export function meanLuma(rgba: ArrayLike<number>): number {
  const n = Math.floor(rgba.length / 4);
  if (n === 0) return 0;
  let sum = 0;
  for (let i = 0; i < n * 4; i += 4) sum += 0.299 * (rgba[i] ?? 0) + 0.587 * (rgba[i + 1] ?? 0) + 0.114 * (rgba[i + 2] ?? 0);
  return sum / n;
}
