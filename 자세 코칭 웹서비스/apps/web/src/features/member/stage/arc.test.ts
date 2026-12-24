import { describe, expect, it } from "vitest";
import { sidePosePx, toFrame } from "../../../engine/testing/poses";
import type { SessionEvent } from "../../../engine/session";
import { arcAnchor, ArcTracker, DEFAULT_SCALE, fractionToAngle, RESULT_SHOW_MS, SCALE_OVER_TARGET, type ArcInput } from "./arc";
import { missingMessage } from "./labels";

const run = (o: Partial<ArcInput>): ArcInput => ({
  tMs: 0,
  phase: "running",
  state: "ready",
  d: 0,
  target: 80,
  events: [],
  ...o,
});
const rep = (result: "full" | "partial"): SessionEvent => ({
  type: "rep",
  seq: 1,
  result,
  peak: 0,
  target: 80,
  startMs: 0,
  endMs: 0,
  durationMs: 0,
  quality: 1,
  cues: [],
});

describe("ArcTracker: 목표 호 상태", () => {
  it("준비 → 이동 → 도달(확인음 1회) → 반복 끝나면 잠시 도달 모양 → 준비", () => {
    const a = new ArcTracker("deg", 10);
    expect(a.push(run({ d: 0 })).model).toMatchObject({ state: "ready", fraction: 0, filled: false });
    const scale = 80 * SCALE_OVER_TARGET;
    expect(a.push(run({ tMs: 100, state: "moving", d: 40 })).model).toMatchObject({ state: "moving", fraction: 40 / scale });
    const hit = a.push(run({ tMs: 200, state: "moving", d: 72 }));
    expect(hit).toMatchObject({ justReached: true, model: { state: "reached", filled: true, bandStart: 70 / scale } });
    expect(a.push(run({ tMs: 300, state: "moving", d: 85 })).justReached).toBe(false);
    expect(a.push(run({ tMs: 400, state: "moving", d: 60 })).model.state).toBe("reached");
    const end = a.push(run({ tMs: 500, d: 5, events: [rep("full")] }));
    expect(end.model).toMatchObject({ state: "reached", filled: true });
    expect(a.push(run({ tMs: 500 + RESULT_SHOW_MS, d: 0 })).model).toMatchObject({ state: "ready", filled: false });
    // 다음 반복에서 다시 확인음
    expect(a.push(run({ tMs: 2000, state: "moving", d: 75 })).justReached).toBe(true);
  });

  it("목표에 못 미친 반복은 부분 모양", () => {
    const a = new ArcTracker("deg", 10);
    a.push(run({ state: "moving", d: 50 }));
    expect(a.push(run({ tMs: 10, d: 5, events: [rep("partial")] })).model).toMatchObject({ state: "partial", filled: false });
  });

  it("가림·측정 못 함", () => {
    const a = new ArcTracker("deg", 10);
    expect(a.push(run({ state: "invalid", d: null })).model.state).toBe("unmeasured");
    expect(a.push(run({ d: null })).model.state).toBe("unmeasured");
    const ev: SessionEvent = { type: "rep_unmeasured", reason: "occluded", missing: ["knee"], startMs: 0, endMs: 0 };
    expect(a.push(run({ tMs: 10, d: 0, events: [ev] })).model.state).toBe("unmeasured");
  });

  it("기준 측정 전에는 띠가 없고 기본 눈금을 쓴다", () => {
    const a = new ArcTracker("ratio", 0.05);
    const m = a.push(run({ phase: "calibrating", target: null, state: "moving", d: 0.25 })).model;
    expect(m).toMatchObject({ bandStart: null, fraction: 0.25 / DEFAULT_SCALE.ratio, state: "moving" });
    expect(a.push(run({ phase: "ready_hold", target: null, d: null })).model.state).toBe("ready");
  });

  it("기준 측정 반복 사이에는 도달 표시를 지운다", () => {
    const a = new ArcTracker("deg", 10);
    a.push(run({ state: "moving", d: 90 }));
    const ev: SessionEvent = { type: "calibration_rep", n: 1, of: 3, peak: 90, tMs: 0 };
    expect(a.push(run({ tMs: 10, d: 0, events: [ev] })).model.filled).toBe(false);
  });

  it("이동량은 0~1로 자른다", () => {
    const a = new ArcTracker("deg", 10);
    expect(a.push(run({ d: -5 })).model.fraction).toBe(0);
    expect(a.push(run({ d: 500, state: "moving" })).model.fraction).toBe(1);
  });
});

describe("arcAnchor: 거울 화면", () => {
  const lms = toFrame(0, sidePosePx({ kneeFlexionDeg: 60 })).landmarks!;
  it("무릎 굽힘은 무릎이 중심, 화면은 좌우를 뒤집는다", () => {
    const knee = lms[25]!;
    const plain = arcAnchor(lms, "knee_flexion", "left", 1280, 720, false)!;
    const mirrored = arcAnchor(lms, "knee_flexion", "left", 1280, 720, true)!;
    expect(plain.x).toBeCloseTo(knee.x * 1280, 6);
    expect(mirrored.x).toBeCloseTo((1 - knee.x) * 1280, 6);
    expect(mirrored.y).toBeCloseTo(knee.y * 720, 6);
    expect(plain.radius).toBeGreaterThan(40);
  });
  it("엉덩관절 굽힘은 엉덩이, 앞모습 지표는 골반 중심", () => {
    expect(arcAnchor(lms, "hip_flexion", "right", 1280, 720, false)!.x).toBeCloseTo(lms[24]!.x * 1280, 6);
    expect(arcAnchor(lms, "pelvis_shift", null, 1280, 720, false)!.x).toBeCloseTo(((lms[23]!.x + lms[24]!.x) / 2) * 1280, 6);
  });
  it("관절이 없으면 그리지 않는다", () => {
    expect(arcAnchor([], "knee_flexion", "left", 1280, 720, true)).toBeNull();
  });
  it("반원 각도: 왼쪽에서 위를 지나 오른쪽", () => {
    expect(fractionToAngle(0)).toBeCloseTo(Math.PI, 9);
    expect(fractionToAngle(0.5)).toBeCloseTo(1.5 * Math.PI, 9);
    expect(fractionToAngle(2)).toBeCloseTo(2 * Math.PI, 9);
  });
});

describe("missingMessage", () => {
  it("가려진 부위 하나를 말한다", () => {
    expect(missingMessage(["hip", "knee"])).toBe("무릎이 보이지 않아요");
    expect(missingMessage(["shoulder"])).toBe("어깨가 보이지 않아요");
    expect(missingMessage([])).toBeNull();
  });
});
