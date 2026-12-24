import { describe, expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/features/feat-v1.json";
import { encodeFeatures, repFeatures, type Joints8, type Vec3 } from "./features";
import { KEEP_MS, MEDIAPIPE_JOINTS8, RepFeatureBuffer, type WorldPoint } from "./repFeatureBuffer";

interface Case {
  name: string;
  exercise_id: string;
  t: number[];
  joints: (number | null)[][][];
}

const cases = (fixture as unknown as { cases: Case[] }).cases;
const squat = cases.find((c) => c.name === "m01_s01_e01_c")!;
const lunge = cases.find((c) => c.exercise_id === "split_lunge")!;

/** 입력 규약 좌표 → MediaPipe 월드 좌표 33개(관절 8개만 채움). toCanonical의 역변환 */
function world(f: (number | null)[][]): WorldPoint[] {
  const out: WorldPoint[] = Array.from({ length: 33 }, () => ({
    x: 0,
    y: 0,
    z: 0,
  }));
  MEDIAPIPE_JOINTS8.forEach((idx, j) => {
    const [x, y, z] = f[j]!.map((v) => (v === null ? NaN : v));
    out[idx] = { x: x!, y: -y!, z: -z! };
  });
  return out;
}

function frames(c: Case): Joints8[] {
  return c.joints.map((f) => f.map((j) => j.map((v) => (v === null ? NaN : v)) as unknown as Vec3));
}

function fill(c: Case, offsetMs = 0): RepFeatureBuffer {
  const b = new RepFeatureBuffer(c.exercise_id);
  c.t.forEach((s, i) => b.push(offsetMs + s * 1000, world(c.joints[i]!)));
  return b;
}

describe("반복 특징 기억", () => {
  it("반복 구간의 특징이 공용 예제와 같다(MediaPipe 좌표 → 입력 규약)", () => {
    for (const c of [squat, lunge]) {
      const b = fill(c, 5000);
      const t0 = 5000 + c.t[0]! * 1000;
      const t1 = 5000 + c.t.at(-1)! * 1000;
      const got = b.featuresFor(t0, t1);
      const want = repFeatures(frames(c), c.t, c.exercise_id);
      expect(got).not.toBeNull();
      // 시각 원점만 다르므로 64시점 값은 같다(부동소수 오차 범위)
      const dec = (s: string) => new Float32Array(Uint8Array.from(atob(s), (ch) => ch.charCodeAt(0)).buffer);
      const a = dec(got!.data);
      const w = dec(encodeFeatures(want!).data);
      expect(Math.max(...a.map((v, i) => Math.abs(v - w[i]!)))).toBeLessThan(1e-3);
    }
  });

  it("구간 밖의 프레임은 쓰지 않고, 모자라면 만들지 않는다", () => {
    const b = fill(squat);
    const end = squat.t.at(-1)! * 1000;
    expect(b.featuresFor(end + 1, end + 5000)).toBeNull();
    expect(b.featuresFor(0, squat.t[5]! * 1000)).toBeNull(); // 6프레임
    expect(b.featuresFor(0, squat.t[20]! * 1000)).not.toBeNull();
  });

  it("사람이 없거나 좌표가 빠진 프레임은 빼고 계산한다", () => {
    const b = new RepFeatureBuffer("squat");
    squat.t.forEach((s, i) => {
      if (i % 3 === 0) b.push(s * 1000, null);
      else if (i % 3 === 1)
        b.push(s * 1000, world(squat.joints[i]!).slice(0, 20)); // 다리 관절 없음
      else b.push(s * 1000, world(squat.joints[i]!));
    });
    expect(b.size).toBe(squat.t.length);
    expect(b.featuresFor(0, squat.t.at(-1)! * 1000)).not.toBeNull();
    const empty = new RepFeatureBuffer("squat");
    for (let i = 0; i < 30; i++) empty.push(i * 33, undefined);
    expect(empty.featuresFor(0, 1000)).toBeNull();
  });

  it("오래된 프레임은 버리고, 시각이 되돌아가면 비운다", () => {
    const b = new RepFeatureBuffer("squat", 1000);
    for (let i = 0; i <= 60; i++) b.push(i * 50, world(squat.joints[0]!));
    expect(b.size).toBe(21); // 1000ms 안의 프레임(2000~3000ms)
    b.push(3000, world(squat.joints[0]!)); // 같은 시각은 무시
    expect(b.size).toBe(21);
    b.push(100, world(squat.joints[0]!)); // 영상을 되감음
    expect(b.size).toBe(1);
    b.clear();
    expect(b.size).toBe(0);
    expect(KEEP_MS).toBeGreaterThan(10_000);
  });
});
