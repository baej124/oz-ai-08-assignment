// MediaPipe Pose 33개 관절 중 엔진이 쓰는 번호. "왼쪽"은 사람 기준이다.
import type { Joint, Side } from "./types";

export const POSE_LANDMARK_COUNT = 33;

export const JOINT_INDEX: Readonly<Record<Side, Readonly<Record<Joint, number>>>> = {
  left: { shoulder: 11, hip: 23, knee: 25, ankle: 27, heel: 29, foot_index: 31 },
  right: { shoulder: 12, hip: 24, knee: 26, ankle: 28, heel: 30, foot_index: 32 },
};

export const SIDES: readonly Side[] = ["left", "right"];

export function otherSide(side: Side): Side {
  return side === "left" ? "right" : "left";
}
