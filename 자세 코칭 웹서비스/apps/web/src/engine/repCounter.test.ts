import { describe, expect, it } from "vitest";
import { RepCounter, type CounterConfig, type CounterEvent } from "./repCounter";

const CFG: CounterConfig = {
  start: 15,
  hysteresis: 8,
  minDurationS: 0.8,
  maxDurationS: 10,
  maxGapS: 0.5,
  readyHoldS: 1,
};

/** d(t)를 fps로 샘플링해 넣는다. null을 돌려주면 그 프레임은 가려진 것 */
function run(
  d: (tS: number) => number | null,
  totalS: number,
  fps = 30,
  cfg: CounterConfig = CFG,
): { events: CounterEvent[]; counter: RepCounter } {
  const c = new RepCounter(cfg);
  const events: CounterEvent[] = [];
  for (let i = 0; i <= Math.round(totalS * fps); i++) {
    const tS = i / fps;
    const v = d(tS);
    events.push(...c.push({ tMs: tS * 1000, d: v, missing: v === null ? ["knee"] : [] }));
  }
  return { events, counter: c };
}

/** s초부터 dur초 동안 peak까지 올라갔다 내려오는 반복 */
const bump = (s: number, dur: number, peak: number) => (tS: number) =>
  tS >= s && tS <= s + dur ? peak * 0.5 * (1 - Math.cos((2 * Math.PI * (tS - s)) / dur)) : 0;

const reps = (ev: CounterEvent[]) => ev.filter((e) => e.type === "rep");

describe("RepCounter (SPEC 7.3)", () => {
  it("한 번 내려갔다 올라오면 반복 1회, 최대 이동량과 시간을 기록", () => {
    const { events, counter } = run(bump(1, 2, 80), 4);
    const r = reps(events);
    expect(r).toHaveLength(1);
    const rep = r[0]!;
    if (rep.type !== "rep") throw new Error();
    expect(rep.peak).toBeCloseTo(80, 0);
    // 시작값(15)을 넘은 시점부터 다시 내려온 시점까지
    expect(rep.durationMs).toBeGreaterThan(1300);
    expect(rep.durationMs).toBeLessThan(1700);
    expect(rep.quality).toBe(1);
    expect(counter.state).toBe("ready");
  });

  it("이력 구간: 시작값+이력 구간을 넘지 않으면 반복이 시작되지 않는다", () => {
    const { events, counter } = run(bump(1, 2, 22), 4);
    expect(events).toEqual([]);
    expect(counter.state).toBe("ready");
  });

  it("0.3초의 떨림은 무시", () => {
    const { events } = run(bump(1, 0.3, 40), 3);
    expect(reps(events)).toHaveLength(0);
    expect(events).toHaveLength(1);
    expect(events[0]).toMatchObject({ type: "ignored", reason: "too_short" });
  });

  it("1초 동안 가리면 측정 못 함, 횟수에 넣지 않음", () => {
    const base = bump(1, 3, 80);
    const { events } = run((t) => (t > 1.8 && t < 2.8 ? null : base(t)), 6);
    expect(reps(events)).toHaveLength(0);
    const invalid = events.find((e) => e.type === "invalid");
    expect(invalid).toMatchObject({ reason: "occluded", missing: ["knee"] });
    const un = events.find((e) => e.type === "unmeasured");
    expect(un).toMatchObject({ reason: "occluded", missing: ["knee"] });
    // 준비 자세 1초 유지 뒤에 끝난다
    if (un?.type !== "unmeasured") throw new Error();
    // 다시 시작값 아래로 내려온 시각(약 3.57초) + 1초
    expect(un.endMs).toBeGreaterThan(4500);
  });

  it("프레임이 아예 오지 않아도 0.5초를 넘으면 측정 못 함", () => {
    const base = bump(1, 3, 80);
    const c = new RepCounter(CFG);
    const ev: CounterEvent[] = [];
    for (let i = 0; i <= 180; i++) {
      const t = i / 30;
      if (t > 1.8 && t < 2.6) continue; // 프레임 없음
      ev.push(...c.push({ tMs: t * 1000, d: base(t) }));
    }
    expect(ev.some((e) => e.type === "invalid" && e.reason === "occluded")).toBe(true);
    expect(reps(ev)).toHaveLength(0);
  });

  it("짧은 가림(0.5초 이하)은 반복을 그대로 세고 품질에 반영", () => {
    const base = bump(1, 3, 80);
    const { events } = run((t) => (t > 2 && t < 2.3 ? null : base(t)), 5);
    const r = reps(events);
    expect(r).toHaveLength(1);
    if (r[0]?.type !== "rep") throw new Error();
    expect(r[0].quality).toBeLessThan(1);
    expect(r[0].quality).toBeGreaterThan(0.8);
  });

  it("10초를 넘으면 측정 못 함(시간 초과)", () => {
    const { events } = run((t) => (t > 1 && t < 13 ? 60 : 0), 15);
    expect(events.find((e) => e.type === "invalid")).toMatchObject({ reason: "timeout" });
    expect(events.find((e) => e.type === "unmeasured")).toMatchObject({ reason: "timeout" });
    expect(reps(events)).toHaveLength(0);
  });

  it("무효 상태에서는 준비 자세를 1초 유지해야 돌아간다", () => {
    const c = new RepCounter(CFG);
    let t = 0;
    const push = (d: number | null, durS: number) => {
      const out: CounterEvent[] = [];
      for (const end = t + durS; t < end - 1e-9; t += 1 / 30) out.push(...c.push({ tMs: t * 1000, d }));
      return out;
    };
    push(0, 0.5);
    push(60, 0.5);
    push(null, 0.8); // 무효
    expect(c.state).toBe("invalid");
    push(0, 0.5);
    push(30, 0.2); // 준비 자세가 끊김
    push(null, 0.2); // 가림도 끊김
    push(0, 0.6);
    expect(c.state).toBe("invalid");
    const ev = push(0, 0.6);
    expect(c.state).toBe("ready");
    expect(ev.filter((e) => e.type === "unmeasured")).toHaveLength(1);
  });

  it("준비 자세에서 가려지는 것은 문제가 아니다", () => {
    const { events, counter } = run((t) => (t > 1 && t < 3 ? null : 0), 4);
    expect(events).toEqual([]);
    expect(counter.state).toBe("ready");
  });

  it("세트를 끝낼 때 진행 중인 반복은 측정 못 함으로 정리", () => {
    const { counter } = run((t) => (t > 1 ? 60 : 0), 2);
    expect(counter.state).toBe("moving");
    expect(counter.finish(2500)).toEqual([
      expect.objectContaining({ type: "unmeasured", reason: "incomplete", endMs: 2500 }),
    ]);
    expect(counter.state).toBe("ready");
    expect(counter.finish(2600)).toEqual([]);
  });

  it("무효 상태에서 끝내면 원래 이유로 정리", () => {
    const { counter } = run((t) => (t > 1 && t < 1.5 ? 60 : t >= 1.5 ? null : 0), 3);
    expect(counter.state).toBe("invalid");
    expect(counter.finish(3000)[0]).toMatchObject({ type: "unmeasured", reason: "occluded" });
  });

  it.each([15, 24, 30])("같은 동작을 초당 %i프레임으로 넣어도 같은 횟수와 시간", (fps) => {
    const motion = (t: number) =>
      bump(1, 2, 80)(t) + bump(4, 1.5, 50)(t) + bump(6, 0.5, 70)(t) + bump(7.5, 3, 90)(t);
    const { events } = run(motion, 12, fps);
    const r = reps(events);
    expect(r).toHaveLength(3); // 0.5초짜리는 무시
    expect(events.filter((e) => e.type === "ignored")).toHaveLength(1);
    // 시작·끝 시각을 보간하므로 프레임 간격(최대 67ms)보다 오차가 작다
    if (r[1]?.type !== "rep") throw new Error();
    // bump(4, 1.5, 50)이 시작값 15를 넘는 시간
    const below = (Math.acos(1 - 2 * (15 / 50)) / Math.PI) * 1500;
    expect(Math.abs(r[1].durationMs - (1500 - below))).toBeLessThan(25);
  });

  it("방향을 미리 반영한 이동량만 다루므로 감소 방향 운동도 같은 방식으로 센다", () => {
    // 앉았다 일어서기: 각도 θ는 90°→5°로 줄고, 이동량 d=θ0-θ는 늘어난다
    const theta = (t: number) => 90 - bump(1, 2, 85)(t);
    const { events } = run((t) => 90 - theta(t), 4);
    expect(reps(events)).toHaveLength(1);
  });
});
