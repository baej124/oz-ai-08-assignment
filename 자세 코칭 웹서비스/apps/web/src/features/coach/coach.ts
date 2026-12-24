// 코치 화면의 계산과 문장(DESIGN 7.6). 우선순위는 색이 아니라 순서와 문장으로 전한다.
import type { MemberRow, ProgramItemIO, ProgramVersion } from "../../api/client";
import { EXERCISES } from "../../exercises";

export const WEEKDAYS = ["월", "화", "수", "목", "금", "토", "일"] as const;
export const ITEMS_MAX = 6;
export const NOTE_MAX = 200;

type Quality = NonNullable<MemberRow["quality"]>;
const QUALITY_TEXT: Record<Quality, string> = { good: "좋음", fair: "보통", low: "낮음" };

export function qualityText(q: Quality | null | undefined): string {
  return q ? QUALITY_TEXT[q] : "기록 없음";
}

const DAY_MS = 86_400_000;
const KST = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" });

/** 한국 시간 날짜 차이(일). 같은 날이면 0 */
export function daysBetween(earlier: Date, later: Date): number {
  return Math.round((Date.parse(KST.format(later)) - Date.parse(KST.format(earlier))) / DAY_MS);
}

export function relativeDay(iso: string | null | undefined, now: Date): string {
  if (!iso) return "기록 없음";
  const d = daysBetween(new Date(iso), now);
  if (d <= 0) return "오늘";
  if (d === 1) return "어제";
  return `${d}일 전`;
}

export function dateText(iso: string): string {
  return new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", month: "long", day: "numeric", hour: "2-digit", minute: "2-digit" }).format(new Date(iso));
}

export function attentionText(a: MemberRow["attention"][number], now: Date): string {
  if (a.kind === "pain_stop") return `${relativeDay(a.at, now)} 운동 중 통증으로 중지`;
  return `${a.days ?? 0}일 동안 운동 기록 없음`;
}

export function exerciseName(id: string): string {
  return EXERCISES.get(id)?.name ?? id;
}

/** 안내 id를 운동 정의의 문장으로 */
export function cueText(exerciseId: string, cue: string): string {
  return EXERCISES.get(exerciseId)?.rules.find((r) => r.id === cue)?.cue ?? cue;
}

export function weekText(r: Pick<MemberRow, "week_done" | "week_planned">): string {
  if (r.week_planned === 0) return `${r.week_done}회 · 예정 없음`;
  return `${r.week_done} / ${r.week_planned}회`;
}

export type SortKey = "attention" | "recent" | "rate" | "name";
export const SORT_TEXT: Record<SortKey, string> = { attention: "확인 필요", recent: "최근 운동", rate: "수행률", name: "이름" };

const byName = (a: MemberRow, b: MemberRow) => a.name.localeCompare(b.name, "ko");
const time = (iso: string | null | undefined) => (iso ? Date.parse(iso) : -Infinity);

/** 확인 필요 순서: 통증 중지(최근 먼저) → 운동 기록 없음(오래된 순) → 나머지 */
function attentionRank(r: MemberRow): [number, number] {
  const pain = r.attention.find((a) => a.kind === "pain_stop");
  if (pain) return [0, -time(pain.at)];
  const inactive = r.attention.find((a) => a.kind === "inactive");
  if (inactive) return [1, -(inactive.days ?? 0)];
  return [2, 0];
}

/** 수행률(낮은 순). 예정이 없으면 맨 뒤 */
function rate(r: MemberRow): number {
  return r.week_planned === 0 ? Infinity : r.week_done / r.week_planned;
}

export function sortMembers(rows: readonly MemberRow[], key: SortKey): MemberRow[] {
  const out = [...rows];
  switch (key) {
    case "attention":
      return out.sort((a, b) => {
        const [ka, va] = attentionRank(a);
        const [kb, vb] = attentionRank(b);
        return ka - kb || va - vb || byName(a, b);
      });
    case "recent":
      return out.sort((a, b) => time(b.last_session_at) - time(a.last_session_at) || byName(a, b));
    case "rate":
      return out.sort((a, b) => {
        const ra = rate(a);
        const rb = rate(b);
        return ra === rb ? byName(a, b) : ra < rb ? -1 : 1;
      });
    case "name":
      return out.sort(byName);
  }
}

export function filterMembers(rows: readonly MemberRow[], query: string): MemberRow[] {
  const q = query.trim();
  return q ? rows.filter((r) => r.name.includes(q)) : [...rows];
}

// 운동 구성 편집
export type Draft = ProgramItemIO[];

export function draftFrom(v: ProgramVersion | null | undefined): Draft {
  return (v?.items ?? []).map((i) => ({ ...i, weekdays: [...i.weekdays] }));
}

/** 저장 전에 고칠 것(문장). 쓸 수 없는 표현은 서버가 확인한다. */
export function draftProblems(draft: Draft, note: string): string[] {
  const out: string[] = [];
  if (draft.length === 0) out.push("운동을 하나 이상 골라 주세요.");
  if (draft.length > ITEMS_MAX) out.push(`운동은 ${ITEMS_MAX}개까지 고를 수 있습니다.`);
  for (const i of draft) if (i.weekdays.length === 0) out.push(`${exerciseName(i.exercise_id)}의 요일을 하나 이상 골라 주세요.`);
  if (note.trim().length > NOTE_MAX) out.push(`메모는 ${NOTE_MAX}자까지 쓸 수 있습니다.`);
  return out;
}

export function weekdaysText(days: readonly number[]): string {
  return days.length === 7 ? "매일" : [...days].sort((a, b) => a - b).map((d) => WEEKDAYS[d] ?? String(d)).join("·");
}

export function itemText(i: ProgramItemIO): string {
  return `${exerciseName(i.exercise_id)} ${i.sets}세트 × ${i.reps}회 (${weekdaysText(i.weekdays)})`;
}

export const STATUS_TEXT = { in_progress: "진행 중", completed: "마침", stopped: "중지" } as const;
export const STOP_TEXT = { tired: "힘들어서 중지", pain: "통증으로 중지", other: "다른 이유로 중지" } as const;
export const CHANGE_TEXT = { up: "늘어남", down: "줄어듦", similar: "비슷함", not_comparable: "비교할 수 없음" } as const;
