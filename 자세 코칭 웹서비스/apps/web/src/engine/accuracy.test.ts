// SPEC 3.2 사전 시험을 엔진 코드로 다시 확인한다. 실제 사람의 영상이 아니라 합성 신호다.
// 임계값은 스쿼트 정의(SPEC 4장)를 그대로 쓰고, 이 결과를 보고 조정하지 않는다(PLAN 2장).
import { describe, expect, it } from "vitest";
import { classifyRep, median } from "./calibration";
import { OneEuroFilter } from "./oneEuro";
import { RepCounter } from "./repCounter";
import { loadDefinition } from "./testing/definitions";
import { CONDITIONS, makeSyntheticSet, type Condition, type SyntheticSet } from "./testing/synthetic";

const SETS = 300;
const squat = loadDefinition("squat");

/** 신호 → 필터 → 준비 자세 기준 → 횟수 판정. 완전·부분 반복을 센다. */
function countReps(set: SyntheticSet): number {
  const filter = new OneEuroFilter();
  const filtered = set.samples.map((s) => ({ tMs: s.tMs, v: filter.filter(s.deg, s.tMs / 1000) }));
  // 처음 1.5초(준비 자세)의 중앙값을 θ0로 쓴다.
  const theta0 = median(filtered.filter((s) => s.tMs < 1500).map((s) => s.v));
  const target = 0.9 * set.depth;
  const counter = new RepCounter({
    start: squat.rep.start,
    hysteresis: squat.rep.hysteresis,
    minDurationS: squat.rep.minDurationS,
    maxDurationS: squat.rep.maxDurationS,
    maxGapS: squat.quality.maxGapS,
    readyHoldS: 1,
  });
  let n = 0;
  const events = [...filtered.flatMap((s) => counter.push({ tMs: s.tMs, d: s.v - theta0 })), ...counter.finish(1e9)];
  for (const ev of events) {
    if (ev.type === "rep" && classifyRep(ev.peak, target, squat.rep) !== "shallow") n++;
  }
  return n;
}

function exactRate(cond: Condition): { rate: number; meanAbsError: number } {
  let exact = 0;
  let absErr = 0;
  for (let seed = 1; seed <= SETS; seed++) {
    const set = makeSyntheticSet(seed, cond);
    const n = countReps(set);
    if (n === set.reps) exact++;
    absErr += Math.abs(n - set.reps);
  }
  return { rate: exact / SETS, meanAbsError: absErr / SETS };
}

describe("합성 신호 횟수 정확도 (SPEC 3.2, 세트당 10회 × 300세트)", () => {
  const results = Object.values(CONDITIONS).map((c) => ({ c, ...exactRate(c) }));

  it("결과표", () => {
    const rows = results.map(
      ({ c, rate, meanAbsError }) =>
        `| ${c.name} | ${c.noiseDeg}° / ${c.dropRate * 100}% / ${c.spikeRate * 100}% | ${(rate * 100).toFixed(1)}% | ${meanAbsError.toFixed(3)}회 |`,
    );
    console.log(["| 조건 | 잡음/누락/튐 | 총횟수 정확 | 평균 오차 |", "|---|---|---|---|", ...rows].join("\n"));
    expect(results).toHaveLength(3);
  });

  it("보통 환경에서 정확한 총횟수 90% 이상", () => {
    const moderate = results.find((r) => r.c === CONDITIONS.moderate)!;
    expect(moderate.rate).toBeGreaterThanOrEqual(0.9);
  });

  it("잡음이 없으면 모두 맞힌다", () => {
    const clean = { name: "잡음 없음", noiseDeg: 0, dropRate: 0, spikeRate: 0 };
    expect(exactRate(clean).rate).toBe(1);
  });
});
