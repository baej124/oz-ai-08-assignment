// 운동 흐름(DESIGN 6장 /workout/camera → /workout/run, 7.2, 7.3):
// 카메라 준비 → 준비 자세 → 기준 측정 3회 → 운동 → (세트 사이 휴식) → … → 결과.
// 중지는 한 번에 멈추고 이유를 고른다. "아파요"를 고르면 운동을 끝내고 상담을 권한다(다시 시작을 권하지 않는다).
// 저장은 저장 대기열로 보내므로 연결이 끊겨도 운동은 계속된다.
import { useCallback, useEffect, useRef, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router";
import { api, ApiError, errorMessage, type Me, type SessionOut, type StopReason } from "../../../api/client";
import { useOnline } from "../../../app/hooks";
import { getOutbox, getVoice, queryClient } from "../../../app/runtime";
import { ENGINE_VERSION } from "../../../engine/version";
import { getExercise } from "../../../exercises";
import type { PoseResult } from "../../../pose/poseClient";
import { usePoseInput } from "../../../pose/usePoseInput";
import { MEDICAL_NOTICE } from "../../../ui/ui";
import { clearPlan, loadPlan, nextPosition, type Position, type WorkoutPlan } from "../plan";
import { WorkoutController, type StageView } from "../stage/workoutController";
import { WorkoutStage } from "../stage/WorkoutStage";
import "../stage/stage.css";
import { RepFeatureBuffer } from "../../../engine/repFeatureBuffer";
import { ExerciseRecorder } from "./recorder";
import { RestView, StopDialog } from "./StageParts";

type Phase = "starting" | "active" | "rest" | "stopping" | "pain" | "error";

export const PAIN_TEXT = "운동을 끝냈어요. 아픈 곳이 계속되면 의사와 상담해 주세요.";

export function WorkoutPage({ me }: { me: Me }) {
  const [plan] = useState<WorkoutPlan | null>(loadPlan);
  if (!plan) return <Navigate to="/" replace />;
  return <Workout me={me} plan={plan} />;
}

function Workout({ me, plan }: { me: Me; plan: WorkoutPlan }) {
  const navigate = useNavigate();
  const online = useOnline();
  const outbox = getOutbox(me.id);
  const [{ coach }] = useState(getVoice);

  const [phase, setPhase] = useState<Phase>("starting");
  const [error, setError] = useState<unknown>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [pos, setPos] = useState<Position>({ item: 0, set: 0 });
  // 화면 상태는 운동(pos.item)마다 따로 둔다. 운동이 바뀌면 이전 운동의 화면은 보이지 않는다.
  const [shown, setShown] = useState<{ item: number; v: StageView } | null>(null);
  const [loweredItem, setLoweredItem] = useState<number | null>(null);
  const resumeToRef = useRef<Phase>("active");

  const controllerRef = useRef<WorkoutController | null>(null);
  const recorderRef = useRef<ExerciseRecorder | null>(null);
  const featureRef = useRef<RepFeatureBuffer | null>(null);
  const consumingRef = useRef(false);
  const lastTmsRef = useRef(0);
  const startedRef = useRef(false);
  const stageRef = useRef<StageView["stage"] | null>(null);

  const item = plan.items[pos.item];
  const def = item ? getExercise(item.exerciseId) : null;
  const next = nextPosition(plan, pos);

  // 세션 시작(한 번만)
  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    api<SessionOut>("/sessions", { method: "POST", body: { engine_version: ENGINE_VERSION } }).then(
      (s) => {
        setSessionId(s.id);
        setPhase("active");
      },
      (e: unknown) => {
        setError(e);
        setPhase("error");
      },
    );
  }, []);

  // 운동이 바뀔 때마다 새 측정 흐름과 기록기
  useEffect(() => {
    if (!sessionId || !def || !item) return;
    controllerRef.current = new WorkoutController(def, coach, item.reps);
    featureRef.current = new RepFeatureBuffer(def.id);
    recorderRef.current = new ExerciseRecorder(sessionId, def, outbox, undefined, featureRef.current);
    stageRef.current = null;
    consumingRef.current = true;
    coach.updateSettings(plan.voice);
    // pos.set은 바뀌어도 같은 흐름을 쓴다. 운동(pos.item)이 바뀔 때만 만든다.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sessionId, pos.item]);

  const finishSession = useCallback(
    (stop: StopReason | null) => {
      const c = controllerRef.current;
      const r = recorderRef.current;
      consumingRef.current = false;
      coach.stop();
      if (c && r) r.handle(c.finish(lastTmsRef.current), lastTmsRef.current);
      if (sessionId) {
        outbox.enqueue({ kind: "finish", sessionId, stop });
        void outbox.flush();
      }
      clearPlan();
      void queryClient.invalidateQueries({ queryKey: ["me", "trends"] });
      if (stop === "pain") setPhase("pain");
      else if (sessionId) navigate(`/sessions/${sessionId}`, { replace: true });
    },
    [coach, navigate, outbox, sessionId],
  );

  const onSetDone = useCallback(() => {
    consumingRef.current = false;
    if (next) setPhase("rest");
    else finishSession(null);
  }, [finishSession, next]);

  const onResult = useCallback(
    (r: PoseResult, luma: number | null) => {
      const c = controllerRef.current;
      if (!consumingRef.current || !c) return;
      lastTmsRef.current = r.tMs;
      featureRef.current?.push(r.tMs, r.world?.[0]);
      const v = c.push({ tMs: r.tMs, width: r.width, height: r.height, poses: r.poses, luma });
      recorderRef.current?.handle(v.events, r.tMs);
      if (stageRef.current !== v.stage) {
        stageRef.current = v.stage;
        if (v.stage === "workout") navigate("/workout/run", { replace: true });
      }
      setShown({ item: pos.item, v });
      if (v.setDone) onSetDone();
    },
    [navigate, onSetDone, pos.item],
  );

  const input = usePoseInput(phase === "active" || phase === "rest" || phase === "stopping", onResult);

  const resume = useCallback(() => {
    if (!next) return;
    const c = controllerRef.current;
    if (next.item === pos.item && c) {
      c.startNextSet();
      recorderRef.current?.nextSet(c.target);
      consumingRef.current = true;
    } else {
      navigate("/workout/camera", { replace: true });
    }
    setPos(next);
    setPhase("active");
  }, [navigate, next, pos.item]);

  const onStop = useCallback(() => {
    if (phase !== "active" && phase !== "rest") return;
    resumeToRef.current = phase;
    consumingRef.current = false;
    coach.stop();
    setPhase("stopping");
  }, [coach, phase]);

  const continueAfterStop = () => {
    // 쉬는 중에 멈췄으면 쉬는 화면으로 돌아간다.
    consumingRef.current = resumeToRef.current === "active";
    setPhase(resumeToRef.current);
  };

  if (phase === "error") {
    const consent = error instanceof ApiError && error.code === "consent_required";
    return (
      <main className="page page-narrow">
        <h1>운동을 시작하지 못했어요</h1>
        <p role="alert">{errorMessage(error)}</p>
        {consent ? <Link to="/welcome">동의하러 가기</Link> : <Link to="/">오늘 화면으로 돌아가기</Link>}
      </main>
    );
  }

  if (phase === "pain") {
    return (
      <main className="page page-narrow">
        <h1>운동을 멈췄어요</h1>
        <p className="banner banner-stop" role="alert">
          {PAIN_TEXT}
        </p>
        <p>{MEDICAL_NOTICE}</p>
        {sessionId && <Link to={`/sessions/${sessionId}`}>오늘 기록 보기</Link>}{" "}
        <Link to="/">오늘 화면으로</Link>
      </main>
    );
  }

  const view = shown?.item === pos.item ? shown.v : null;
  const targetLowered = loweredItem === pos.item;
  const check = view?.stage === "check" || view === null;
  const running = view?.phase === "running";
  const cue = phase === "starting" ? "준비하고 있어요" : check ? (view?.check?.message ?? "카메라를 켜고 있어요") : (view?.cue ?? null);
  const alert = input.message ?? (input.slow ? "이 기기에서는 측정이 느려요. 다른 프로그램을 닫거나 다른 기기를 써 주세요." : null) ?? view?.alert ?? null;
  const caption = item && item.sets > 1 && !check ? `${view?.countCaption ?? ""} · ${pos.set + 1}/${item.sets}세트` : (view?.countCaption ?? null);

  return (
    <WorkoutStage
      videoRef={input.videoRef}
      aspect={input.aspect}
      mirrored={input.mirrored}
      arc={view?.arc ?? null}
      metric={def?.signal.metric ?? "knee_flexion"}
      side={view?.side ?? null}
      landmarks={view?.landmarks ?? null}
      showSkeleton={plan.skeleton || check}
      count={phase === "rest" ? "" : (view?.count ?? "")}
      countCaption={caption}
      cue={phase === "rest" ? null : cue}
      alert={alert}
      cameraOn={input.cameraOn}
      onStop={onStop}
    >
      <div className="stage-top-left-extra">
        {def && <span className="stage-exercise">{def.name}</span>}
        {!online && (
          <span className="stage-net" role="status">
            연결 끊김 · 이 기기에 보관 중
          </span>
        )}
      </div>
      {running && phase === "active" && (
        <div className="stage-target">
          {!targetLowered ? (
            <button
              type="button"
              className="stage-small-btn"
              onClick={() => {
                controllerRef.current?.lowerTarget();
                setLoweredItem(pos.item);
              }}
            >
              목표 낮추기
            </button>
          ) : (
            <button
              type="button"
              className="stage-small-btn"
              onClick={() => {
                controllerRef.current?.restoreTarget();
                setLoweredItem(null);
              }}
            >
              처음 목표로
            </button>
          )}
        </div>
      )}
      {input.status === "paused" && (
        <button type="button" className="stage-small-btn stage-restart" onClick={input.restart}>
          카메라 다시 켜기
        </button>
      )}
      {phase === "rest" && next && (
        <RestView
          seconds={plan.restS}
          nextLabel={`${plan.items[next.item] ? getExercise(plan.items[next.item]?.exerciseId as string).name : ""} ${next.set + 1}세트`}
          onDone={resume}
        />
      )}
      <StopDialog open={phase === "stopping"} onReason={finishSession} onContinue={continueAfterStop} />
    </WorkoutStage>
  );
}
