import { describe, expect, it } from "vitest";
import { angleFromVerticalDeg, distance, flexionDeg, lineTiltDeg, midpoint, toPixels } from "./geometry";
import { sidePosePx, type Px } from "./testing/poses";

const norm = (p: Px, w: number, h: number) => ({ x: p.x / w, y: p.y / h });

describe("flexionDeg", () => {
  it("곧게 펴면 0°, 직각이면 90°", () => {
    expect(flexionDeg({ x: 0, y: 0 }, { x: 0, y: 1 }, { x: 0, y: 2 })).toBeCloseTo(0, 9);
    expect(flexionDeg({ x: 0, y: 0 }, { x: 0, y: 1 }, { x: 1, y: 1 })).toBeCloseTo(90, 9);
    expect(flexionDeg({ x: 0, y: 0 }, { x: 0, y: 1 }, { x: 0, y: 0 })).toBeCloseTo(180, 9);
  });

  it("길이가 0인 뼈는 계산하지 않는다", () => {
    expect(flexionDeg({ x: 1, y: 1 }, { x: 1, y: 1 }, { x: 0, y: 2 })).toBeNull();
    expect(flexionDeg({ x: 0, y: 0 }, { x: 1, y: 1 }, { x: 1, y: 1 })).toBeNull();
  });

  it("막대 인형의 무릎 굽힘을 그대로 돌려준다", () => {
    for (const deg of [0, 30, 82.4, 120]) {
      const p = sidePosePx({ kneeFlexionDeg: deg });
      expect(flexionDeg(p.hip, p.knee, p.ankle)).toBeCloseTo(deg, 6);
    }
  });
});

describe("화면비 보정 (SPEC 7.2)", () => {
  // 같은 사람을 16:9(1280×720)와 4:3(640×480) 영상에 찍은 경우
  const pose169 = sidePosePx({ kneeFlexionDeg: 75, anklePx: { x: 640, y: 650 }, heightPx: 600 });
  const pose43 = sidePosePx({ kneeFlexionDeg: 75, anklePx: { x: 320, y: 440 }, heightPx: 400 });

  it("16:9와 4:3에서 같은 자세는 같은 각도", () => {
    const a = (p: typeof pose169, w: number, h: number) =>
      flexionDeg(
        toPixels(norm(p.hip, w, h), w, h),
        toPixels(norm(p.knee, w, h), w, h),
        toPixels(norm(p.ankle, w, h), w, h),
      );
    const wide = a(pose169, 1280, 720);
    const classic = a(pose43, 640, 480);
    expect(wide).toBeCloseTo(75, 6);
    expect(classic).toBeCloseTo(75, 6);
  });

  it("보정하지 않으면 각도가 달라진다 (보정이 필요한 이유)", () => {
    const n = (p: Px) => norm(p, 1280, 720);
    const raw = flexionDeg(n(pose169.hip), n(pose169.knee), n(pose169.ankle));
    expect(Math.abs((raw ?? 0) - 75)).toBeGreaterThan(5);
  });
});

describe("기울기와 보조 함수", () => {
  it("화면 수직선 기준 상체 숙임", () => {
    expect(angleFromVerticalDeg({ x: 0, y: 10 }, { x: 0, y: 0 })).toBeCloseTo(0, 9);
    expect(angleFromVerticalDeg({ x: 0, y: 10 }, { x: 10, y: 0 })).toBeCloseTo(45, 9);
    expect(angleFromVerticalDeg({ x: 0, y: 0 }, { x: 0, y: 0 })).toBeNull();
  });

  it("수평선 기준 기울기는 방향과 무관하게 0~90°", () => {
    expect(lineTiltDeg({ x: 0, y: 0 }, { x: 10, y: 0 })).toBeCloseTo(0, 9);
    expect(lineTiltDeg({ x: 10, y: 0 }, { x: 0, y: 0 })).toBeCloseTo(0, 9);
    expect(lineTiltDeg({ x: 0, y: 0 }, { x: 10, y: -10 })).toBeCloseTo(45, 9);
    expect(lineTiltDeg({ x: 0, y: 0 }, { x: 0, y: 0 })).toBeNull();
  });

  it("중점과 거리", () => {
    expect(midpoint({ x: 0, y: 0 }, { x: 2, y: 4 })).toEqual({ x: 1, y: 2 });
    expect(distance({ x: 0, y: 0 }, { x: 3, y: 4 })).toBe(5);
  });
});
