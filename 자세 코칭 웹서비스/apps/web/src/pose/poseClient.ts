// 화면 쪽 자세 추정 연결. 영상의 새 프레임마다(requestVideoFrameCallback) 추론이 비어 있으면 보내고,
// 처리 중이면 그 프레임을 버린다. 시간은 영상 프레임의 시각을 쓴다(SPEC 7.1).
import type { WorldPoint } from "../engine/repFeatureBuffer";
import type { Landmark } from "../engine/types";
import { modelUrl, WASM_BASE, type Delegate, type FromWorker, type ModelVariant, type ToWorker } from "./protocol";
import { BusyGate, RecentValues, RollingRate } from "./stats";

export interface PoseResult {
  tMs: number;
  width: number;
  height: number;
  poses: Landmark[][];
  /** 사람별 월드 좌표. 녹화 파일 재생에는 없다. */
  world?: WorldPoint[][];
  inferMs: number;
  /** 프레임을 잡은 순간부터 결과를 받을 때까지(ms) */
  latencyMs: number;
}

export interface PoseEstimatorOptions {
  variant: ModelVariant;
  /** 여러 사람 확인을 위해 2명까지 찾는다 */
  numPoses?: number;
  delegate?: Delegate;
  onResult: (r: PoseResult) => void;
  onError?: (message: string, fatal: boolean) => void;
}

export interface PoseStats {
  fps: number;
  inferP50: number | null;
  inferP95: number | null;
  latencyP50: number | null;
  latencyP95: number | null;
  sent: number;
  dropped: number;
  delegate: Delegate | null;
}

/** 영상 프레임 메타데이터에서 시각(ms). 카메라는 captureTime, 녹화 파일은 mediaTime */
export function frameTimeMs(meta: { mediaTime: number; captureTime?: number }, mode: "camera" | "file"): number {
  if (mode === "camera" && meta.captureTime !== undefined) return meta.captureTime;
  return meta.mediaTime * 1000;
}

export class PoseEstimator {
  private readonly worker: Worker;
  private readonly gate = new BusyGate();
  private readonly fps = new RollingRate(2000);
  private readonly infer = new RecentValues();
  private readonly latency = new RecentValues();
  private readonly captureAt = new Map<number, number>();
  private nextId = 1;
  private video: HTMLVideoElement | null = null;
  private mode: "camera" | "file" = "camera";
  private rvfcHandle: number | null = null;
  private delegate: Delegate | null = null;
  private disposed = false;
  readonly ready: Promise<Delegate>;

  constructor(private readonly o: PoseEstimatorOptions) {
    this.worker = new Worker(new URL("./poseWorker.ts", import.meta.url), { type: "module", name: "pose" });
    this.ready = new Promise((resolve, reject) => {
      this.worker.onmessage = (e: MessageEvent<FromWorker>) => {
        const msg = e.data;
        if (msg.type === "ready") {
          this.delegate = msg.delegate;
          resolve(msg.delegate);
        } else if (msg.type === "error") {
          this.o.onError?.(msg.message, msg.fatal);
          if (msg.fatal) reject(new Error(msg.message));
        } else {
          this.onResult(msg);
        }
      };
      this.worker.onerror = (e) => {
        this.o.onError?.(e.message || "자세 추정 Worker를 시작하지 못했습니다.", true);
        reject(new Error(e.message));
      };
    });
    this.send({
      type: "init",
      wasmBase: WASM_BASE,
      modelUrl: modelUrl(o.variant),
      numPoses: o.numPoses ?? 2,
      delegate: o.delegate ?? "GPU",
    });
  }

  private send(msg: ToWorker, transfer: Transferable[] = []): void {
    this.worker.postMessage(msg, transfer);
  }

  attach(video: HTMLVideoElement, mode: "camera" | "file"): void {
    this.detach();
    this.video = video;
    this.mode = mode;
    const loop = (now: number, meta: VideoFrameCallbackMetadata) => {
      if (this.video !== video || this.disposed) return;
      this.rvfcHandle = video.requestVideoFrameCallback(loop);
      if (this.delegate === null || !this.gate.tryAcquire()) return;
      const id = this.nextId++;
      const tMs = frameTimeMs(meta, mode);
      this.captureAt.set(id, now);
      createImageBitmap(video).then(
        (bitmap) => {
          if (this.disposed) {
            bitmap.close();
            return;
          }
          this.send({ type: "frame", id, tMs, bitmap }, [bitmap]);
        },
        () => {
          this.captureAt.delete(id);
          this.gate.release();
        },
      );
    };
    this.rvfcHandle = video.requestVideoFrameCallback(loop);
  }

  detach(): void {
    if (this.video && this.rvfcHandle !== null) this.video.cancelVideoFrameCallback(this.rvfcHandle);
    this.video = null;
    this.rvfcHandle = null;
  }

  private onResult(msg: Extract<FromWorker, { type: "result" }>): void {
    this.gate.release();
    const now = performance.now();
    const at = this.captureAt.get(msg.id);
    this.captureAt.delete(msg.id);
    const latencyMs = at === undefined ? 0 : now - at;
    this.fps.push(now);
    this.infer.push(msg.inferMs);
    this.latency.push(latencyMs);
    if (this.disposed) return;
    this.o.onResult({
      tMs: msg.tMs,
      width: msg.width,
      height: msg.height,
      poses: msg.poses,
      ...(msg.world ? { world: msg.world } : {}),
      inferMs: msg.inferMs,
      latencyMs,
    });
  }

  get modeName(): "camera" | "file" {
    return this.mode;
  }

  stats(): PoseStats {
    return {
      fps: this.fps.rate(performance.now()),
      inferP50: this.infer.percentile(50),
      inferP95: this.infer.percentile(95),
      latencyP50: this.latency.percentile(50),
      latencyP95: this.latency.percentile(95),
      sent: this.gate.sent,
      dropped: this.gate.dropped,
      delegate: this.delegate,
    };
  }

  dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.detach();
    this.send({ type: "close" });
    // 응답을 기다리지 않고 정리한다.
    setTimeout(() => this.worker.terminate(), 500);
  }
}
