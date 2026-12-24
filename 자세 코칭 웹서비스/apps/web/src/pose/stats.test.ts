import { describe, expect, it } from "vitest";
import { BusyGate, RecentValues, RollingRate } from "./stats";

describe("RollingRate", () => {
  it("초당 30회", () => {
    const r = new RollingRate(2000);
    for (let i = 0; i <= 90; i++) r.push((i * 1000) / 30);
    expect(r.rate(3000)).toBeCloseTo(30, 0);
  });
  it("오래된 값은 버린다", () => {
    const r = new RollingRate(1000);
    for (let i = 0; i < 10; i++) r.push(i * 100);
    expect(r.rate(5000)).toBe(0);
  });
  it("값이 하나뿐이면 0", () => {
    const r = new RollingRate();
    r.push(0);
    expect(r.rate(10)).toBe(0);
  });
});

describe("RecentValues", () => {
  it("p50과 p95", () => {
    const v = new RecentValues();
    for (let i = 1; i <= 100; i++) v.push(i);
    expect(v.percentile(50)).toBe(50);
    expect(v.percentile(95)).toBe(95);
    expect(v.percentile(0)).toBe(1);
    expect(v.count).toBe(100);
  });
  it("용량을 넘으면 오래된 값부터 버린다", () => {
    const v = new RecentValues(3);
    [100, 1, 2, 3].forEach((x) => v.push(x));
    expect(v.percentile(100)).toBe(3);
  });
  it("값이 없으면 null", () => {
    expect(new RecentValues().percentile(50)).toBeNull();
  });
});

describe("BusyGate: 처리 중에는 프레임을 보내지 않는다", () => {
  it("처리 중 들어온 프레임은 버리고 센다", () => {
    const g = new BusyGate();
    expect(g.tryAcquire()).toBe(true);
    expect(g.isBusy).toBe(true);
    expect(g.tryAcquire()).toBe(false);
    expect(g.tryAcquire()).toBe(false);
    g.release();
    expect(g.tryAcquire()).toBe(true);
    expect({ sent: g.sent, dropped: g.dropped }).toEqual({ sent: 2, dropped: 2 });
  });
});
