import { describe, expect, it } from "vitest";
import { EXERCISES, getExercise } from "./index";

describe("운동 정의 6종 (SPEC 4장)", () => {
  it("6개가 모두 있고 검사를 통과한다", () => {
    expect([...EXERCISES.keys()].sort()).toEqual(
      ["knee_raise", "leg_raise", "side_lunge", "sit_to_stand", "split_lunge", "squat"].sort(),
    );
  });

  it("SPEC 4장 표의 카메라 방향과 횟수 신호", () => {
    const table = [...EXERCISES.values()].map((d) => [d.id, d.view, d.signal.metric]).sort();
    expect(table).toEqual(
      [
        ["knee_raise", "side", "hip_flexion"],
        ["leg_raise", "side", "hip_flexion"],
        ["side_lunge", "front", "pelvis_shift"],
        ["sit_to_stand", "side", "knee_flexion"],
        ["split_lunge", "side", "knee_flexion"],
        ["squat", "side", "knee_flexion"],
      ].sort(),
    );
  });

  it("전문가 검토 전이므로 모두 reviewed: false", () => {
    expect([...EXERCISES.values()].every((d) => !d.reviewed)).toBe(true);
  });

  it("앉았다 일어서기만 감소 방향", () => {
    expect([...EXERCISES.values()].filter((d) => d.signal.direction === "decrease").map((d) => d.id)).toEqual([
      "sit_to_stand",
    ]);
  });

  it("없는 운동은 오류", () => {
    expect(getExercise("squat").name).toBe("스쿼트");
    expect(() => getExercise("deadlift")).toThrow();
  });
});
