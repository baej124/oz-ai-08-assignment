// 오늘의 운동(DESIGN 7.1): 코치가 정한 운동 구성에서 오늘 요일의 운동을 고르거나, 없으면 회원이 직접 고른다.
// 고른 계획은 운동 흐름(확인 → 카메라 → 운동) 동안 sessionStorage에 둔다.
import type { Program } from "../../api/client";
import { EXERCISES } from "../../exercises";
import type { VoiceSettings } from "../../voice/voiceCoach";

export interface PlanItem {
  exerciseId: string;
  sets: number;
  reps: number;
}

export interface WorkoutPlan {
  items: PlanItem[];
  source: "program" | "self";
  /** 세트 사이 쉬는 시간(초) */
  restS: number;
  voice: VoiceSettings;
  /** 뼈대 선 보기(DESIGN 7.3: 기본은 끔) */
  skeleton: boolean;
}

export const DEFAULT_REST_S = 60;
export const SELF_DEFAULT = { sets: 2, reps: 10 } as const;
export const LIMITS = { sets: [1, 10], reps: [1, 50] } as const;

/** 0=월 … 6=일(서버 운동 구성과 같음) */
export function weekdayIndex(d: Date): number {
  return (d.getDay() + 6) % 7;
}

export function todayItems(program: Program | null | undefined, today: Date): PlanItem[] {
  if (!program) return [];
  const w = weekdayIndex(today);
  return program.items
    .filter((i) => i.weekdays.includes(w))
    .map((i) => ({ exerciseId: i.exercise_id, sets: i.sets, reps: i.reps }));
}

export function clamp(v: number, [lo, hi]: readonly [number, number]): number {
  if (!Number.isFinite(v)) return lo;
  return Math.min(hi, Math.max(lo, Math.round(v)));
}

/**
 * 대략 걸리는 시간(분). 반복 한 번 3초, 운동마다 카메라 준비와 기준 측정 1분, 세트 사이 쉬는 시간.
 * 안내용 어림값이다.
 */
export function estimateMinutes(items: readonly PlanItem[], restS = DEFAULT_REST_S): number {
  let s = 0;
  for (const i of items) s += 60 + i.sets * i.reps * 3 + Math.max(0, i.sets - 1) * restS;
  return Math.max(1, Math.round(s / 60));
}

const KEY = "lbc.plan.v1";

export function savePlan(plan: WorkoutPlan, store: Pick<Storage, "setItem"> = sessionStorage): void {
  store.setItem(KEY, JSON.stringify(plan));
}

export function loadPlan(store: Pick<Storage, "getItem"> = sessionStorage): WorkoutPlan | null {
  try {
    const raw = store.getItem(KEY);
    if (!raw) return null;
    const p = JSON.parse(raw) as WorkoutPlan;
    if (!Array.isArray(p.items) || p.items.length === 0) return null;
    return p;
  } catch {
    return null;
  }
}

export function clearPlan(store: Pick<Storage, "removeItem"> = sessionStorage): void {
  store.removeItem(KEY);
}

/** 받침이 있으면 "이", 없으면 "가" */
export function subjectParticle(word: string): string {
  const code = word.charCodeAt(word.length - 1) - 0xac00;
  if (code < 0 || code > 11171) return "이(가)";
  return code % 28 === 0 ? "가" : "이";
}

export function needs(items: readonly PlanItem[]): string {
  const aids = [...new Set(items.map((i) => EXERCISES.get(i.exerciseId)?.aid).filter((a): a is string => !!a))];
  if (aids.length === 0) return "";
  const text = aids.join(", ");
  return `, ${text}${subjectParticle(text)} 필요해요`;
}

export interface Position {
  item: number;
  set: number;
}

/** 다음에 할 세트. 없으면 null(모두 끝남) */
export function nextPosition(plan: WorkoutPlan, at: Position): Position | null {
  const item = plan.items[at.item];
  if (item && at.set + 1 < item.sets) return { item: at.item, set: at.set + 1 };
  if (at.item + 1 < plan.items.length) return { item: at.item + 1, set: 0 };
  return null;
}
