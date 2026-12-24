import { describe, expect, it } from "vitest";
import { loadDefinition } from "../../../engine/testing/definitions";
import { sidePosePx, toFrame, type FrameOptions } from "../../../engine/testing/poses";
import type { Landmark } from "../../../engine/types";
import type { SpeechKind } from "../../../voice/voiceCoach";
import { CUE_SHOW_MS, WorkoutController, type StageView, type VoiceOut } from "./workoutController";

class FakeVoice implements VoiceOut {
  said: { kind: SpeechKind; text: string }[] = [];
  reached = 0;
  completed = 0;
  say(kind: SpeechKind, text: string) {
    this.said.push({ kind, text });
  }
  reach() {
    this.reached++;
  }
  setComplete() {
    this.completed++;
  }
  texts(kind: SpeechKind) {
    return this.said.filter((s) => s.kind === kind).map((s) => s.text);
  }
}

const bump = (u: number) => 0.5 * (1 - Math.cos(2 * Math.PI * u));

/** 옆모습 스쿼트 자세. 카메라 확인을 통과하도록 코를 보이게 둔다. */
function pose(kneeDeg: number, o: FrameOptions = {}): Landmark[] {
  const f = toFrame(0, sidePosePx({ kneeFlexionDeg: kneeDeg }), o);
  const lms = [...(f.landmarks ?? [])];
  const sh = lms[11] ?? { x: 0.3, y: 0.3 };
  lms[0] = { x: sh.x + 0.02, y: sh.y - 0.12, visibility: 0.95 };
  return lms;
}

class Driver {
  t = 0;
  views: StageView[] = [];
  constructor(
    readonly c: WorkoutController,
    readonly fps = 30,
  ) {}
  run(durS: number, f: (u: number) => Landmark[] | null, luma: number | null = 120): StageView {
    const n = Math.round(durS * this.fps);
    let last: StageView | null = null;
    for (let i = 0; i < n; i++) {
      const lms = f(i / n);
      last = this.c.push({
        tMs: (this.t + i / this.fps) * 1000,
        width: 1280,
        height: 720,
        poses: lms ? [lms] : [],
        luma,
      });
      this.views.push(last);
    }
    this.t += n / this.fps;
    if (!last) throw new Error("프레임이 없습니다");
    return last;
  }
}

function setup(totalReps = 10) {
  const voice = new FakeVoice();
  const d = new Driver(new WorkoutController(loadDefinition("squat"), voice, totalReps));
  return { voice, d };
}

/** 카메라 확인 통과 → 준비 자세 → 기준 측정 3회 */
function toRunning(d: Driver) {
  d.run(2.5, () => pose(10));
  d.run(2.5, () => pose(10));
  for (let i = 0; i < 3; i++) {
    d.run(2.5, (u) => pose(10 + 95 * bump(u)));
    d.run(0.8, () => pose(10));
  }
}

describe("운동 화면 흐름: 카메라 준비 확인", () => {
  it("사람이 없으면 들어오라고 말하고, 통과가 2초 이어지면 운동 단계로 간다", () => {
    const { voice, d } = setup();
    let v = d.run(1, () => null);
    expect(v.stage).toBe("check");
    expect(v.check?.id).toBe("no_person");
    expect(voice.texts("info")).toEqual(["화면 안으로 들어와 주세요"]);

    v = d.run(1, () => pose(10));
    expect(v.stage).toBe("check");
    expect(v.check?.id).toBe("ok");
    expect(voice.texts("info")).toContain("좋아요. 이제 시작할게요");

    v = d.run(1.2, () => pose(10));
    expect(v.stage).toBe("workout");
    expect(v.phase).toBe("ready_hold");
    expect(v.count).toBe("–");
    expect(v.cue).toBe("바르게 서서 잠시 기다려 주세요");
  });

  it("어두우면 통과하지 않는다", () => {
    const { d } = setup();
    const v = d.run(3, () => pose(10), 20);
    expect(v.stage).toBe("check");
    expect(v.check?.id).toBe("dark");
  });
});

describe("운동 화면 흐름: 기준 측정과 운동", () => {
  it("기준 측정은 1/3, 2/3, 3/3으로 보이고, 반복마다 횟수를 말한다", () => {
    const { voice, d } = setup(2);
    toRunning(d);
    const counts = new Set(d.views.filter((v) => v.phase === "calibrating").map((v) => v.count));
    expect([...counts]).toEqual(expect.arrayContaining(["0/3", "1/3", "2/3"]));
    expect(voice.texts("info")).toContain("편한 만큼만 움직여 주세요");
    expect(voice.texts("count")).toEqual(["1", "2", "3"]);

    let v = d.views.at(-1);
    expect(v?.phase).toBe("running");
    expect(v?.count).toBe("0");
    expect(v?.countCaption).toBe("2회 중");

    for (let i = 0; i < 2; i++) {
      d.run(2.5, (u) => pose(10 + 95 * bump(u)));
      v = d.run(0.8, () => pose(10));
    }
    expect(v?.count).toBe("2");
    expect(v?.reps).toEqual({ full: 2, partial: 0, unmeasured: 0 });
    expect(voice.texts("count").slice(-2)).toEqual(["1", "2"]);
    // 목표 도달 1음은 반복마다 한 번, 세트 완료 2음은 한 번
    expect(voice.reached).toBe(2);
    expect(voice.completed).toBe(1);
    expect(v?.setDone).toBe(true);
  });

  it("덜 내려가면 부분 반복으로 세고 횟수에 넣는다", () => {
    const { d } = setup();
    toRunning(d);
    d.run(2.5, (u) => pose(10 + 50 * bump(u)));
    const v = d.run(0.8, () => pose(10));
    expect(v.reps.partial).toBe(1);
    expect(v.count).toBe("1");
    expect(v.arc?.filled).toBe(false);
  });

  it("안내문은 4초 동안 보이고 사라진다", () => {
    const { d } = setup();
    d.run(2.5, () => pose(10));
    d.run(2.5, () => pose(10));
    d.run(0.5, (u) => pose(10 + 95 * bump(u / 5)));
    const shownAt = d.views.findIndex((v) => v.cue === "편한 만큼만 움직여 주세요");
    expect(shownAt).toBeGreaterThan(0);
    d.run(5, (u) => pose(10 + 95 * bump(u)));
    const shownFrames = d.views.filter((v) => v.cue === "편한 만큼만 움직여 주세요").length;
    expect(shownFrames).toBeLessThanOrEqual(Math.round((CUE_SHOW_MS / 1000) * 30) + 1);
    expect(d.views.at(-1)?.cue).toBeNull();
  });

  it("움직이는 중에 무릎이 가려지면 가려진 부위를 알리고, 보이면 지운다", () => {
    const { voice, d } = setup();
    toRunning(d);
    d.run(0.6, (u) => pose(10 + 60 * u));
    let v = d.run(1, () => pose(70, { hidden: ["knee"] }));
    expect(v.alert).toBe("무릎이 보이지 않아요");
    expect(voice.texts("info")).toContain("무릎이 보이지 않아요");
    expect(v.arc?.state).toBe("unmeasured");
    d.run(1.5, () => pose(10));
    v = d.run(0.5, () => pose(10));
    expect(v.alert).toBeNull();
  });

  it("화면을 벗어나면 돌아오면 이어서 한다고 알린다", () => {
    const { voice, d } = setup();
    toRunning(d);
    d.run(0.6, (u) => pose(10 + 60 * u));
    const v = d.run(1, () => null);
    expect(v.alert).toBe("화면으로 돌아오면 이어서 할게요");
    expect(voice.texts("info")).toContain("화면으로 돌아오면 이어서 할게요");
  });
});

describe("운동 화면 흐름: 다음 세트와 목표 조절", () => {
  it("다음 세트는 횟수만 0으로 돌리고 기준 측정을 다시 하지 않는다", () => {
    const { d } = setup(2);
    toRunning(d);
    for (let i = 0; i < 2; i++) {
      d.run(2.5, (u) => pose(10 + 95 * bump(u)));
      d.run(0.8, () => pose(10));
    }
    expect(d.views.at(-1)?.setDone).toBe(true);
    const target = d.c.target;
    d.c.startNextSet();
    d.run(2.5, (u) => pose(10 + 95 * bump(u)));
    const v = d.run(0.8, () => pose(10));
    expect(v.phase).toBe("running");
    expect(v.setDone).toBe(false);
    expect(v.reps.full).toBe(1);
    expect(v.count).toBe("1");
    expect(d.c.target).toBe(target);
  });

  it("목표는 낮출 수 있고, 처음 목표로 되돌리는 것은 회원이 고를 때만 한다", () => {
    const { d } = setup(5);
    expect(d.c.lowerTarget()).toBeNull(); // 기준 측정 전
    toRunning(d);
    const first = d.c.target as number;
    expect(d.c.calibratedTarget).toBe(first);
    const lowered = d.c.lowerTarget() as number;
    expect(lowered).toBeCloseTo(first * 0.9);
    expect(d.c.target).toBeCloseTo(first * 0.9);
    expect(d.c.restoreTarget()).toBeCloseTo(first);
  });
});
