import { describe, expect, it } from "vitest";
import { createExerciseSession, type ExerciseSession, type SessionEvent } from "./session";
import { loadDefinition } from "./testing/definitions";
import { frontPosePx, sidePosePx, toFrame, type FrameOptions } from "./testing/poses";
import type { PoseFrame } from "./types";

/** 시간에 따라 자세를 만들어 세션에 넣는 도우미 */
class Driver {
  t = 0;
  readonly events: SessionEvent[] = [];
  constructor(
    readonly session: ExerciseSession,
    readonly fps = 30,
  ) {}

  run(durS: number, frame: (tS: number, u: number) => PoseFrame | null): this {
    const start = this.t;
    const n = Math.round(durS * this.fps);
    for (let i = 0; i < n; i++) {
      const tS = start + i / this.fps;
      const f = frame(tS, i / n);
      if (f) this.events.push(...this.session.push(f).events);
    }
    this.t = start + n / this.fps;
    return this;
  }

  of<T extends SessionEvent["type"]>(type: T): Extract<SessionEvent, { type: T }>[] {
    return this.events.filter((e): e is Extract<SessionEvent, { type: T }> => e.type === type);
  }
}

const bump = (u: number) => 0.5 * (1 - Math.cos(2 * Math.PI * u));

/** 옆모습 무릎 굽힘 θ */
const side = (tS: number, kneeDeg: number, o: FrameOptions & { lean?: number } = {}) =>
  toFrame(tS * 1000, sidePosePx({ kneeFlexionDeg: kneeDeg, trunkLeanDeg: o.lean ?? 0 }), o);

/** 준비 2.5초 → 기준 측정 3회 → 목표 확정 */
function calibrateSquat(d: Driver, theta0 = 10, peak = 95) {
  d.run(2.5, (t) => side(t, theta0));
  for (let i = 0; i < 3; i++) {
    d.run(2.5, (t, u) => side(t, theta0 + peak * bump(u)));
    d.run(0.8, (t) => side(t, theta0));
  }
  return d;
}

describe("세션: 스쿼트 전체 흐름", () => {
  it("준비 → 기준 측정 → 운동. 목표는 기준 측정 중앙값의 0.9배", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    expect(d.session.phase).toBe("ready_hold");
    calibrateSquat(d);
    expect(d.of("phase").map((e) => e.phase)).toEqual(["calibrating", "running"]);
    const base = d.of("baseline")[0]!;
    expect(base.theta0).toBeCloseTo(10, 0);
    const cal = d.of("calibrated")[0]!;
    expect(cal.dCal).toBeGreaterThan(85);
    expect(cal.dCal).toBeLessThanOrEqual(95);
    expect(cal.target).toBeCloseTo(cal.dCal * 0.9, 9);
    expect(d.session.target).toBe(cal.target);
    // 기준 측정 반복은 운동 횟수에 넣지 않는다
    expect(d.of("rep")).toHaveLength(0);

    for (let i = 0; i < 5; i++) {
      d.run(2.5, (t, u) => side(t, 10 + 92 * bump(u)));
      d.run(0.8, (t) => side(t, 10));
    }
    const reps = d.of("rep");
    expect(reps.map((r) => [r.seq, r.result])).toEqual([1, 2, 3, 4, 5].map((n) => [n, "full"]));
    expect(reps[0]!.quality).toBe(1);
    expect(reps[0]!.cues).toEqual([]);
    expect(d.of("cue")).toEqual([]);
  });

  it("시나리오: 덜 내려간 스쿼트를 안내한다 (SPEC 5.4)", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    d.session.setTarget(80, { confirmedIncrease: false });
    expect(d.session.target).toBe(80);
    d.run(2.5, (t, u) => side(t, 10 + 60 * bump(u)));
    d.run(1, (t) => side(t, 10));
    const [rep] = d.of("rep");
    expect(rep).toMatchObject({ result: "partial", cues: ["depth_short"] });
    const cues = d.of("cue");
    expect(cues).toHaveLength(1);
    expect(cues[0]).toMatchObject({ id: "depth_short", text: "가능하면 조금만 더 내려가 볼게요" });
  });

  it("시나리오: 측정하지 못한 구간을 추측하지 않는다 (SPEC 5.4)", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    // 내려가는 도중 무릎이 0.7초 동안 보이지 않음
    d.run(3, (t, u) => side(t, 10 + 90 * bump(u), { hidden: u > 0.25 && u < 0.48 ? ["knee"] : [] }));
    d.run(1.5, (t) => side(t, 10));
    expect(d.of("rep")).toHaveLength(0);
    expect(d.of("occluded")[0]).toMatchObject({ missing: ["knee"] });
    expect(d.of("rep_unmeasured")[0]).toMatchObject({ reason: "occluded", missing: ["knee"] });
    // 그다음 반복은 다시 센다
    d.run(2.5, (t, u) => side(t, 10 + 90 * bump(u)));
    d.run(0.8, (t) => side(t, 10));
    expect(d.of("rep").map((r) => r.seq)).toEqual([1]);
  });

  it("상체를 숙이면 0.3초 이상 이어질 때 한 번 안내하고 반복 기록에 남긴다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    d.run(2.5, (t, u) => side(t, 10 + 92 * bump(u), { lean: 40 * bump(u) }));
    d.run(0.8, (t) => side(t, 10));
    expect(d.of("cue").map((c) => c.id)).toEqual(["trunk_lean"]);
    expect(d.of("rep")[0]!.cues).toEqual(["trunk_lean"]);
  });

  it("짧은 순간의 숙임(0.3초 미만)은 안내하지 않는다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    d.run(2.5, (t, u) => side(t, 10 + 92 * bump(u), { lean: u > 0.5 && u < 0.55 ? 40 : 0 }));
    d.run(0.8, (t) => side(t, 10));
    expect(d.of("cue")).toEqual([]);
  });

  it("빠른 반복은 속도 안내", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    d.run(1.4, (t, u) => side(t, 10 + 92 * bump(u)));
    d.run(1, (t) => side(t, 10));
    expect(d.of("rep")[0]).toMatchObject({ result: "full", cues: ["too_fast"] });
    expect(d.of("cue").map((c) => c.id)).toEqual(["too_fast"]);
  });

  it("짧은 떨림과 얕은 움직임은 횟수에 넣지 않는다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    d.run(0.3, (t, u) => side(t, 10 + 60 * bump(u)));
    d.run(1, (t) => side(t, 10));
    d.run(2, (t, u) => side(t, 10 + 32 * bump(u)));
    d.run(1, (t) => side(t, 10));
    expect(d.of("rep")).toHaveLength(0);
    expect(d.of("rep_ignored").map((e) => e.reason)).toEqual(["too_short", "shallow"]);
  });

  it("3회의 차이가 크면 기준 측정을 다시 한다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    d.run(2.5, (t) => side(t, 10));
    for (const peak of [50, 95, 90]) {
      d.run(2.5, (t, u) => side(t, 10 + peak * bump(u)));
      d.run(0.8, (t) => side(t, 10));
    }
    expect(d.of("recalibrate")).toHaveLength(1);
    expect(d.session.phase).toBe("calibrating");
    expect(d.session.target).toBeNull();
    for (let i = 0; i < 3; i++) {
      d.run(2.5, (t, u) => side(t, 10 + 90 * bump(u)));
      d.run(0.8, (t) => side(t, 10));
    }
    expect(d.session.phase).toBe("running");
  });

  it("목표는 회원이 직접 선택해야 올라간다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    expect(d.session.setTarget(50, { confirmedIncrease: false })).toBeNull(); // 기준 측정 전
    calibrateSquat(d);
    const before = d.session.target!;
    expect(d.session.setTarget(before + 10, { confirmedIncrease: false })).toBe(before);
    expect(d.session.setTarget(before + 10, { confirmedIncrease: true })).toBe(before + 10);
  });

  it("사람이 사라지면 준비 자세 측정을 이어가지 않는다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    d.run(1.5, (t) => side(t, 10));
    d.run(0.5, (t) => ({ tMs: t * 1000, width: 1280, height: 720, landmarks: null }));
    d.run(1.5, (t) => side(t, 10));
    expect(d.session.phase).toBe("ready_hold");
    d.run(0.6, (t) => side(t, 10));
    expect(d.session.phase).toBe("calibrating");
  });

  it("프레임 출력: 진행 상태, 현재 이동량, 가려진 부위", () => {
    const s = createExerciseSession(loadDefinition("squat"));
    const out = s.push(side(0, 10, { hidden: ["ankle"] }));
    expect(out).toMatchObject({ phase: "ready_hold", state: "ready", d: null, target: null, missing: ["ankle"], side: "left" });
  });

  it("세트를 끝내면 진행 중인 반복을 측정 못 함으로 정리하고 억제된 안내를 알려준다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")));
    calibrateSquat(d);
    for (let i = 0; i < 3; i++) {
      d.run(4.5, (t, u) => side(t, 10 + 92 * bump(u), { lean: 40 * bump(u) }));
      d.run(1, (t) => side(t, 10));
    }
    d.run(1, (t, u) => side(t, 10 + 92 * u));
    const end = d.session.finish(d.t * 1000);
    expect(end).toContainEqual(expect.objectContaining({ type: "rep_unmeasured", reason: "incomplete" }));
    // 같은 안내는 연속 두 번까지만
    expect(d.of("cue").map((c) => c.id)).toEqual(["trunk_lean", "trunk_lean"]);
    expect(end).toContainEqual({ type: "summary", suppressedCues: { trunk_lean: 1 } });
  });

  it.each([15, 24, 30])("같은 동작을 초당 %i프레임으로 넣어도 같은 횟수", (fps) => {
    const d = new Driver(createExerciseSession(loadDefinition("squat")), fps);
    calibrateSquat(d);
    for (const [dur, peak] of [
      [2.5, 92],
      [2, 60],
      [0.4, 70],
      [3, 95],
      [2, 30],
      [1.8, 90],
    ] as const) {
      d.run(dur, (t, u) => side(t, 10 + peak * bump(u)));
      d.run(0.8, (t) => side(t, 10));
    }
    expect(d.of("rep").map((r) => r.result)).toEqual(["full", "partial", "full", "full"]);
    expect(d.of("rep_ignored").map((e) => e.reason)).toEqual(["too_short", "shallow"]);
  });
});

describe("세션: 다른 운동", () => {
  it("준비 자세에서 큰 각도로 시작하는 앉았다 일어서기를 정상적으로 센다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("sit_to_stand")));
    const sit = 90;
    d.run(2.5, (t) => side(t, sit, { lean: 20 }));
    for (let i = 0; i < 3 + 4; i++) {
      d.run(3, (t, u) => side(t, sit - 85 * bump(u), { lean: 20 * (1 - bump(u)) }));
      d.run(1, (t) => side(t, sit, { lean: 20 }));
    }
    expect(d.of("baseline")[0]!.theta0).toBeCloseTo(90, 0);
    expect(d.of("rep").map((r) => r.result)).toEqual(["full", "full", "full", "full"]);
  });

  it("옆 런지: 앞모습, 좌우 어느 쪽으로 가도 센다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("side_lunge")));
    const front = (t: number, shiftPx: number, tilt = 0) =>
      toFrame(t * 1000, frontPosePx({ shiftPx, pelvisTiltDeg: tilt }));
    d.run(2.5, (t) => front(t, 0));
    for (let i = 0; i < 7; i++) {
      const dir = i % 2 === 0 ? 1 : -1;
      d.run(3, (t, u) => front(t, dir * 120 * bump(u)));
      d.run(1, (t) => front(t, 0));
    }
    expect(d.of("calibrated")[0]!.dCal).toBeGreaterThan(0.3);
    expect(d.of("rep").map((r) => r.result)).toEqual(["full", "full", "full", "full"]);
    // 골반이 기울면 안내
    d.run(3, (t, u) => front(t, 120 * bump(u), 15 * bump(u)));
    d.run(1, (t) => front(t, 0));
    expect(d.of("cue").map((c) => c.id)).toEqual(["pelvis_tilt"]);
  });

  it("무릎 높이 들기: 두 다리를 번갈아 들어도 센다", () => {
    const d = new Driver(createExerciseSession(loadDefinition("knee_raise")));
    const stand = sidePosePx({ kneeFlexionDeg: 0 });
    const raise = (t: number, deg: number, leg: "left" | "right") => {
      const up = sidePosePx({ kneeFlexionDeg: deg, thighRaiseDeg: deg });
      return toFrame(t * 1000, leg === "left" ? { left: up, right: stand } : { left: stand, right: up });
    };
    d.run(2.5, (t) => raise(t, 0, "left"));
    for (let i = 0; i < 7; i++) {
      const leg = i % 2 === 0 ? "left" : "right";
      d.run(2.5, (t, u) => raise(t, 80 * bump(u), leg));
      d.run(0.8, (t) => raise(t, 0, leg));
    }
    expect(d.of("rep")).toHaveLength(4);
  });

  it("제자리 런지와 다리 앞으로 들기도 같은 엔진으로 동작한다", () => {
    for (const id of ["split_lunge", "leg_raise"] as const) {
      const d = new Driver(createExerciseSession(loadDefinition(id)));
      const pose = (t: number, deg: number) =>
        toFrame(
          t * 1000,
          id === "split_lunge" ? sidePosePx({ kneeFlexionDeg: deg }) : sidePosePx({ kneeFlexionDeg: 0, thighRaiseDeg: deg }),
        );
      d.run(2.5, (t) => pose(t, 5));
      for (let i = 0; i < 5; i++) {
        d.run(2.5, (t, u) => pose(t, 5 + 70 * bump(u)));
        d.run(0.8, (t) => pose(t, 5));
      }
      expect(d.of("rep"), id).toHaveLength(2);
    }
  });
});
