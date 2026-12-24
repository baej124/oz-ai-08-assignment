/// <reference lib="webworker" />
// 자세 추정 Worker. 화면이 멈추지 않도록 추론을 여기서 한다(SPEC 7.1).
// WASM과 모델은 이 서비스가 직접 제공하는 파일만 쓴다(CDN 없음). 결과 좌표도 화면으로만 돌려준다.
import { FilesetResolver, PoseLandmarker } from "@mediapipe/tasks-vision";
import type { Delegate, FromWorker, ToWorker } from "./protocol";
import { sameOriginOnly } from "./sameOrigin";

declare const self: DedicatedWorkerGlobalScope;

// MediaPipe가 외부로 보내는 사용 통계 요청을 막는다. fetch는 부를 때 찾으므로 모델을 만들기 전에 바꾸면 된다.
self.fetch = sameOriginOnly(self.fetch.bind(self), self.location.origin, (url) =>
  post({ type: "error", message: `외부 요청을 막았습니다: ${url}`, fatal: false }),
);

let landmarker: PoseLandmarker | null = null;
/** MediaPipe는 시각이 계속 늘어나야 한다. 시험 영상을 되감는 경우를 위해 따로 센다. */
let lastTs = -1;

function post(msg: FromWorker): void {
  self.postMessage(msg);
}

async function create(wasmBase: string, modelUrl: string, numPoses: number, delegate: Delegate): Promise<PoseLandmarker> {
  // useModule=true: 모듈 Worker에서는 importScripts를 쓸 수 없으므로 ES 모듈 로더를 쓴다.
  const fileset = await FilesetResolver.forVisionTasks(wasmBase, true);
  return PoseLandmarker.createFromOptions(fileset, {
    baseOptions: { modelAssetPath: modelUrl, delegate },
    runningMode: "VIDEO",
    numPoses,
    minPoseDetectionConfidence: 0.5,
    minPosePresenceConfidence: 0.5,
    minTrackingConfidence: 0.5,
    outputSegmentationMasks: false,
  });
}

async function init(msg: Extract<ToWorker, { type: "init" }>): Promise<void> {
  const started = performance.now();
  try {
    landmarker = await create(msg.wasmBase, msg.modelUrl, msg.numPoses, msg.delegate);
    post({ type: "ready", delegate: msg.delegate, initMs: performance.now() - started });
  } catch (err) {
    if (msg.delegate === "GPU") {
      // GPU를 쓸 수 없는 기기에서는 CPU로 다시 시도한다.
      try {
        landmarker = await create(msg.wasmBase, msg.modelUrl, msg.numPoses, "CPU");
        post({ type: "ready", delegate: "CPU", initMs: performance.now() - started });
        return;
      } catch (err2) {
        post({ type: "error", message: String(err2), fatal: true });
        return;
      }
    }
    post({ type: "error", message: String(err), fatal: true });
  }
}

function frame(msg: Extract<ToWorker, { type: "frame" }>): void {
  const { bitmap } = msg;
  try {
    if (!landmarker) throw new Error("모델이 아직 준비되지 않았습니다.");
    const ts = Math.max(msg.tMs, lastTs + 1);
    lastTs = ts;
    const started = performance.now();
    const res = landmarker.detectForVideo(bitmap, ts);
    const inferMs = performance.now() - started;
    const poses = res.landmarks.map((pose) => pose.map((l) => ({ x: l.x, y: l.y, z: l.z, visibility: l.visibility })));
    const world = res.worldLandmarks.map((pose) => pose.map((l) => ({ x: l.x, y: l.y, z: l.z })));
    post({ type: "result", id: msg.id, tMs: msg.tMs, width: bitmap.width, height: bitmap.height, poses, world, inferMs });
  } catch (err) {
    post({ type: "error", message: String(err), fatal: false });
    // 결과가 없어도 화면이 다음 프레임을 보낼 수 있게 빈 결과를 돌려준다.
    post({ type: "result", id: msg.id, tMs: msg.tMs, width: bitmap.width, height: bitmap.height, poses: [], inferMs: 0 });
  } finally {
    bitmap.close();
  }
}

self.onmessage = (e: MessageEvent<ToWorker>) => {
  const msg = e.data;
  switch (msg.type) {
    case "init":
      void init(msg);
      return;
    case "frame":
      frame(msg);
      return;
    case "close":
      landmarker?.close();
      landmarker = null;
      self.close();
      return;
  }
};
