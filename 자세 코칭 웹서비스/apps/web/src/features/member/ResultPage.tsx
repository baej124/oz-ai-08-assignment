// 운동 결과(DESIGN 7.4). 반복 하나를 작은 호 하나로 그리고, 종합 점수는 만들지 않는다.
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";
import type { Me } from "../../api/client";
import { useSessionDetail } from "../../api/queries";
import { useOutboxStatus } from "../../app/hooks";
import { getOutbox } from "../../app/runtime";
import { EXERCISES } from "../../exercises";
import { Empty, ErrorState, Loading, MedicalNotice } from "../../ui/ui";
import { COUNSEL_TEXT } from "./CheckPage";
import { PENDING_TEXT } from "./MemberLayout";
import { ReportSection } from "./ReportSection";
import { cueLine, formatPeak, headline, qualityLine, reachLine, STOP_TEXT, summarize, type ExerciseSummary, type RepResult } from "./summary";

const POLL_MS = 3000;

const RESULT_TEXT: Record<RepResult, string> = {
  full: "목표 범위까지 감",
  partial: "부분 반복",
  unmeasured: "측정 못 함",
};

// SPEC 3.1(단일 카메라 각도 오차 RMSE 약 9°), 7.6(5° 단위, 추정), 13장(임상 측정 도구를 대신하지 않음)
const LIMIT_TEXT: Record<ExerciseSummary["unit"], string> = {
  deg: "카메라 한 대로 잰 추정값이라 실제와 10° 안팎으로 다를 수 있어요. 의료용 측정을 대신하지 않아요.",
  ratio: "카메라 한 대로 잰 추정값이라 실제와 다를 수 있어요. 의료용 측정을 대신하지 않아요.",
};

/** 반복 하나의 작은 호. 채운 호 = 목표 도달, 빈 호 = 부분 반복, 점 = 측정 못 함(흑백에서도 구분된다) */
function RepMark({ result }: { result: RepResult }) {
  if (result === "unmeasured") {
    return (
      <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
        <circle cx="12" cy="16" r="3" fill="currentColor" />
      </svg>
    );
  }
  const d = "M3 16.5 A9 9 0 0 1 21 16.5";
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {result === "full" ? (
        <path d={`${d} Z`} fill="currentColor" stroke="currentColor" strokeWidth="2" strokeLinejoin="round" />
      ) : (
        <path d={d} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" />
      )}
    </svg>
  );
}

function ExerciseResult({ s }: { s: ExerciseSummary }) {
  const [picked, setPicked] = useState<{ set: number; seq: number } | null>(null);
  const pickedRep = picked ? s.sets[picked.set]?.reps.find((r) => r.seq === picked.seq) : undefined;

  return (
    <section className="result" aria-labelledby={`r-${s.exerciseId}`}>
      <h2 id={`r-${s.exerciseId}`}>{headline(s)}</h2>
      <p>{reachLine(s)}</p>

      <h3>움직임 범위</h3>
      {s.sets.length === 0 ? (
        <p>센 반복이 없어요.</p>
      ) : (
        <ol className="rep-sets">
          {s.sets.map((set, i) => (
            <li key={i}>
              <span className="rep-set-label">{i + 1}세트</span>
              <span className="rep-marks">
                {set.reps.map((r) => (
                  <button
                    key={r.seq}
                    type="button"
                    className={`rep-mark rep-${r.result}`}
                    aria-pressed={picked?.set === i && picked.seq === r.seq}
                    aria-label={`${r.seq}번째 반복: ${RESULT_TEXT[r.result]}`}
                    onClick={() => setPicked({ set: i, seq: r.seq })}
                  >
                    <RepMark result={r.result} />
                  </button>
                ))}
              </span>
            </li>
          ))}
        </ol>
      )}
      <p className="legend">
        <span>
          <RepMark result="full" /> 목표 도달
        </span>
        <span>
          <RepMark result="partial" /> 부분 반복
        </span>
        <span>
          <RepMark result="unmeasured" /> 측정 못 함
        </span>
        <span className="legend-hint">호를 누르면 추정 각도를 볼 수 있어요.</span>
      </p>
      {picked && pickedRep && (
        <div className="rep-detail" role="status">
          <p>
            {picked.set + 1}세트 {pickedRep.seq}번째: {RESULT_TEXT[pickedRep.result]}, 움직임 범위 {formatPeak(pickedRep.peak, s.unit)}(추정)
          </p>
          <p className="muted">{LIMIT_TEXT[s.unit]}</p>
        </div>
      )}

      {s.cues.length > 0 && (
        <>
          <h3>다음에 이렇게 해 보세요</h3>
          <ul>
            {s.cues.slice(0, 3).map((c) => (
              <li key={c.id}>{cueLine(c)}</li>
            ))}
          </ul>
        </>
      )}

      <p className="quality">{qualityLine(s)}</p>
    </section>
  );
}

export function ResultPage({ me }: { me: Me }) {
  const { id = "" } = useParams();
  const status = useOutboxStatus(me.id);
  const pending = status.pending > 0 && getOutbox(me.id).hasPending(id);
  const detail = useSessionDetail(id, pending ? POLL_MS : false);
  const { refetch } = detail;

  // 보관 중이던 기록을 다 보냈으면 한 번 더 읽어 온다.
  const wasPending = useRef(pending);
  useEffect(() => {
    if (wasPending.current && !pending) void refetch();
    wasPending.current = pending;
  }, [pending, refetch]);

  if (detail.isPending && !pending) return <Loading />;
  if (!detail.data) {
    // 연결이 끊겨 아직 읽을 수 없을 때는 오류 대신 보관 중이라고 알린다.
    if (pending) {
      return (
        <>
          <h1>운동 결과</h1>
          <p className="banner banner-adjust" role="status">
            {PENDING_TEXT}
          </p>
        </>
      );
    }
    return <ErrorState error={detail.error} onRetry={() => void refetch()} />;
  }

  const d = detail.data;
  const summaries = summarize(d, EXERCISES).filter((s) => s.sets.length > 0 || s.counted > 0);

  return (
    <>
      <h1>운동 결과</h1>
      <p className="muted">
        {new Date(d.started_at).toLocaleString("ko-KR", { dateStyle: "long", timeStyle: "short" })}
      </p>
      {pending && (
        <p className="banner banner-adjust" role="status">
          {PENDING_TEXT}
        </p>
      )}
      {d.stop_reason && (
        <p className={d.stop_reason === "pain" ? "banner banner-stop" : "banner"}>
          중간에 멈췄어요({STOP_TEXT[d.stop_reason]}).{d.stop_reason === "pain" ? ` ${COUNSEL_TEXT}` : ""}
        </p>
      )}
      {summaries.length === 0 ? (
        <Empty>
          <p>{pending ? "기록을 보내는 중이에요. 잠시 뒤에 여기에 보여요." : "이번 운동에서 센 반복이 없어요."}</p>
        </Empty>
      ) : (
        summaries.map((s) => <ExerciseResult key={s.exerciseId} s={s} />)
      )}
      {/* 기록을 모두 보내고 세션이 끝난 뒤에만 리포트를 요청한다 */}
      <ReportSection sessionId={d.id} enabled={!pending && d.status !== "in_progress"} />
      <p className="actions">
        <Link className="btn btn-primary" to="/">
          오늘 화면으로
        </Link>
        <Link className="btn btn-secondary" to="/trends">
          추이 보기
        </Link>
      </p>
      <MedicalNotice />
    </>
  );
}
