// 목표 호(DESIGN 1장 "대표 요소", 12장 상태: 준비·이동·도달·부분·측정 못 함).
// 움직이는 관절을 중심으로 반원을 그린다. 옅은 띠 = 오늘의 목표 구간, 굵은 선 = 지금 이동량.
import type { CounterState } from "../../../engine/repCounter";
import type { Phase, SessionEvent } from "../../../engine/session";
import type { Landmark, Side } from "../../../engine/types";
import type { Metric } from "../../../engine/metrics";

export type ArcState = "ready" | "moving" | "reached" | "partial" | "unmeasured";

export interface ArcModel {
  state: ArcState;
  /** 지금 이동량, 0~1 */
  fraction: number;
  /** 목표 띠의 시작, 0~1. 기준 측정 전에는 null(띠 없음) */
  bandStart: number | null;
  /** 이번 반복에서 목표 띠에 닿았는가(띠를 채운다) */
  filled: boolean;
}

/** 반원은 목표의 1.25배까지 그린다. 기준 측정 전에는 단위별 기본 눈금 */
export const SCALE_OVER_TARGET = 1.25;
export const DEFAULT_SCALE = { deg: 100, ratio: 0.5 } as const;
/** 반복이 끝난 뒤 결과 모양(도달·부분)을 보여주는 시간 */
export const RESULT_SHOW_MS = 1000;

export interface ArcInput {
  tMs: number;
  phase: Phase;
  state: CounterState;
  d: number | null;
  target: number | null;
  events: readonly SessionEvent[];
}

/**
 * 프레임마다 목표 호의 상태를 정한다. 목표 띠에 처음 닿은 프레임에 justReached=true(확인음 1회).
 */
export class ArcTracker {
  private reachedThisRep = false;
  private result: { state: "reached" | "partial" | "unmeasured"; until: number } | null = null;

  constructor(
    private readonly unit: "deg" | "ratio",
    private readonly tolerance: number,
  ) {}

  push(i: ArcInput): { model: ArcModel; justReached: boolean } {
    for (const e of i.events) {
      if (e.type === "rep") this.result = { state: e.result === "full" ? "reached" : "partial", until: i.tMs + RESULT_SHOW_MS };
      if (e.type === "rep_unmeasured") this.result = { state: "unmeasured", until: i.tMs + RESULT_SHOW_MS };
      if (e.type === "rep" || e.type === "rep_ignored" || e.type === "rep_unmeasured" || e.type === "calibration_rep") {
        this.reachedThisRep = false;
      }
    }
    if (this.result && i.tMs >= this.result.until) this.result = null;

    const scale = i.target !== null ? i.target * SCALE_OVER_TARGET : DEFAULT_SCALE[this.unit];
    const bandStart = i.target !== null ? Math.max(0, (i.target - this.tolerance) / scale) : null;
    const fraction = i.d === null ? 0 : Math.min(1, Math.max(0, i.d / scale));

    let justReached = false;
    if (i.phase === "running" && i.state === "moving" && i.target !== null && i.d !== null && i.d >= i.target - this.tolerance) {
      justReached = !this.reachedThisRep;
      this.reachedThisRep = true;
    }

    let state: ArcState;
    if (i.state === "invalid" || (i.phase !== "ready_hold" && i.d === null)) state = "unmeasured";
    else if (i.state === "moving") state = this.reachedThisRep ? "reached" : "moving";
    else state = this.result?.state ?? "ready";

    return {
      model: { state, fraction, bandStart, filled: this.reachedThisRep || this.result?.state === "reached" },
      justReached,
    };
  }
}

export interface Anchor {
  x: number;
  y: number;
  radius: number;
}

const IDX = { shoulder: [11, 12], hip: [23, 24], knee: [25, 26], ankle: [27, 28] } as const;
const sideIdx = (side: Side) => (side === "left" ? 0 : 1);

/**
 * 호를 그릴 중심(화면 픽셀)과 반지름. 화면은 거울처럼 뒤집어 보여주므로 x를 뒤집는다(DESIGN 7.3).
 * 측정에는 원래 좌우를 그대로 쓴다.
 */
export function arcAnchor(
  lms: readonly Landmark[],
  metric: Metric,
  side: Side | null,
  displayW: number,
  displayH: number,
  mirrored: boolean,
): Anchor | null {
  const px = (i: number) => {
    const l = lms[i];
    return l ? { x: (mirrored ? 1 - l.x : l.x) * displayW, y: l.y * displayH } : null;
  };
  const mid = (pair: readonly [number, number]) => {
    const a = px(pair[0]);
    const b = px(pair[1]);
    return a && b ? { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 } : null;
  };
  let center: { x: number; y: number } | null;
  let ref: { x: number; y: number } | null;
  if (metric === "knee_flexion" && side) {
    center = px(IDX.knee[sideIdx(side)]);
    ref = px(IDX.hip[sideIdx(side)]);
  } else if (metric === "hip_flexion" && side) {
    center = px(IDX.hip[sideIdx(side)]);
    ref = px(IDX.knee[sideIdx(side)]);
  } else {
    center = mid(IDX.hip);
    ref = mid(IDX.knee);
  }
  if (!center || !ref) return null;
  const radius = Math.max(40, 0.7 * Math.hypot(center.x - ref.x, center.y - ref.y));
  return { x: center.x, y: center.y, radius };
}

/** 반원 위의 각도(캔버스 기준, 왼쪽 π → 위 → 오른쪽 2π) */
export function fractionToAngle(f: number): number {
  return Math.PI + Math.PI * Math.min(1, Math.max(0, f));
}
