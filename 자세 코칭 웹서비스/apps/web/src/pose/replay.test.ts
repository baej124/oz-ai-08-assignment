import { describe, expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/pose/squat-side-10.json";
import { getExercise } from "../exercises";
import { WorkoutController, type VoiceOut } from "../features/member/stage/workoutController";
import type { PoseResult } from "./poseClient";
import { decodeLandmarks, encodeLandmarks, parseRecording, ReplayPlayer, type PoseRecording, type ReplayTimers } from "./replay";
import { makeSquatRecording } from "./testing/squatRecording";

const silent: VoiceOut = { say: () => undefined, reach: () => undefined, setComplete: () => undefined };

/** 가짜 시계: 예약한 함수를 시간 순서대로 바로 실행한다. */
class FakeTimers implements ReplayTimers {
  now = 0;
  private queue: { at: number; fn: () => void; id: number }[] = [];
  private nextId = 1;
  setTimeout(fn: () => void, ms: number) {
    const id = this.nextId++;
    this.queue.push({ at: this.now + ms, fn, id });
    return id;
  }
  clearTimeout(id: number) {
    this.queue = this.queue.filter((q) => q.id !== id);
  }
  runAll(limit = 100000) {
    for (let n = 0; n < limit && this.queue.length; n++) {
      this.queue.sort((a, b) => a.at - b.at);
      const q = this.queue.shift();
      if (!q) break;
      this.now = q.at;
      q.fn();
    }
  }
}

describe("관절 좌표 기록 파일", () => {
  it("저장된 기록은 생성기의 결과와 같다(VITE_UPDATE_POSE_FIXTURE=1로 다시 만든다)", async () => {
    const made = makeSquatRecording(10);
    if (import.meta.env.VITE_UPDATE_POSE_FIXTURE === "1") {
      // 시험 도구 안에서만 파일을 쓴다(화면 코드는 node 모듈을 쓰지 않는다).
      const fs = (await import(/* @vite-ignore */ `node:${"fs"}`)) as { writeFileSync(p: URL, d: string): void };
      fs.writeFileSync(new URL("../../../../tests/fixtures/pose/squat-side-10.json", import.meta.url), JSON.stringify(made) + "\n");
      return;
    }
    expect(parseRecording(fixture)).toEqual(made);
  });

  it("기록을 측정 흐름에 넣으면 카메라 확인 → 기준 측정 → 운동 10회(모두 목표 도달)가 된다", () => {
    const rec = parseRecording(fixture);
    const c = new WorkoutController(getExercise("squat"), silent, 10);
    let last = null;
    for (const f of rec.frames) {
      last = c.push({
        tMs: f.t,
        width: rec.width,
        height: rec.height,
        poses: f.poses.map((p) => decodeLandmarks(p, rec.landmarkCount)),
        luma: null,
      });
    }
    expect(last?.phase).toBe("running");
    expect(last?.reps).toEqual({ full: 10, partial: 0, unmeasured: 0 });
    expect(last?.setDone).toBe(true);
  });

  it("보이는 관절만 적고 읽을 때 나머지를 채운다", () => {
    const sparse = encodeLandmarks([
      { x: 0.123456, y: 0.5, visibility: 0.9 },
      { x: 0.5, y: 0.5, visibility: 0 },
    ]);
    expect(sparse).toEqual([[0, 0.1235, 0.5, 0.9]]);
    expect(decodeLandmarks(sparse, 3)).toEqual([
      { x: 0.1235, y: 0.5, visibility: 0.9 },
      { x: 0.5, y: 0.5, visibility: 0 },
      { x: 0.5, y: 0.5, visibility: 0 },
    ]);
  });

  it("형식이 다르면 거부한다", () => {
    expect(() => parseRecording({ format: "other" })).toThrow();
    expect(() => parseRecording(null)).toThrow();
  });
});

describe("ReplayPlayer", () => {
  const rec: PoseRecording = {
    format: "lbc-pose-recording/1",
    description: "",
    width: 100,
    height: 50,
    landmarkCount: 2,
    frames: [
      { t: 1000, poses: [[[0, 0.1, 0.2, 0.9]]] },
      { t: 1100, poses: [] },
      { t: 1300, poses: [[[1, 0.3, 0.4, 0.8]]] },
    ],
  };

  it("기록 시각은 그대로 두고, 빨리 재생하면 기다리는 시간만 줄인다", () => {
    const timers = new FakeTimers();
    const out: PoseResult[] = [];
    const at: number[] = [];
    let ended = false;
    const p = new ReplayPlayer(rec, (r) => (out.push(r), at.push(timers.now)), { speed: 4, timers, onEnd: () => (ended = true) });
    p.start();
    timers.runAll();
    expect(out.map((r) => r.tMs)).toEqual([1000, 1100, 1300]);
    expect(at).toEqual([0, 25, 75]);
    expect(out[1]?.poses).toEqual([]);
    expect(out[2]?.poses[0]?.[1]).toEqual({ x: 0.3, y: 0.4, visibility: 0.8 });
    expect(out[0]?.width).toBe(100);
    expect(ended).toBe(true);
  });

  it("멈추면 더 내보내지 않는다", () => {
    const timers = new FakeTimers();
    const out: PoseResult[] = [];
    const p = new ReplayPlayer(rec, (r) => {
      out.push(r);
      p.stop();
    }, { timers });
    p.start();
    timers.runAll();
    expect(out).toHaveLength(1);
  });
});
