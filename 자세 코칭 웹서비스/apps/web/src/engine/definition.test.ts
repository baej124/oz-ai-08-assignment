import { describe, expect, it } from "vitest";
import { ExerciseDefinitionError, parseExerciseDefinition } from "./definition";

const squat = () => ({
  id: "squat",
  version: 1,
  name: "스쿼트",
  view: "side",
  reviewed: false,
  primary_signal: { metric: "knee_flexion", side: "nearest", direction: "increase" },
  rep: { start_deg: 15, hysteresis_deg: 8, min_duration_s: 0.8, max_duration_s: 10, full_tolerance_deg: 10 },
  quality: { min_visibility: 0.5, max_gap_s: 0.5, required: ["shoulder", "hip", "knee", "ankle"] },
  rules: [
    { id: "depth_short", when: "peak < target - 10", priority: 2, cue: "가능하면 조금만 더 내려가 볼게요" },
    {
      id: "trunk_lean",
      when: "trunk_forward_deg > baseline.trunk_forward_deg + 15",
      hold_s: 0.3,
      priority: 1,
      cue: "가슴을 조금 더 들어 주세요",
    },
  ],
  safety: { note: "무릎이나 허리가 아프면 바로 멈추세요" },
});

const sideLunge = () => ({
  ...squat(),
  id: "side_lunge",
  view: "front",
  primary_signal: { metric: "pelvis_shift", side: "moving", direction: "increase" },
  rep: {
    start_ratio: 0.06,
    hysteresis_ratio: 0.04,
    min_duration_s: 0.8,
    max_duration_s: 10,
    full_tolerance_ratio: 0.05,
    partial_min_ratio: 0.1,
    calibration_spread_ratio: 0.1,
  },
  rules: [{ id: "shift_short", when: "peak < target - 0.05", priority: 2, cue: "옆으로 조금 더 가 볼게요" }],
});

describe("parseExerciseDefinition", () => {
  it("각도 운동: SPEC 7.3·7.4의 고정값(부분 반복 20°, 기준 측정 차이 20°)을 채운다", () => {
    const d = parseExerciseDefinition(squat());
    expect(d.rep).toEqual({
      unit: "deg",
      start: 15,
      hysteresis: 8,
      minDurationS: 0.8,
      maxDurationS: 10,
      fullTolerance: 10,
      partialMin: 20,
      calibrationSpread: 20,
      readySpread: 10,
    });
    expect(d.rules.map((r) => [r.id, r.scope, r.holdS])).toEqual([
      ["depth_short", "rep", 0],
      ["trunk_lean", "frame", 0.3],
    ]);
    expect(d.reviewed).toBe(false);
  });

  it("프레임 규칙의 유지 시간 기본값은 0.3초 (SPEC 7.5)", () => {
    const raw = squat();
    delete (raw.rules[1] as { hold_s?: number }).hold_s;
    expect(parseExerciseDefinition(raw).rules[1]!.holdS).toBe(0.3);
  });

  it("옆 런지: 이동 비율 단위를 쓴다", () => {
    const d = parseExerciseDefinition(sideLunge());
    expect(d.rep.unit).toBe("ratio");
    expect(d.rep.partialMin).toBe(0.1);
    expect(d.rep.readySpread).toBeCloseTo(0.05, 9);
  });

  it.each([
    ["허용되지 않은 규칙 식", (r: ReturnType<typeof squat>) => (r.rules[0]!.when = "eval('1') > 0")],
    ["알 수 없는 변수", (r: ReturnType<typeof squat>) => (r.rules[0]!.when = "depth > 1")],
    ["반복 규칙에 유지 시간", (r: ReturnType<typeof squat>) => Object.assign(r.rules[0]!, { hold_s: 1 })],
    ["규칙 ID 중복", (r: ReturnType<typeof squat>) => (r.rules[1]!.id = "depth_short")],
    ["알 수 없는 항목", (r: ReturnType<typeof squat>) => Object.assign(r, { auto_progression: true })],
    ["측정 오차보다 작은 여유", (r: ReturnType<typeof squat>) => (r.rep.full_tolerance_deg = 5)],
    ["필수 항목 누락", (r: ReturnType<typeof squat>) => delete (r as Partial<typeof r>).reviewed],
    ["각도 운동에 비율 키", (r: ReturnType<typeof squat>) => (r.rep = sideLunge().rep as never)],
    ["최대 시간 < 최소 시간", (r: ReturnType<typeof squat>) => (r.rep.max_duration_s = 0.5)],
  ])("잘못된 정의는 불러올 때 오류: %s", (_name, mutate) => {
    const raw = squat();
    mutate(raw);
    expect(() => parseExerciseDefinition(raw)).toThrow(ExerciseDefinitionError);
  });

  it("옆 런지에 각도 키를 쓰면 오류", () => {
    const raw = { ...sideLunge(), rep: squat().rep };
    expect(() => parseExerciseDefinition(raw)).toThrow(/pelvis_shift/);
  });

  it("오류 메시지에 운동 ID와 규칙 ID를 적는다", () => {
    const raw = squat();
    raw.rules[0]!.when = "peak >";
    expect(() => parseExerciseDefinition(raw)).toThrow(/squat.*depth_short/);
  });

  it("객체가 아니면 오류", () => {
    expect(() => parseExerciseDefinition("id: squat")).toThrow(ExerciseDefinitionError);
  });
});
