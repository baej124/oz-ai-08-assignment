import { describe, expect, it } from "vitest";
import { ONE_EURO_DEFAULTS, OneEuroFilter } from "./oneEuro";
import { gaussian, makeRng } from "./testing/rng";

describe("OneEuroFilter", () => {
  it("SPEC 3.2의 값을 기본값으로 쓴다", () => {
    expect(ONE_EURO_DEFAULTS).toEqual({ minCutoff: 1.0, beta: 0.01, dCutoff: 1.0 });
  });

  it("첫 값은 그대로, 일정한 값은 그대로 유지", () => {
    const f = new OneEuroFilter();
    expect(f.filter(42, 0)).toBe(42);
    for (let i = 1; i < 30; i++) expect(f.filter(42, i / 30)).toBeCloseTo(42, 9);
  });

  it("잡음을 줄인다", () => {
    const rng = makeRng(7);
    const f = new OneEuroFilter();
    let rawSq = 0;
    let outSq = 0;
    for (let i = 0; i < 600; i++) {
      const raw = 50 + gaussian(rng, 6);
      const out = f.filter(raw, i / 30);
      if (i > 30) {
        rawSq += (raw - 50) ** 2;
        outSq += (out - 50) ** 2;
      }
    }
    expect(Math.sqrt(outSq)).toBeLessThan(Math.sqrt(rawSq) * 0.5);
  });

  it("같은 시각이나 과거 시각은 이전 값을 돌려준다", () => {
    const f = new OneEuroFilter();
    f.filter(10, 1);
    const v = f.filter(20, 1.1);
    expect(f.filter(99, 1.1)).toBe(v);
    expect(f.filter(99, 0.5)).toBe(v);
  });

  it("reset 뒤에는 새 값에서 다시 시작한다", () => {
    const f = new OneEuroFilter();
    f.filter(10, 0);
    f.filter(10, 0.1);
    f.reset();
    expect(f.filter(80, 0.2)).toBe(80);
  });

  it("빠른 움직임에서는 지연이 줄어든다 (beta)", () => {
    const slow = new OneEuroFilter({ minCutoff: 1, beta: 0, dCutoff: 1 });
    const fast = new OneEuroFilter({ minCutoff: 1, beta: 0.05, dCutoff: 1 });
    let s = 0;
    let q = 0;
    for (let i = 0; i <= 15; i++) {
      const x = i * 10; // 300°/s
      s = slow.filter(x, i / 30);
      q = fast.filter(x, i / 30);
    }
    expect(150 - q).toBeLessThan(150 - s);
  });
});
