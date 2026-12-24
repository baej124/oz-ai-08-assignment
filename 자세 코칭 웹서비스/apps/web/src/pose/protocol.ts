// 화면 ↔ 자세 추정 Worker 메시지. 영상 프레임은 기기 안(Worker)으로만 가고, 서버로 보내지 않는다.
import type { Landmark } from "../engine/types";

export type ModelVariant = "full" | "lite";
export type Delegate = "GPU" | "CPU";

export type ToWorker =
  | { type: "init"; wasmBase: string; modelUrl: string; numPoses: number; delegate: Delegate }
  | { type: "frame"; id: number; tMs: number; bitmap: ImageBitmap }
  | { type: "close" };

export type FromWorker =
  | { type: "ready"; delegate: Delegate; initMs: number }
  | {
      type: "result";
      id: number;
      tMs: number;
      width: number;
      height: number;
      poses: Landmark[][];
      inferMs: number;
    }
  | { type: "error"; message: string; fatal: boolean };

export function modelUrl(variant: ModelVariant): string {
  return `/mediapipe/models/pose_landmarker_${variant}.task`;
}

export const WASM_BASE = "/mediapipe/wasm";
