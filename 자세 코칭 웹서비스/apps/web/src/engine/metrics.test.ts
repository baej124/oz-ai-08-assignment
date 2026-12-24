import { describe, expect, it } from "vitest";
import { chooseNearestSide, legLengthPx, measureFrame, type MeasureSpec } from "./metrics";
import { frontPosePx, sidePosePx, toFrame } from "./testing/poses";
import type { PoseFrame } from "./types";

const squatSpec: MeasureSpec = {
  view: "side",
  metric: "knee_flexion",
  side: "nearest",
  required: ["shoulder", "hip", "knee", "ankle"],
  minVisibility: 0.5,
};

describe("measureFrame: 옆모습", () => {
  it("가까운 쪽의 무릎 굽힘, 엉덩관절 굽힘, 상체 숙임", () => {
    const f = toFrame(0, sidePosePx({ kneeFlexionDeg: 80, trunkLeanDeg: 20 }));
    const m = measureFrame(f, squatSpec, { fixedSide: "left", legLengthPx: null });
    expect(m.ok).toBe(true);
    expect(m.side).toBe("left");
    expect(m.primary).toBeCloseTo(80, 6);
    expect(m.vars.knee_flexion_deg).toBeCloseTo(80, 6);
    expect(m.vars.trunk_forward_deg).toBeCloseTo(20, 6);
    // 엉덩관절 굽힘 = 허벅지가 앞으로 기운 40° + 상체 숙임 20°
    expect(m.vars.hip_flexion_deg).toBeCloseTo(60, 6);
    expect(m.missing).toEqual([]);
  });

  it("가까운 쪽을 정하지 않았으면 더 잘 보이는 쪽을 쓴다", () => {
    const f = toFrame(0, sidePosePx({ kneeFlexionDeg: 30 }), { near: "right" });
    expect(chooseNearestSide(f, squatSpec.required)).toBe("right");
    expect(measureFrame(f, squatSpec, { fixedSide: null, legLengthPx: null }).side).toBe("right");
  });

  it("필수 관절이 가려지면 ok=false와 가려진 부위", () => {
    const f = toFrame(0, sidePosePx({ kneeFlexionDeg: 30 }), { hidden: ["knee"] });
    const m = measureFrame(f, squatSpec, { fixedSide: "left", legLengthPx: null });
    expect(m.ok).toBe(false);
    expect(m.primary).toBeNull();
    expect(m.missing).toEqual(["knee"]);
  });

  it("화면 밖 좌표는 보이지 않는 것으로 본다", () => {
    const f = toFrame(0, sidePosePx({ kneeFlexionDeg: 30, anklePx: { x: 400, y: 800 } }));
    const m = measureFrame(f, squatSpec, { fixedSide: "left", legLengthPx: null });
    expect(m.ok).toBe(false);
    expect(m.missing).toContain("ankle");
  });

  it("사람이 없으면 모든 필수 관절이 빠짐", () => {
    const f: PoseFrame = { tMs: 0, width: 1280, height: 720, landmarks: null };
    expect(measureFrame(f, squatSpec, { fixedSide: "left", legLengthPx: null })).toMatchObject({
      ok: false,
      primary: null,
      side: null,
      missing: ["shoulder", "hip", "knee", "ankle"],
    });
    expect(chooseNearestSide(f, squatSpec.required)).toBeNull();
  });

  it("관절 수가 모자란 입력도 가려진 것으로 처리", () => {
    const f: PoseFrame = { tMs: 0, width: 1280, height: 720, landmarks: [{ x: 0.5, y: 0.5 }] };
    expect(measureFrame(f, squatSpec, { fixedSide: "left", legLengthPx: null }).ok).toBe(false);
  });

  it("왼쪽/오른쪽을 고정할 수 있다", () => {
    const f = toFrame(0, sidePosePx({ kneeFlexionDeg: 30 }), { near: "right" });
    const m = measureFrame(f, { ...squatSpec, side: "left" }, { fixedSide: null, legLengthPx: null });
    expect(m.side).toBe("left");
    expect(m.ok).toBe(true); // 먼 쪽도 0.7로 보임
  });

  it("움직이는 쪽: 두 다리 중 굽힘이 큰 쪽", () => {
    const left = sidePosePx({ kneeFlexionDeg: 10 });
    const right = sidePosePx({ kneeFlexionDeg: 70, thighRaiseDeg: 60 });
    const f = toFrame(0, { left, right });
    const spec: MeasureSpec = { ...squatSpec, metric: "hip_flexion", side: "moving", required: ["shoulder", "hip", "knee"] };
    const m = measureFrame(f, spec, { fixedSide: null, legLengthPx: null });
    expect(m.side).toBe("right");
    expect(m.primary).toBeCloseTo(m.vars.hip_flexion_deg!, 9);
    expect(m.primary!).toBeGreaterThan(50);
  });

  it("움직이는 쪽: 한쪽만 보이면 그쪽, 둘 다 안 보이면 덜 가려진 쪽의 빠진 부위", () => {
    const p = sidePosePx({ kneeFlexionDeg: 40 });
    const spec: MeasureSpec = { ...squatSpec, side: "moving" };
    const oneSide = toFrame(0, p, { farVisibility: 0.1 });
    expect(measureFrame(oneSide, spec, { fixedSide: null, legLengthPx: null }).side).toBe("left");
    const none = toFrame(0, p, { hidden: ["knee"] });
    const m = measureFrame(none, spec, { fixedSide: null, legLengthPx: null });
    expect(m.ok).toBe(false);
    expect(m.missing).toEqual(["knee"]);
  });
});

describe("measureFrame: 앞모습", () => {
  const spec: MeasureSpec = {
    view: "front",
    metric: "pelvis_shift",
    side: "moving",
    required: ["hip", "knee", "ankle"],
    minVisibility: 0.5,
  };

  it("다리 길이는 양쪽 엉덩이-발목 거리의 평균", () => {
    const f = toFrame(0, frontPosePx());
    expect(legLengthPx(f)).toBeCloseTo(Math.hypot(100, 280), 6);
    expect(legLengthPx({ ...f, landmarks: null })).toBeNull();
  });

  it("골반 위치는 다리 길이로 나눈 값, 이동하면 그만큼 바뀐다", () => {
    const leg = Math.hypot(100, 280);
    const a = measureFrame(toFrame(0, frontPosePx()), spec, { fixedSide: null, legLengthPx: leg });
    const b = measureFrame(toFrame(0, frontPosePx({ shiftPx: 120 })), spec, { fixedSide: null, legLengthPx: leg });
    expect(a.ok).toBe(true);
    expect(b.primary! - a.primary!).toBeCloseTo(120 / leg, 6);
  });

  it("다리 길이 기준이 없으면 그 프레임의 다리 길이를 쓴다", () => {
    const m = measureFrame(toFrame(0, frontPosePx()), spec, { fixedSide: null, legLengthPx: null });
    expect(m.primary).toBeCloseTo(640 / Math.hypot(100, 280), 6);
  });

  it("골반 기울기", () => {
    const m = measureFrame(toFrame(0, frontPosePx({ pelvisTiltDeg: 12 })), spec, { fixedSide: null, legLengthPx: null });
    expect(m.vars.pelvis_tilt_deg).toBeCloseTo(12, 6);
  });

  it("굽힌 쪽 무릎이 안쪽으로 모이면 양수", () => {
    const leg = Math.hypot(100, 280);
    const straight = measureFrame(toFrame(0, frontPosePx({ shiftPx: 100 })), spec, { fixedSide: null, legLengthPx: leg });
    const inward = measureFrame(toFrame(0, frontPosePx({ shiftPx: 100, kneeInwardPx: 40 })), spec, {
      fixedSide: null,
      legLengthPx: leg,
    });
    expect(straight.side).toBe("left"); // 화면 오른쪽 = 사람의 왼쪽
    expect(straight.vars.knee_inward_ratio).toBeCloseTo(0, 6);
    expect(inward.vars.knee_inward_ratio!).toBeGreaterThan(0.1);
  });

  it("앞모습은 양쪽 관절이 모두 필요", () => {
    const f = toFrame(0, frontPosePx(), { farVisibility: 0.1 });
    const m = measureFrame(f, spec, { fixedSide: null, legLengthPx: null });
    expect(m.ok).toBe(false);
    expect(m.missing).toEqual(["hip", "knee", "ankle"]);
  });

  it("앞모습의 상체 숙임은 양쪽 중심선으로 잰다", () => {
    const m = measureFrame(toFrame(0, frontPosePx()), { ...spec, required: ["shoulder", "hip", "knee", "ankle"] }, {
      fixedSide: null,
      legLengthPx: null,
    });
    expect(m.vars.trunk_forward_deg).toBeCloseTo(0, 6);
  });

  it("앞모습에서 골반 기울기를 횟수 신호로 쓸 수 있다", () => {
    const m = measureFrame(toFrame(0, frontPosePx({ pelvisTiltDeg: 9 })), { ...spec, metric: "pelvis_tilt" }, {
      fixedSide: null,
      legLengthPx: null,
    });
    expect(m.primary).toBeCloseTo(9, 6);
  });

  it("엉덩이와 발목 높이가 같은 비정형 자세에서도 오류 없이 무릎 방향은 비운다", () => {
    const px = frontPosePx({ shiftPx: 100 });
    px.left.ankle = { x: px.left.ankle.x, y: px.left.hip.y };
    const m = measureFrame(toFrame(0, px), spec, { fixedSide: null, legLengthPx: 300 });
    expect(m.vars.knee_inward_ratio).toBeUndefined();
  });
});
