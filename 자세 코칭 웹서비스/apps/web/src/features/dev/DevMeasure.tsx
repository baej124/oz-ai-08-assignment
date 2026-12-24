// 개발용 측정 화면(/dev/measure). 개발 빌드에서만 불러온다(App.tsx).
// 카메라 또는 녹화 파일 → Worker 자세 추정 → 카메라 준비 확인 → 측정 엔진 → 운동 화면.
// 프레임 속도, 지연, 버린 프레임, 음성 시작 지연, 최근 10초 이동량을 함께 보여준다.
// 영상과 관절 좌표는 이 기기 안에서만 쓴다. 서버로 보내는 코드는 없다.
import { useCallback, useEffect, useRef, useState } from "react";
import type { SessionEvent } from "../../engine/session";
import { EXERCISES } from "../../exercises";
import { useCamera } from "../../pose/camera";
import { meanLuma } from "../../pose/cameraCheck";
import { PoseEstimator, type PoseResult, type PoseStats } from "../../pose/poseClient";
import type { Delegate, ModelVariant } from "../../pose/protocol";
import { createBrowserVoiceCoach } from "../../voice/browser";
import { WorkoutController, type StageView } from "../member/stage/workoutController";
import { WorkoutStage } from "../member/stage/WorkoutStage";
import "../member/stage/stage.css";
import "./dev.css";
import { SPARK_WINDOW_MS, Sparkline, type SparkPoint } from "./Sparkline";

type Source = "camera" | "file";

interface Config {
  exerciseId: string;
  source: Source;
  fileUrl: string | null;
  variant: ModelVariant;
  delegate: Delegate;
  totalReps: number;
  skeleton: boolean;
}

const LUMA_EVERY_MS = 500;
const LOG_MAX = 40;

function formatEvent(e: SessionEvent): string {
  const { type, ...rest } = e;
  return `${type} ${JSON.stringify(rest, (_k, v: unknown) => (typeof v === "number" ? Math.round(v * 100) / 100 : v))}`;
}

const ms = (v: number | null) => (v === null ? "–" : `${v.toFixed(0)} ms`);
const num = (v: number | null, digits = 1) => (v === null ? "–" : v.toFixed(digits));

function initialConfig(): Config {
  const video = new URLSearchParams(window.location.search).get("video");
  return {
    exerciseId: EXERCISES.has("squat") ? "squat" : ([...EXERCISES.keys()][0] ?? ""),
    source: video ? "file" : "camera",
    fileUrl: video,
    variant: "full",
    delegate: "GPU",
    totalReps: 10,
    skeleton: false,
  };
}

export default function DevMeasure() {
  const [cfg, setCfg] = useState<Config>(initialConfig);
  const [running, setRunning] = useState(false);
  const [modelReady, setModelReady] = useState(false);
  const [status, setStatus] = useState("");
  const [view, setView] = useState<StageView | null>(null);
  const [stats, setStats] = useState<PoseStats | null>(null);
  const [log, setLog] = useState<string[]>([]);
  const [points, setPoints] = useState<SparkPoint[]>([]);
  const [aspect, setAspect] = useState(16 / 9);
  const [voiceCtl] = useState(createBrowserVoiceCoach);
  const [voiceOpts, setVoiceOpts] = useState({ voice: true, effects: true });

  const videoRef = useRef<HTMLVideoElement>(null);
  const estimatorRef = useRef<PoseEstimator | null>(null);
  const controllerRef = useRef<WorkoutController | null>(null);
  const lumaRef = useRef<{ at: number; value: number | null; canvas: HTMLCanvasElement | null }>({ at: -Infinity, value: null, canvas: null });
  const lastTmsRef = useRef(0);

  const def = EXERCISES.get(cfg.exerciseId);
  const cam = useCamera(running && cfg.source === "camera");
  const camStream = cam.state.status === "on" ? cam.state.stream : null;

  const addLog = useCallback((lines: string[]) => {
    if (lines.length) setLog((l) => [...lines.reverse(), ...l].slice(0, LOG_MAX));
  }, []);

  useEffect(() => {
    voiceCtl.coach.updateSettings(voiceOpts);
  }, [voiceCtl, voiceOpts]);

  /** 영상 일부를 줄여 평균 밝기를 잰다(0.5초마다) */
  const sampleLuma = useCallback((now: number): number | null => {
    const s = lumaRef.current;
    const v = videoRef.current;
    if (!v || now - s.at < LUMA_EVERY_MS || v.readyState < 2) return s.value;
    s.at = now;
    s.canvas ??= document.createElement("canvas");
    s.canvas.width = 32;
    s.canvas.height = 18;
    const ctx = s.canvas.getContext("2d", { willReadFrequently: true });
    if (!ctx) return s.value;
    ctx.drawImage(v, 0, 0, 32, 18);
    s.value = meanLuma(ctx.getImageData(0, 0, 32, 18).data);
    return s.value;
  }, []);

  const onResult = useCallback(
    (r: PoseResult) => {
      const c = controllerRef.current;
      if (!c) return;
      lastTmsRef.current = r.tMs;
      const v = c.push({ tMs: r.tMs, width: r.width, height: r.height, poses: r.poses, luma: sampleLuma(performance.now()) });
      setView(v);
      setPoints((p) => {
        const next = p.length && r.tMs < (p.at(-1)?.tMs ?? 0) ? [] : p.filter((x) => x.tMs >= r.tMs - SPARK_WINDOW_MS);
        next.push({ tMs: r.tMs, d: v.d });
        return next;
      });
      addLog(v.events.map(formatEvent));
    },
    [addLog, sampleLuma],
  );

  // 자세 추정 Worker: 시작할 때 만들고 멈추면 닫는다.
  useEffect(() => {
    if (!running) return;
    const est = new PoseEstimator({
      variant: cfg.variant,
      delegate: cfg.delegate,
      onResult,
      onError: (message, fatal) => setStatus(`${fatal ? "오류" : "경고"}: ${message}`),
    });
    estimatorRef.current = est;
    est.ready.then(
      (d) => {
        setStatus(`모델 준비됨 (${d})`);
        setModelReady(true);
      },
      (e: unknown) => setStatus(`모델을 불러오지 못했습니다: ${e instanceof Error ? e.message : String(e)}`),
    );
    const timer = window.setInterval(() => setStats(est.stats()), 500);
    return () => {
      window.clearInterval(timer);
      est.dispose();
      estimatorRef.current = null;
      setModelReady(false);
    };
  }, [running, cfg.variant, cfg.delegate, onResult]);

  // 영상 입력 연결
  useEffect(() => {
    const v = videoRef.current;
    if (!running || !v) return;
    if (cfg.source === "camera") {
      if (!camStream) return;
      v.srcObject = camStream;
    } else {
      if (!cfg.fileUrl) return;
      v.srcObject = null;
      v.src = cfg.fileUrl;
    }
    const onMeta = () => v.videoWidth && setAspect(v.videoWidth / v.videoHeight);
    v.addEventListener("loadedmetadata", onMeta);
    v.play().catch((e: unknown) => setStatus(`영상을 재생하지 못했습니다: ${e instanceof Error ? e.message : String(e)}`));
    return () => {
      v.removeEventListener("loadedmetadata", onMeta);
      v.pause();
      v.srcObject = null;
      v.removeAttribute("src");
      v.load();
    };
  }, [running, cfg.source, cfg.fileUrl, camStream]);

  // 모델이 준비되면 영상 프레임을 넘기기 시작한다.
  useEffect(() => {
    const v = videoRef.current;
    const est = estimatorRef.current;
    if (!running || !modelReady || !v || !est) return;
    est.attach(v, cfg.source);
    return () => est.detach();
  }, [running, modelReady, cfg.source]);

  const stop = useCallback(() => {
    const c = controllerRef.current;
    if (c) addLog(c.finish(lastTmsRef.current).map(formatEvent));
    controllerRef.current = null;
    voiceCtl.coach.stop();
    setRunning(false);
  }, [addLog, voiceCtl]);

  // 파일이 끝나면 세트를 끝낸다.
  useEffect(() => {
    const v = videoRef.current;
    if (!running || !v || cfg.source !== "file") return;
    v.addEventListener("ended", stop);
    return () => v.removeEventListener("ended", stop);
  }, [running, cfg.source, stop]);

  const start = () => {
    if (!def) return;
    voiceCtl.sounds.unlock();
    controllerRef.current = new WorkoutController(def, voiceCtl.coach, cfg.totalReps);
    lumaRef.current.value = null;
    setView(null);
    setPoints([]);
    setLog([]);
    setStatus(`모델(${cfg.variant})을 불러오는 중`);
    setRunning(true);
  };

  const soundCheck = () => {
    voiceCtl.sounds.unlock();
    voiceCtl.coach.say("info", "소리가 잘 들리나요");
    voiceCtl.coach.reach();
    setStatus(`소리 확인: "소리가 잘 들리나요" (${voiceCtl.coach.mode === "speech" ? voiceCtl.coach.voiceName : "한국어 음성 없음 → 효과음"})`);
  };

  const onFile = (file: File | undefined) => {
    if (!file) return;
    if (cfg.fileUrl?.startsWith("blob:")) URL.revokeObjectURL(cfg.fileUrl);
    setCfg({ ...cfg, source: "file", fileUrl: URL.createObjectURL(file) });
  };

  if (!running) {
    return (
      <main className="dev-setup">
        <h1>개발용 측정 화면</h1>
        <p className="dev-note">개발 빌드 전용. 영상과 관절 좌표는 이 브라우저 안에서만 씁니다.</p>
        <label>
          운동
          <select value={cfg.exerciseId} onChange={(e) => setCfg({ ...cfg, exerciseId: e.target.value })}>
            {[...EXERCISES.values()].map((d) => (
              <option key={d.id} value={d.id}>
                {d.name} ({d.id}, {d.view === "side" ? "옆모습" : "앞모습"}){d.reviewed ? "" : " · 검토 전"}
              </option>
            ))}
          </select>
        </label>
        <fieldset>
          <legend>입력</legend>
          <label>
            <input type="radio" checked={cfg.source === "camera"} onChange={() => setCfg({ ...cfg, source: "camera" })} /> 카메라
          </label>
          <label>
            <input type="radio" checked={cfg.source === "file"} onChange={() => setCfg({ ...cfg, source: "file" })} /> 녹화 파일
          </label>
          {cfg.source === "file" && (
            <input type="file" accept="video/*" onChange={(e) => onFile(e.target.files?.[0])} aria-label="녹화 파일 고르기" />
          )}
          {cfg.source === "file" && cfg.fileUrl && <p className="dev-note">파일: {cfg.fileUrl.startsWith("blob:") ? "선택한 파일" : cfg.fileUrl}</p>}
        </fieldset>
        <fieldset>
          <legend>모델</legend>
          {(["full", "lite"] as const).map((m) => (
            <label key={m}>
              <input type="radio" checked={cfg.variant === m} onChange={() => setCfg({ ...cfg, variant: m })} /> {m}
            </label>
          ))}
          {(["GPU", "CPU"] as const).map((m) => (
            <label key={m}>
              <input type="radio" checked={cfg.delegate === m} onChange={() => setCfg({ ...cfg, delegate: m })} /> {m}
            </label>
          ))}
        </fieldset>
        <label>
          세트 목표 횟수
          <input
            type="number"
            min={1}
            max={50}
            value={cfg.totalReps}
            onChange={(e) => setCfg({ ...cfg, totalReps: Math.max(1, Number(e.target.value) || 1) })}
          />
        </label>
        <label>
          <input type="checkbox" checked={cfg.skeleton} onChange={(e) => setCfg({ ...cfg, skeleton: e.target.checked })} /> 뼈대 선 보기
        </label>
        <label>
          <input type="checkbox" checked={voiceOpts.voice} onChange={(e) => setVoiceOpts({ ...voiceOpts, voice: e.target.checked })} /> 음성
        </label>
        <label>
          <input type="checkbox" checked={voiceOpts.effects} onChange={(e) => setVoiceOpts({ ...voiceOpts, effects: e.target.checked })} /> 효과음
        </label>
        <div className="dev-actions">
          <button type="button" onClick={soundCheck}>
            소리 확인
          </button>
          <button type="button" onClick={start} disabled={!def || (cfg.source === "file" && !cfg.fileUrl)}>
            시작
          </button>
        </div>
        {status && <p className="dev-note">{status}</p>}
        {log.length > 0 && (
          <>
            <h2>지난 기록</h2>
            <ol className="dev-log">
              {log.map((l, i) => (
                <li key={i}>{l}</li>
              ))}
            </ol>
          </>
        )}
      </main>
    );
  }

  const check = view?.stage === "check";
  const camError = cam.state.status === "error" ? cam.state.message : null;
  const camPaused = cam.state.status === "paused";

  return (
    <WorkoutStage
      videoRef={videoRef}
      aspect={aspect}
      mirrored={cfg.source === "camera"}
      arc={view?.arc ?? null}
      metric={def?.signal.metric ?? "knee_flexion"}
      side={view?.side ?? null}
      landmarks={view?.landmarks ?? null}
      showSkeleton={cfg.skeleton || check}
      count={view?.count ?? ""}
      countCaption={view?.countCaption ?? null}
      cue={check ? (view.check?.message ?? null) : (view?.cue ?? null)}
      alert={camError ?? view?.alert ?? null}
      cameraOn={cfg.source === "camera" && camStream !== null}
      onStop={stop}
    >
      <aside className="dev-panel" aria-label="측정 값">
        <div>{status}</div>
        {camPaused && (
          <button type="button" onClick={cam.restart}>
            카메라 다시 켜기
          </button>
        )}
        <dl>
          <dt>FPS</dt>
          <dd>{num(stats?.fps ?? null)}</dd>
          <dt>추론 p50 / p95</dt>
          <dd>
            {ms(stats?.inferP50 ?? null)} / {ms(stats?.inferP95 ?? null)}
          </dd>
          <dt>지연 p50 / p95</dt>
          <dd>
            {ms(stats?.latencyP50 ?? null)} / {ms(stats?.latencyP95 ?? null)}
          </dd>
          <dt>보냄 / 버림</dt>
          <dd>
            {stats?.sent ?? 0} / {stats?.dropped ?? 0}
          </dd>
          <dt>실행</dt>
          <dd>
            {stats?.delegate ?? "–"} · {cfg.variant}
          </dd>
          <dt>음성</dt>
          <dd>
            {voiceCtl.coach.mode === "speech" ? voiceCtl.coach.voiceName : "효과음 대체"} · 시작 p95{" "}
            {ms(voiceCtl.coach.startLatency.percentile(95))}
          </dd>
          <dt>단계</dt>
          <dd>
            {view?.stage === "check" ? `준비 확인 ${view.check?.id ?? ""} ${(view.okForMs / 1000).toFixed(1)}s` : `${view?.phase ?? "–"} · ${view?.state ?? "–"}`}
          </dd>
          <dt>d / 목표</dt>
          <dd>
            {num(view?.d ?? null, 3)} / {num(view?.target ?? null, 3)}
          </dd>
          <dt>쪽 · 안 보임</dt>
          <dd>
            {view?.side ?? "–"} · {view?.missing.join(", ") || "없음"}
          </dd>
          <dt>완전 / 부분 / 측정 못 함</dt>
          <dd>
            {view?.reps.full ?? 0} / {view?.reps.partial ?? 0} / {view?.reps.unmeasured ?? 0}
          </dd>
        </dl>
        <Sparkline points={points} target={view?.target ?? null} start={def ? def.rep.start : null} />
        <ol className="dev-log">
          {log.slice(0, 12).map((l, i) => (
            <li key={i}>{l}</li>
          ))}
        </ol>
      </aside>
    </WorkoutStage>
  );
}
