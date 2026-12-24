// 자동 시험용 관절 좌표 기록 만들기: 옆모습 스쿼트(합성). 실제 사람의 기록이 아니다.
// 흐름: 서 있기(카메라 확인 2초 + 준비 자세 2초) → 기준 측정 3회 → 운동 N회 → 서 있기.
import { sidePosePx, toFrame } from "../../engine/testing/poses";
import type { Landmark } from "../../engine/types";
import { encodeLandmarks, RECORDING_FORMAT, type PoseRecording } from "../replay";

const FPS = 20;
const WIDTH = 1280;
const HEIGHT = 720;
const STAND_DEG = 10;
const DEPTH_DEG = 95;
const REP_S = 2.5;
const PAUSE_S = 1;

const bump = (u: number) => 0.5 * (1 - Math.cos(2 * Math.PI * u));

/** 옆모습 자세. 카메라 확인을 통과하도록 코를 어깨 앞 위쪽에 둔다. */
function pose(kneeDeg: number): Landmark[] {
  const f = toFrame(0, sidePosePx({ kneeFlexionDeg: kneeDeg }), { width: WIDTH, height: HEIGHT });
  const lms = [...(f.landmarks ?? [])];
  const sh = lms[11] ?? { x: 0.3, y: 0.3 };
  lms[0] = { x: sh.x + 0.02, y: sh.y - 0.12, visibility: 0.95 };
  return lms;
}

export function makeSquatRecording(reps = 10): PoseRecording {
  const frames: PoseRecording["frames"] = [];
  let t = 0;
  const run = (durS: number, deg: (u: number) => number) => {
    const n = Math.round(durS * FPS);
    for (let i = 0; i < n; i++) {
      frames.push({ t: Math.round(t), poses: [encodeLandmarks(pose(deg(i / n)))] });
      t += 1000 / FPS;
    }
  };
  run(5.5, () => STAND_DEG);
  for (let i = 0; i < 3 + reps; i++) {
    run(REP_S, (u) => STAND_DEG + (DEPTH_DEG - STAND_DEG) * bump(u));
    run(PAUSE_S, () => STAND_DEG);
  }
  run(2, () => STAND_DEG);
  return {
    format: RECORDING_FORMAT,
    description: `합성 옆모습 스쿼트: 서 있기 5.5초, 기준 측정 3회와 운동 ${reps}회(무릎 굽힘 ${STAND_DEG}°→${DEPTH_DEG}°, 한 번 ${REP_S}초, 쉼 ${PAUSE_S}초), ${FPS} fps. 실제 사람의 기록이 아니다.`,
    width: WIDTH,
    height: HEIGHT,
    landmarkCount: 33,
    frames,
  };
}
