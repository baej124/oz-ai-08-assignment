import { describe, expect, it } from "vitest";
import { loadDefinition } from "../../../engine/testing/definitions";
import type { NewOp } from "../../../offline/outbox";
import { ExerciseRecorder } from "./recorder";

class Sink {
  ops: NewOp[] = [];
  enqueue(op: NewOp) {
    this.ops.push(op);
  }
  kinds() {
    return this.ops.map((o) => o.kind);
  }
}

const rep = (seq: number, startMs: number, result: "full" | "partial" = "full") => ({
  type: "rep" as const,
  seq,
  result,
  peak: 88.123456,
  target: 80,
  startMs,
  endMs: startMs + 2500,
  durationMs: 2500.4,
  quality: 0.93,
  cues: ["trunk_lean"],
});

function setup() {
  const sink = new Sink();
  let n = 0;
  const r = new ExerciseRecorder("s1", loadDefinition("squat"), sink, () => `key-${++n}`);
  return { sink, r };
}

describe("ExerciseRecorder", () => {
  it("기준 측정이 끝나면 세트를 만들고, 그 전의 사건은 저장하지 않는다", () => {
    const { sink, r } = setup();
    r.handle([], 1000);
    r.handle([{ type: "rep_unmeasured", reason: "occluded", missing: ["knee"], startMs: 2000, endMs: 3000 }], 3000);
    expect(sink.ops).toEqual([]);
    expect(r.hasSet).toBe(false);

    r.handle([{ type: "calibrated", dCal: 90, target: 81, peaks: [88, 90, 92], tMs: 9000 }], 9000);
    expect(sink.kinds()).toEqual(["set"]);
    const set = sink.ops[0];
    expect(set?.kind === "set" && set.body).toEqual({
      exercise_id: "squat",
      exercise_version: 1,
      target: 81,
      calibration: { d_cal: 90, target: 81, peaks: [88, 90, 92] },
    });
  });

  it("반복은 세트 안의 번호, 운동 시작 기준 시각, 측정값만 보낸다", () => {
    const { sink, r } = setup();
    r.handle([], 1000);
    r.handle([{ type: "calibrated", dCal: 90, target: 81, peaks: [88, 90, 92], tMs: 9000 }], 9000);
    r.handle([rep(1, 10000)], 12500);
    r.handle([{ type: "rep_unmeasured", reason: "occluded", missing: ["knee"], startMs: 13000, endMs: 14200 }], 14200);
    r.handle([rep(2, 15000, "partial")], 17500);
    const reps = sink.ops.filter((o) => o.kind === "reps");
    expect(reps.map((o) => o.kind === "reps" && o.reps[0])).toEqual([
      { seq: 1, result: "full", started_at_ms: 9000, duration_ms: 2500, peak: 88.123, quality: 0.93, cues: ["trunk_lean"] },
      { seq: 2, result: "unmeasured", started_at_ms: 12000, duration_ms: 1200, peak: null, quality: null, cues: [] },
      { seq: 3, result: "partial", started_at_ms: 14000, duration_ms: 2500, peak: 88.123, quality: 0.93, cues: ["trunk_lean"] },
    ]);
    expect(reps.map((o) => o.kind === "reps" && o.key)).toEqual(["key-1", "key-2", "key-3"]);
    const setId = sink.ops[0]?.kind === "set" ? sink.ops[0].localSetId : null;
    expect(reps.every((o) => o.kind === "reps" && o.localSetId === setId)).toBe(true);
    expect(r.saved).toBe(3);
  });

  it("특징을 만들 수 있으면 반복에 8채널 특징을 붙이고, 측정 못 함에는 붙이지 않는다", () => {
    const sink = new Sink();
    const asked: [number, number][] = [];
    const enc = { schema: "feat-v1" as const, shape: [64, 8] as [64, 8], encoding: "f32-base64" as const, data: "AAAA" };
    const source = {
      featuresFor(startMs: number, endMs: number) {
        asked.push([startMs, endMs]);
        return startMs === 10000 ? enc : null;
      },
    };
    const r = new ExerciseRecorder("s1", loadDefinition("squat"), sink, () => "k", source);
    r.handle([{ type: "calibrated", dCal: 90, target: 81, peaks: [88, 90, 92], tMs: 9000 }], 9000);
    r.handle([rep(1, 10000)], 12500);
    r.handle([{ type: "rep_unmeasured", reason: "occluded", missing: ["knee"], startMs: 13000, endMs: 14200 }], 14200);
    r.handle([rep(2, 15000)], 17500);
    const reps = sink.ops.flatMap((o) => (o.kind === "reps" ? o.reps : []));
    expect(reps[0]?.features).toEqual(enc);
    expect(reps[1]).not.toHaveProperty("features");
    expect(reps[2]).not.toHaveProperty("features"); // 만들 수 없었음
    // 반복의 원래 시각(엔진 시각)으로 구간을 묻는다
    expect(asked).toEqual([
      [10000, 12500],
      [15000, 17500],
    ]);
  });

  it("다음 세트는 같은 기준 측정과 지금 목표로 새 세트를 만들고 번호를 1부터 센다", () => {
    const { sink, r } = setup();
    r.handle([{ type: "calibrated", dCal: 90, target: 81, peaks: [88, 90, 92], tMs: 9000 }], 9000);
    r.handle([rep(1, 10000)], 12500);
    r.nextSet(72.9);
    r.handle([rep(2, 20000)], 22500);
    const sets = sink.ops.filter((o) => o.kind === "set");
    expect(sets).toHaveLength(2);
    expect(sets[1]?.kind === "set" && sets[1].body.target).toBe(72.9);
    expect(sets[1]?.kind === "set" && sets[1].body.calibration).toEqual({ d_cal: 90, target: 81, peaks: [88, 90, 92] });
    const last = sink.ops.at(-1);
    expect(last?.kind === "reps" && last.reps[0]?.seq).toBe(1);
    expect(r.saved).toBe(1);
  });

  it("기준 측정 전에는 다음 세트를 만들지 않는다", () => {
    const { sink, r } = setup();
    r.nextSet(80);
    expect(sink.ops).toEqual([]);
  });
});
