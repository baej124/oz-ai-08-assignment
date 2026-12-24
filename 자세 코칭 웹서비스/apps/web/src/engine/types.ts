// 측정 엔진의 입력 형식. 좌표는 MediaPipe와 같이 가로·세로를 각각 0~1로 정규화한 값이다.

export interface Landmark {
  readonly x: number;
  readonly y: number;
  readonly z?: number;
  /** 0~1. 없으면 보이는 것으로 본다. */
  readonly visibility?: number;
}

export interface PoseFrame {
  /** 영상 프레임의 시각(ms). 프레임 번호를 쓰지 않는다(SPEC 7.1). */
  readonly tMs: number;
  /** 영상의 가로·세로 픽셀. 각도 계산 전에 좌표에 곱한다(SPEC 7.2). */
  readonly width: number;
  readonly height: number;
  /** 33개 관절. 사람이 없으면 null */
  readonly landmarks: readonly Landmark[] | null;
}

export type Side = "left" | "right";
export type Joint = "shoulder" | "hip" | "knee" | "ankle" | "heel" | "foot_index";
export type View = "side" | "front";
