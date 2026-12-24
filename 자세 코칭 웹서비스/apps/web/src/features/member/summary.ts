// 운동 결과와 추이의 계산·문장(DESIGN 7.4, 7.5). 종합 점수는 만들지 않는다.
import type { SessionDetail, TrendPoint } from "../../api/client";
import type { ExerciseDefinition } from "../../engine/definition";

export type RepResult = "full" | "partial" | "unmeasured";
export type Quality = "good" | "fair" | "low";

export interface ExerciseSummary {
  exerciseId: string;
  name: string;
  unit: "deg" | "ratio";
  /** 센 반복(완전 + 부분) */
  counted: number;
  full: number;
  partial: number;
  unmeasured: number;
  sets: { target: number | null; reps: { seq: number; result: RepResult; peak: number | null }[] }[];
  /** 자주 나온 안내(많은 순) */
  cues: { id: string; text: string; count: number }[];
  quality: Quality;
}

const QUALITY_TEXT: Record<Quality, string> = { good: "좋음", fair: "보통", low: "낮음" };

/**
 * 측정 품질: 측정 못 한 반복의 비율과 반복 품질 평균으로 나눈다.
 * 좋음: 측정 못 함 0회, 평균 0.8 이상 · 보통: 측정 못 함 20% 이하, 평균 0.6 이상 · 그 밖은 낮음
 */
export function qualityOf(reps: readonly { result: RepResult; quality: number | null }[]): Quality {
  if (reps.length === 0) return "low";
  const unmeasured = reps.filter((r) => r.result === "unmeasured").length;
  const qs = reps.filter((r) => r.result !== "unmeasured" && r.quality !== null).map((r) => r.quality as number);
  const mean = qs.length ? qs.reduce((a, b) => a + b, 0) / qs.length : 0;
  if (unmeasured === 0 && mean >= 0.8) return "good";
  if (unmeasured / reps.length <= 0.2 && mean >= 0.6) return "fair";
  return "low";
}

export function summarize(detail: SessionDetail, defs: ReadonlyMap<string, ExerciseDefinition>): ExerciseSummary[] {
  const byExercise = new Map<string, ExerciseSummary & { all: { result: RepResult; quality: number | null }[] }>();
  for (const set of detail.sets) {
    const def = defs.get(set.exercise_id);
    let s = byExercise.get(set.exercise_id);
    if (!s) {
      s = {
        exerciseId: set.exercise_id,
        name: def?.name ?? set.exercise_id,
        unit: def?.rep.unit ?? "deg",
        counted: 0,
        full: 0,
        partial: 0,
        unmeasured: 0,
        sets: [],
        cues: [],
        quality: "low",
        all: [],
      };
      byExercise.set(set.exercise_id, s);
    }
    // 연결이 끊겼다 이어지며 빈 세트가 생길 수 있다. 반복이 없는 세트는 보여주지 않는다.
    if (set.reps.length === 0) continue;
    s.sets.push({ target: set.target, reps: set.reps.map((r) => ({ seq: r.seq, result: r.result, peak: r.peak })) });
    for (const r of set.reps) {
      s[r.result] += 1;
      s.all.push({ result: r.result, quality: r.quality });
      for (const c of r.cues) {
        const found = s.cues.find((x) => x.id === c);
        if (found) found.count += 1;
        else s.cues.push({ id: c, text: def?.rules.find((x) => x.id === c)?.cue ?? c, count: 1 });
      }
    }
  }
  return [...byExercise.values()].map(({ all, ...s }) => ({
    ...s,
    counted: s.full + s.partial,
    cues: [...s.cues].sort((a, b) => b.count - a.count),
    quality: qualityOf(all),
  }));
}

/** 화면에 보일 추정값: 각도는 5° 단위, 이동 비율은 0.05 단위(SPEC 7.6) */
export function formatPeak(v: number | null, unit: "deg" | "ratio"): string {
  if (v === null) return "측정 못 함";
  if (unit === "deg") return `약 ${Math.round(v / 5) * 5}°`;
  return `다리 길이의 약 ${Math.round((v * 100) / 5) * 5}%`;
}

export function headline(s: ExerciseSummary): string {
  return `${s.name} ${s.counted}회를 마쳤어요`;
}

export function reachLine(s: ExerciseSummary): string {
  return `목표 범위까지 간 반복은 ${s.full}회예요`;
}

export function qualityLine(s: ExerciseSummary): string {
  const base = `측정 품질 ${QUALITY_TEXT[s.quality]}`;
  if (s.unmeasured === 0) return `${base}.`;
  return `${base}. ${s.unmeasured}회는 몸이 가려지거나 화면을 벗어나 세지 못했어요.`;
}

export function cueLine(c: { text: string; count: number }): string {
  return `“${c.text}” ${c.count}번 안내했어요`;
}

/** 추이 문구는 네 가지만 쓴다(DESIGN 7.5) */
export const CHANGE_TEXT: Record<TrendPoint["change"], string> = {
  up: "늘었어요",
  down: "줄었어요",
  similar: "비슷해요",
  not_comparable: "아직 비교하기 어려워요",
};

export const STOP_TEXT = {
  tired: "힘들어요",
  pain: "아파요",
  other: "다른 일이 생겼어요",
} as const;
