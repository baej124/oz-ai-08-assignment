import { describe, expect, it } from "vitest";
import { frontPosePx, sidePosePx, toFrame } from "../engine/testing/poses";
import type { Landmark } from "../engine/types";
import {
  CHECK_MESSAGES,
  countPeople,
  evaluateCamera,
  meanLuma,
  ReadinessTracker,
  shoulderRatio,
  type CameraCheckResult,
} from "./cameraCheck";

/** 막대 인형에 머리(코)를 붙인다. 시험용 자세에는 코가 없다. */
function withNose(lms: readonly Landmark[], nose: Landmark = { x: 0.3, y: 0.1, visibility: 0.9 }): Landmark[] {
  const out = [...lms];
  out[0] = nose;
  return out;
}

const sidePose = () => withNose(toFrame(0, sidePosePx({ kneeFlexionDeg: 5 }), { farVisibility: 0.6 }).landmarks!);
const frontPose = () => withNose(toFrame(0, frontPosePx(), { farVisibility: 0.9 }).landmarks!, { x: 0.5, y: 0.1, visibility: 0.9 });
const base = { width: 1280, height: 720, luma: 120 };

describe("evaluateCamera (DESIGN 7.2)", () => {
  it("모두 통과", () => {
    expect(evaluateCamera({ ...base, poses: [sidePose()], view: "side" })).toEqual({ id: "ok", message: "좋아요. 이제 시작할게요" });
    expect(evaluateCamera({ ...base, poses: [frontPose()], view: "front" }).id).toBe("ok");
  });

  it("사람이 없음", () => {
    expect(evaluateCamera({ ...base, poses: [], view: "side" }).message).toBe("화면 안으로 들어와 주세요");
  });

  it("여러 사람", () => {
    const other = sidePose().map((l) => ({ ...l, x: l.x + 0.4 }));
    expect(evaluateCamera({ ...base, poses: [sidePose(), other], view: "side" }).message).toBe("한 사람만 화면에 있어야 해요");
  });

  it("같은 사람을 두 번 찾은 결과는 한 사람", () => {
    const dup = sidePose().map((l) => ({ ...l, x: l.x + 0.01 }));
    expect(countPeople([sidePose(), dup])).toBe(1);
    expect(countPeople([[]])).toBe(0);
  });

  it("어두움 (밝기를 모르면 확인하지 않음)", () => {
    expect(evaluateCamera({ ...base, luma: 30, poses: [sidePose()], view: "side" }).message).toBe(
      "불을 켜거나 창 쪽을 바라봐 주세요",
    );
    expect(evaluateCamera({ ...base, luma: null, poses: [sidePose()], view: "side" }).id).toBe("ok");
  });

  it("발이 안 보이거나 머리가 잘리면 두 걸음 뒤로", () => {
    const noFeet = sidePose().map((l, i) => (i === 27 || i === 28 ? { ...l, visibility: 0.1 } : l));
    expect(evaluateCamera({ ...base, poses: [noFeet], view: "side" }).message).toBe("두 걸음 뒤로 가 주세요");
    const feetOut = sidePose().map((l, i) => (i === 27 || i === 28 ? { ...l, y: 1.05 } : l));
    expect(evaluateCamera({ ...base, poses: [feetOut], view: "side" }).id).toBe("body_cut");
    const noHead = withNose(sidePose(), { x: 0.3, y: -0.02, visibility: 0.9 });
    expect(evaluateCamera({ ...base, poses: [noHead], view: "side" }).id).toBe("body_cut");
  });

  it("방향이 다름: 옆 운동에서 정면, 앞 운동에서 옆", () => {
    expect(evaluateCamera({ ...base, poses: [frontPose()], view: "side" }).message).toBe(
      "오른쪽 어깨가 카메라를 향하게 서 주세요",
    );
    expect(evaluateCamera({ ...base, poses: [sidePose()], view: "front" }).message).toBe(CHECK_MESSAGES.wrong_direction_front);
  });

  it("옆모습에서 먼 쪽 어깨가 안 보이면 방향은 맞는 것으로 본다", () => {
    const hidden = sidePose().map((l, i) => (i === 12 ? { ...l, visibility: 0.1 } : l));
    expect(evaluateCamera({ ...base, poses: [hidden], view: "side" }).id).toBe("ok");
  });

  it("어깨 비율", () => {
    expect(shoulderRatio(frontPose(), 1280, 720)).toBeCloseTo(120 / 200, 6);
    expect(shoulderRatio(sidePose(), 1280, 720)).toBeCloseTo(0, 6);
    const flat = frontPose().map((l, i) => (i === 23 || i === 24 ? { ...l, y: frontPose()[11]!.y, x: (frontPose()[11]!.x + frontPose()[12]!.x) / 2 } : l));
    expect(shoulderRatio(flat, 1280, 720)).toBeNull();
    expect(shoulderRatio([], 1280, 720)).toBeNull();
  });
});

describe("ReadinessTracker", () => {
  const ok: CameraCheckResult = { id: "ok", message: CHECK_MESSAGES.ok };
  const dark: CameraCheckResult = { id: "dark", message: CHECK_MESSAGES.dark };
  const cut: CameraCheckResult = { id: "body_cut", message: CHECK_MESSAGES.body_cut };

  it("통과 상태가 2초 이어지면 준비 완료", () => {
    const t = new ReadinessTracker();
    expect(t.push(0, ok)).toMatchObject({ ready: false, changed: true });
    expect(t.push(1999, ok).ready).toBe(false);
    expect(t.push(2000, ok)).toMatchObject({ ready: true, okForMs: 2000, changed: false });
  });

  it("중간에 문제가 생기면 2초를 다시 센다", () => {
    const t = new ReadinessTracker();
    t.push(0, ok);
    t.push(1500, cut);
    expect(t.push(3000, ok).ready).toBe(false);
    expect(t.push(5000, ok).ready).toBe(true);
  });

  it("문제 안내는 0.5초 이어질 때만 바꾸고, 통과는 바로 보여준다", () => {
    const t = new ReadinessTracker();
    t.push(0, dark);
    expect(t.push(100, cut)).toMatchObject({ changed: false, shown: dark });
    expect(t.push(400, cut).changed).toBe(false);
    expect(t.push(600, cut)).toMatchObject({ changed: true, shown: cut });
    expect(t.push(650, cut).changed).toBe(false);
    expect(t.push(700, ok)).toMatchObject({ changed: true, shown: ok });
  });

  it("잠깐 바뀌었다 돌아오면 바꾸지 않는다", () => {
    const t = new ReadinessTracker();
    t.push(0, dark);
    t.push(100, cut);
    t.push(200, dark);
    expect(t.push(700, cut).changed).toBe(false);
    t.reset();
    expect(t.push(800, cut).changed).toBe(true);
  });
});

describe("meanLuma", () => {
  it("흰색 255, 검은색 0, 비어 있으면 0", () => {
    expect(meanLuma([255, 255, 255, 255, 255, 255, 255, 255])).toBeCloseTo(255, 6);
    expect(meanLuma([0, 0, 0, 255])).toBe(0);
    expect(meanLuma([])).toBe(0);
  });
});
