import { describe, expect, it } from "vitest";
import { adjustTarget, classifyRep, computeCalibration, ReadyHoldDetector } from "./calibration";

describe("classifyRep (SPEC 7.3)", () => {
  const cfg = { start: 15, fullTolerance: 10, partialMin: 20 };
  it("목표 − 10° 이상이면 완전한 반복", () => {
    expect(classifyRep(70, 80, cfg)).toBe("full");
    expect(classifyRep(95, 80, cfg)).toBe("full");
  });
  it("시작값 + 20° 초과, 목표 미달이면 부분 반복", () => {
    expect(classifyRep(60, 80, cfg)).toBe("partial");
    expect(classifyRep(35.1, 80, cfg)).toBe("partial");
  });
  it("그보다 얕으면 횟수에 넣지 않는다", () => {
    expect(classifyRep(35, 80, cfg)).toBe("shallow");
  });
});

describe("ReadyHoldDetector (SPEC 7.4 1단계)", () => {
  const make = () => new ReadyHoldDetector({ holdS: 2, maxSpread: 10, maxGapS: 0.5 });

  it("준비 자세를 2초 유지하면 기준 각도와 상체 기준을 중앙값으로 구한다", () => {
    const d = make();
    let res = null;
    for (let i = 0; i <= 60 && !res; i++) {
      res = d.push(i * 33.4, 10 + (i % 3), { trunk_forward_deg: 5 + (i % 2) });
    }
    expect(res).not.toBeNull();
    expect(res!.theta0).toBe(11);
    expect(res!.baseline.trunk_forward_deg).toBeGreaterThanOrEqual(5);
    expect(res!.baseline.trunk_forward_deg).toBeLessThanOrEqual(6);
    expect(res!.endMs - res!.startMs).toBeGreaterThanOrEqual(2000);
  });

  it("2초가 되기 전에는 결과가 없다", () => {
    const d = make();
    for (let i = 0; i < 59; i++) expect(d.push(i * 33.4, 10, {})).toBeNull();
  });

  it("흔들리면 다시 잰다", () => {
    const d = make();
    for (let i = 0; i < 90; i++) {
      // 1.5초마다 크게 움직인다
      expect(d.push(i * 33.4, i % 45 === 44 ? 40 : 10, {})).toBeNull();
    }
  });

  it("가려지거나 프레임이 끊기면 처음부터 다시 잰다", () => {
    const d = make();
    let t = 0;
    for (; t < 1500; t += 33) d.push(t, 10, {});
    d.push(t, null, {});
    t += 33;
    for (let n = 0; n < 50; n++, t += 33) expect(d.push(t, 10, {})).toBeNull();
    // 0.5초 넘게 프레임이 없음
    t += 700;
    for (let n = 0; n < 50; n++, t += 33) expect(d.push(t, 10, {})).toBeNull();
    let res = null;
    for (let n = 0; n < 20 && !res; n++, t += 33) res = d.push(t, 10, {});
    expect(res).not.toBeNull();
  });

  it("기준 변수 중 값이 없는 것은 기준에 넣지 않는다", () => {
    const d = make();
    let res = null;
    for (let i = 0; i <= 61 && !res; i++) res = d.push(i * 33.4, 10, i < 5 ? { pelvis_tilt_deg: 2 } : {});
    expect(res!.baseline).toEqual({ pelvis_tilt_deg: 2 });
  });
});

describe("computeCalibration (SPEC 7.4 2~4단계)", () => {
  it("3회 최대 이동량의 중앙값 × 0.9가 목표", () => {
    expect(computeCalibration([82, 90, 86], { maxSpread: 20 })).toEqual({
      ok: true,
      dCal: 86,
      target: 77.4,
    });
  });
  it("3회의 차이가 20°를 넘으면 다시 측정", () => {
    expect(computeCalibration([60, 90, 85], { maxSpread: 20 })).toEqual({ ok: false, spread: 30 });
  });
  it("3회가 아니면 받지 않는다", () => {
    expect(() => computeCalibration([80, 90], { maxSpread: 20 })).toThrow();
  });
});

describe("adjustTarget: 시스템이 목표를 자동으로 올리지 않는다", () => {
  it("낮추는 것은 바로 반영", () => {
    expect(adjustTarget(80, 60, { confirmedIncrease: false, min: 23 })).toBe(60);
  });
  it("올리려면 회원이 직접 선택해야 한다", () => {
    expect(adjustTarget(80, 90, { confirmedIncrease: false, min: 23 })).toBe(80);
    expect(adjustTarget(80, 90, { confirmedIncrease: true, min: 23 })).toBe(90);
  });
  it("반복이 시작될 수 없을 만큼 낮추지는 않는다", () => {
    expect(adjustTarget(80, 5, { confirmedIncrease: false, min: 23 })).toBe(23);
  });
});
