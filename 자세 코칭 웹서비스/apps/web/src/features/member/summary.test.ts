import { describe, expect, it } from "vitest";
import type { SessionDetail } from "../../api/client";
import { EXERCISES } from "../../exercises";
import { estimateMinutes, loadPlan, savePlan, todayItems, weekdayIndex, clamp, type WorkoutPlan } from "./plan";
import { cueLine, formatPeak, headline, qualityLine, qualityOf, reachLine, summarize } from "./summary";

const r = (seq: number, result: "full" | "partial" | "unmeasured", peak: number | null, cues: string[] = [], quality: number | null = 0.9) => ({
  seq,
  result,
  started_at_ms: seq * 3000,
  duration_ms: 2500,
  peak,
  quality: result === "unmeasured" ? null : quality,
  cues,
});

const detail: SessionDetail = {
  id: "s1",
  status: "completed",
  stop_reason: null,
  started_at: "2026-12-24T01:00:00Z",
  ended_at: "2026-12-24T01:10:00Z",
  engine_version: "0.1.0",
  sets: [
    { id: "a", exercise_id: "squat", exercise_version: 1, target: 80, reps: [r(1, "full", 82, ["trunk_lean"]), r(2, "partial", 60, ["depth_short", "trunk_lean"]), r(3, "unmeasured", null)] },
    { id: "b", exercise_id: "squat", exercise_version: 1, target: 80, reps: [] },
    { id: "c", exercise_id: "squat", exercise_version: 1, target: 72, reps: [r(1, "full", 84, ["trunk_lean"])] },
  ],
};

describe("운동 결과 요약", () => {
  it("운동별로 센 반복, 목표 도달, 측정 못 함, 자주 나온 안내를 모은다", () => {
    const [s] = summarize(detail, EXERCISES);
    expect(s).toMatchObject({ exerciseId: "squat", name: "스쿼트", counted: 3, full: 2, partial: 1, unmeasured: 1 });
    expect(s?.sets).toHaveLength(2); // 빈 세트는 뺀다
    expect(s?.cues).toEqual([
      { id: "trunk_lean", text: "가슴을 조금 더 들어 주세요", count: 3 },
      { id: "depth_short", text: "가능하면 조금만 더 내려가 볼게요", count: 1 },
    ]);
    expect(s && headline(s)).toBe("스쿼트 3회를 마쳤어요");
    expect(s && reachLine(s)).toBe("목표 범위까지 간 반복은 2회예요");
    // 4회 중 1회 측정 못 함(25%) → 20%를 넘어 낮음
    expect(s && qualityLine(s)).toBe("측정 품질 낮음. 1회는 몸이 가려지거나 화면을 벗어나 세지 못했어요.");
    expect(cueLine({ text: "가슴을 조금 더 들어 주세요", count: 6 })).toBe("“가슴을 조금 더 들어 주세요” 6번 안내했어요");
  });

  it("측정 품질은 측정 못 함 비율과 품질 평균으로 정한다", () => {
    expect(qualityOf([{ result: "full", quality: 0.9 }])).toBe("good");
    expect(qualityOf([{ result: "full", quality: 0.7 }])).toBe("fair");
    expect(qualityOf([{ result: "full", quality: 0.9 }, { result: "unmeasured", quality: null }])).toBe("low"); // 50%
    expect(qualityOf([])).toBe("low");
    expect(qualityOf([{ result: "full", quality: 0.5 }])).toBe("low");
  });

  it("각도는 5° 단위, 이동 비율은 5% 단위의 추정값으로 보인다", () => {
    expect(formatPeak(82.4, "deg")).toBe("약 80°");
    expect(formatPeak(83, "deg")).toBe("약 85°");
    expect(formatPeak(0.31, "ratio")).toBe("다리 길이의 약 30%");
    expect(formatPeak(null, "deg")).toBe("측정 못 함");
  });
});

describe("오늘의 운동 계획", () => {
  it("요일은 월요일이 0이다", () => {
    expect(weekdayIndex(new Date(2026, 11, 21))).toBe(0); // 월
    expect(weekdayIndex(new Date(2026, 11, 27))).toBe(6); // 일
  });

  it("운동 구성에서 오늘 요일의 운동만 고른다", () => {
    const program = {
      version: 1,
      created_at: "2026-12-01T00:00:00Z",
      note: null,
      items: [
        { exercise_id: "squat", sets: 2, reps: 10, weekdays: [0, 2] },
        { exercise_id: "side_lunge", sets: 2, reps: 8, weekdays: [3] },
      ],
    };
    expect(todayItems(program, new Date(2026, 11, 23))).toEqual([{ exerciseId: "squat", sets: 2, reps: 10 }]); // 수
    expect(todayItems(program, new Date(2026, 11, 26))).toEqual([]); // 토
    expect(todayItems(null, new Date())).toEqual([]);
  });

  it("걸리는 시간을 어림한다", () => {
    expect(estimateMinutes([{ exerciseId: "squat", sets: 2, reps: 10 }])).toBe(3); // 60 + 60 + 60초
    expect(estimateMinutes([])).toBe(1);
  });

  it("세트와 횟수는 허용 범위로 맞춘다", () => {
    expect(clamp(0, [1, 10])).toBe(1);
    expect(clamp(99, [1, 50])).toBe(50);
    expect(clamp(Number.NaN, [1, 10])).toBe(1);
  });

  it("계획을 저장하고 읽는다. 잘못된 값은 버린다", () => {
    const store = new Map<string, string>();
    const s = { getItem: (k: string) => store.get(k) ?? null, setItem: (k: string, v: string) => void store.set(k, v) };
    const plan: WorkoutPlan = { items: [{ exerciseId: "squat", sets: 1, reps: 5 }], source: "self", restS: 60, voice: { voice: true, effects: true, rate: 1 }, skeleton: false };
    savePlan(plan, s);
    expect(loadPlan(s)).toEqual(plan);
    store.set("lbc.plan.v1", "{bad");
    expect(loadPlan(s)).toBeNull();
  });
});

describe("준비물 문장", () => {
  it("받침에 맞는 조사를 붙인다", async () => {
    const { subjectParticle, needs } = await import("./plan");
    expect(subjectParticle("의자")).toBe("가");
    expect(subjectParticle("벽")).toBe("이");
    expect(needs([{ exerciseId: "sit_to_stand", sets: 1, reps: 1 }])).toBe(", 고정된 의자가 필요해요");
    expect(needs([{ exerciseId: "squat", sets: 1, reps: 1 }])).toBe("");
  });
});
