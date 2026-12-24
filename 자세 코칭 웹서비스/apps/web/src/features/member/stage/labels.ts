// 운동 화면의 문구. 회원 화면은 "~해요"로 쓴다(DESIGN 9장).
import type { Joint } from "../../../engine/types";

/** 관절 이름과 뒤에 붙는 조사(이/가) */
export const JOINT_SUBJECT: Readonly<Record<Joint, string>> = {
  shoulder: "어깨가",
  hip: "엉덩이가",
  knee: "무릎이",
  ankle: "발목이",
  heel: "뒤꿈치가",
  foot_index: "발끝이",
};

export const JOINT_NAME: Readonly<Record<Joint, string>> = {
  shoulder: "어깨",
  hip: "엉덩이",
  knee: "무릎",
  ankle: "발목",
  heel: "뒤꿈치",
  foot_index: "발끝",
};

/** "무릎이 보이지 않아요". 여러 곳이면 가장 중요한 한 곳만 말한다(몸 아래쪽 관절부터). */
export function missingMessage(missing: readonly Joint[]): string | null {
  const order: Joint[] = ["knee", "ankle", "hip", "shoulder", "heel", "foot_index"];
  const first = order.find((j) => missing.includes(j));
  return first ? `${JOINT_SUBJECT[first]} 보이지 않아요` : null;
}

export const STAGE_TEXT = {
  calibrate: "편한 만큼만 움직여 주세요",
  readyHold: "바르게 서서 잠시 기다려 주세요",
  away: "화면으로 돌아오면 이어서 할게요",
  privacy: "영상은 저장하거나 보내지 않아요",
  recalibrate: "움직임 범위가 달라서 다시 잴게요",
  cameraOn: "카메라 켜짐",
  stop: "중지",
  countOf: (total: number) => `${total}회 중`,
} as const;
