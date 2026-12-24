import { describe, expect, it } from "vitest";
import type { MemberRow } from "../../api/client";
import {
  attentionText,
  cueText,
  daysBetween,
  draftFrom,
  draftProblems,
  filterMembers,
  itemText,
  qualityText,
  relativeDay,
  sortMembers,
  weekdaysText,
  weekText,
} from "./coach";

const NOW = new Date("2026-12-24T03:00:00Z"); // 한국 시간 12월 24일 낮 12시

function row(name: string, patch: Partial<MemberRow> = {}): MemberRow {
  return { id: name, name, last_session_at: null, week_done: 0, week_planned: 0, quality: null, top_cue: null, attention: [], ...patch };
}

describe("날짜 문장(한국 시간)", () => {
  it("한국 날짜로 며칠 전인지 센다", () => {
    // UTC로는 23일이지만 한국 시간으로는 24일 새벽이라 오늘
    expect(relativeDay("2026-12-23T16:00:00Z", NOW)).toBe("오늘");
    expect(relativeDay("2026-12-23T14:00:00Z", NOW)).toBe("어제");
    expect(relativeDay("2026-12-21T03:00:00Z", NOW)).toBe("3일 전");
    expect(relativeDay(null, NOW)).toBe("기록 없음");
    expect(daysBetween(new Date("2026-12-14T03:00:00Z"), NOW)).toBe(10);
  });

  it("확인 필요 사유를 문장으로 쓴다", () => {
    expect(attentionText({ kind: "pain_stop", at: "2026-12-23T01:00:00Z", days: null }, NOW)).toBe("어제 운동 중 통증으로 중지");
    expect(attentionText({ kind: "inactive", at: null, days: 9 }, NOW)).toBe("9일 동안 운동 기록 없음");
  });
});

describe("목록 문장", () => {
  it("측정 품질과 이번 주 횟수", () => {
    expect(qualityText("low")).toBe("낮음");
    expect(qualityText(null)).toBe("기록 없음");
    expect(weekText({ week_done: 1, week_planned: 3 })).toBe("1 / 3회");
    expect(weekText({ week_done: 2, week_planned: 0 })).toBe("2회 · 예정 없음");
  });

  it("안내 id를 운동 정의 문장으로 바꾸고, 모르는 id는 그대로 둔다", () => {
    expect(cueText("squat", "trunk_lean")).toBe("가슴을 조금 더 들어 주세요");
    expect(cueText("squat", "nope")).toBe("nope");
    expect(cueText("nope", "trunk_lean")).toBe("trunk_lean");
  });
});

describe("정렬과 검색", () => {
  const rows = [
    row("다회원", { last_session_at: "2026-12-24T01:00:00Z", week_done: 3, week_planned: 3 }),
    row("가회원", { attention: [{ kind: "inactive", at: null, days: 9 }] }),
    row("나회원", { attention: [{ kind: "inactive", at: null, days: 12 }], week_done: 0, week_planned: 2 }),
    row("라회원", { attention: [{ kind: "pain_stop", at: "2026-12-23T01:00:00Z", days: null }], last_session_at: "2026-12-23T01:00:00Z", week_done: 1, week_planned: 3 }),
    row("마회원", { attention: [{ kind: "pain_stop", at: "2026-12-20T01:00:00Z", days: null }], last_session_at: "2026-12-20T01:00:00Z" }),
  ];
  const names = (rs: MemberRow[]) => rs.map((r) => r.name);

  it("확인 필요: 통증 중지(최근 먼저) → 기록 없음(오래된 순) → 나머지", () => {
    expect(names(sortMembers(rows, "attention"))).toEqual(["라회원", "마회원", "나회원", "가회원", "다회원"]);
  });

  it("최근 운동: 최근 먼저, 기록 없으면 뒤에서 이름 순", () => {
    expect(names(sortMembers(rows, "recent"))).toEqual(["다회원", "라회원", "마회원", "가회원", "나회원"]);
  });

  it("수행률: 낮은 순, 예정이 없으면 맨 뒤", () => {
    expect(names(sortMembers(rows, "rate"))).toEqual(["나회원", "라회원", "다회원", "가회원", "마회원"]);
  });

  it("이름 순, 원래 배열은 바꾸지 않는다", () => {
    const copy = [...rows];
    expect(names(sortMembers(rows, "name"))).toEqual(["가회원", "나회원", "다회원", "라회원", "마회원"]);
    expect(rows).toEqual(copy);
  });

  it("이름 일부로 찾고, 빈 검색어면 모두", () => {
    expect(names(filterMembers(rows, " 라 "))).toEqual(["라회원"]);
    expect(filterMembers(rows, "")).toHaveLength(5);
  });
});

describe("운동 구성 편집", () => {
  it("현재 판을 복사해서 시작한다(원본을 바꾸지 않음)", () => {
    const v = { version: 2, created_at: "", created_by: "c", created_by_name: null, note: null, items: [{ exercise_id: "squat", sets: 2, reps: 10, weekdays: [0, 2] }] };
    const d = draftFrom(v);
    d[0]?.weekdays.push(4);
    expect(v.items[0]?.weekdays).toEqual([0, 2]);
    expect(draftFrom(null)).toEqual([]);
  });

  it("저장 전에 고칠 것을 알려 준다", () => {
    expect(draftProblems([], "")).toEqual(["운동을 하나 이상 골라 주세요."]);
    const seven = Array.from({ length: 7 }, (_, i) => ({ exercise_id: `x${i}`, sets: 1, reps: 1, weekdays: [0] }));
    expect(draftProblems(seven, "")).toEqual(["운동은 6개까지 고를 수 있습니다."]);
    expect(draftProblems([{ exercise_id: "squat", sets: 1, reps: 1, weekdays: [] }], "가".repeat(201))).toEqual([
      "스쿼트의 요일을 하나 이상 골라 주세요.",
      "메모는 200자까지 쓸 수 있습니다.",
    ]);
    expect(draftProblems([{ exercise_id: "squat", sets: 1, reps: 1, weekdays: [1] }], ` ${"가".repeat(200)} `)).toEqual([]);
  });

  it("요일과 항목을 문장으로", () => {
    expect(weekdaysText([4, 0, 2])).toBe("월·수·금");
    expect(weekdaysText([0, 1, 2, 3, 4, 5, 6])).toBe("매일");
    expect(itemText({ exercise_id: "squat", sets: 2, reps: 10, weekdays: [0, 2] })).toBe("스쿼트 2세트 × 10회 (월·수)");
  });
});
