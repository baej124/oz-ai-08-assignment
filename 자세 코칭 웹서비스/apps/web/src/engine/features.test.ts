import { describe, expect, it } from "vitest";
import fixture from "../../../../tests/fixtures/features/feat-v1.json";
import { CHANNEL_NAMES, CHANNELS, encodeFeatures, FEATURE_SCHEMA, JOINTS8, repFeatures, channels, STEPS, toCanonical, type Joints8, type Vec3 } from "./features";

interface Case {
  name: string;
  exercise_id: string;
  t: number[];
  joints: (number | null)[][][];
  side: "left" | "right" | null;
  expected: number[][] | null;
}

const doc = fixture as unknown as { schema: string; joints: string[]; channels: string[]; tolerance: number; cases: Case[] };

function frames(c: Case): Joints8[] {
  return c.joints.map((f) => f.map((j) => j.map((v) => (v === null ? NaN : v)) as unknown as Vec3));
}

describe("feat-v1: 학습 쪽(ml/features.py)과 같은 결과", () => {
  it("예제의 규약이 같다", () => {
    expect(doc.schema).toBe(FEATURE_SCHEMA);
    expect(doc.joints).toEqual([...JOINTS8]);
    expect(doc.channels).toEqual([...CHANNEL_NAMES]);
    expect(doc.cases.length).toBeGreaterThanOrEqual(6);
  });

  for (const c of doc.cases) {
    it(`${c.name} (${c.exercise_id})`, () => {
      const f = frames(c);
      expect(channels(f, c.exercise_id).side).toBe(c.side);
      const out = repFeatures(f, c.t, c.exercise_id);
      if (c.expected === null) {
        expect(out).toBeNull();
        return;
      }
      expect(out).not.toBeNull();
      let worst = 0;
      c.expected.forEach((row, k) =>
        row.forEach((v, ch) => {
          worst = Math.max(worst, Math.abs(out![k * CHANNELS + ch]! - v));
        }),
      );
      expect(worst).toBeLessThanOrEqual(doc.tolerance);
    });
  }
});

describe("feat-v1 보조 함수", () => {
  it("MediaPipe 월드 좌표는 x축 기준 180° 회전(거울 뒤집기가 아님)", () => {
    expect(toCanonical({ x: 0.1, y: -0.5, z: 0.2 })).toEqual([0.1, 0.5, -0.2]);
  });

  it("서버 형식으로 바꾸면 64×8 float32가 그대로 돌아온다", () => {
    const f = new Float32Array(STEPS * CHANNELS).map((_, i) => i * 0.25 - 10);
    const enc = encodeFeatures(f);
    expect(enc).toMatchObject({ schema: "feat-v1", shape: [64, 8], encoding: "f32-base64" });
    const bin = atob(enc.data);
    expect(bin.length).toBe(STEPS * CHANNELS * 4);
    const view = new DataView(Uint8Array.from(bin, (ch) => ch.charCodeAt(0)).buffer);
    expect(view.getFloat32(4 * 100, true)).toBe(f[100]);
  });
});
