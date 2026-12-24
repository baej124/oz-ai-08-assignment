// 회원 상세(DESIGN 7.6): 최근 운동 기록, 추이 표, 현재 운동 구성. 시험 중인 모델 결과는 접어 둔다.
import { Link, useParams } from "react-router";
import type { MemberDetail } from "../../api/client";
import { useCoachMember } from "../../api/queries";
import { Empty, ErrorState, Loading } from "../../ui/ui";
import { formatPeak } from "../member/summary";
import { STAFF_LOADING } from "../staff/text";
import { CHANGE_TEXT, cueText, dateText, exerciseName, itemText, qualityText, STATUS_TEXT, STOP_TEXT } from "./coach";

function Sessions({ sessions }: { sessions: MemberDetail["sessions"] }) {
  if (sessions.length === 0)
    return (
      <Empty>
        <p>최근 30일 동안 운동 기록이 없습니다.</p>
      </Empty>
    );
  return (
    <table className="data-table">
      <caption>최근 운동 기록</caption>
      <thead>
        <tr>
          <th scope="col">시작</th>
          <th scope="col">운동과 센 횟수</th>
          <th scope="col">상태</th>
          <th scope="col">측정 품질</th>
          <th scope="col">자주 나온 안내</th>
        </tr>
      </thead>
      <tbody>
        {sessions.map((s) => (
          <tr key={s.id}>
            <td data-label="시작">{dateText(s.started_at)}</td>
            <td data-label="운동과 센 횟수">{s.exercises.map((e) => `${exerciseName(e)} ${s.rep_counts[e] ?? 0}회`).join(", ") || "기록 없음"}</td>
            <td data-label="상태">{s.status === "stopped" && s.stop_reason ? STOP_TEXT[s.stop_reason] : STATUS_TEXT[s.status]}</td>
            <td data-label="측정 품질">
              {qualityText(s.quality)}
              {s.quality === "low" && <span className="tag">값 해석에 주의</span>}
            </td>
            <td data-label="자주 나온 안내">{s.cues.map((c) => `${cueText(c.exercise_id, c.cue)} ${c.count}회`).join(", ") || "없음"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Trends({ trends }: { trends: MemberDetail["trends"] }) {
  if (trends.length === 0) return null;
  return (
    <table className="data-table">
      <caption>움직임 범위 추이</caption>
      <thead>
        <tr>
          <th scope="col">날짜</th>
          <th scope="col">운동</th>
          <th scope="col">대표 값</th>
          <th scope="col">센 반복 · 목표 범위 · 측정 못 함</th>
          <th scope="col">이전과 비교</th>
        </tr>
      </thead>
      <tbody>
        {trends.map((t) => (
          <tr key={`${t.session_id}-${t.exercise_id}`}>
            <td data-label="날짜">{dateText(t.started_at)}</td>
            <td data-label="운동">{exerciseName(t.exercise_id)}</td>
            <td data-label="대표 값">{formatPeak(t.value, t.unit)}</td>
            <td data-label="센 반복 · 목표 범위 · 측정 못 함" className="num">
              {t.counted} · {t.full} · {t.unmeasured}
            </td>
            <td data-label="이전과 비교">
              {CHANGE_TEXT[t.change]}
              {t.break_before && <span className="tag">측정 기준 바뀜</span>}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Shadow({ sessions }: { sessions: MemberDetail["sessions"] }) {
  const scored = sessions.filter((s) => s.shadow);
  return (
    <details className="trial">
      <summary>시험 중인 기능: 자세 분류 모델 결과</summary>
      <p className="field-help">
        시험 중인 모델이 반복마다 낸 값입니다. 정확도를 검증하는 중이라 회원에게 보이지 않으며, 코칭 판단에 쓰지 않습니다. 운동 기록과 안내는 위의 규칙 기반 측정
        결과를 기준으로 합니다.
      </p>
      {scored.length === 0 ? (
        <p>모델 결과가 있는 기록이 없습니다.</p>
      ) : (
        <table className="data-table">
          <caption>세션별 모델 결과</caption>
          <thead>
            <tr>
              <th scope="col">시작</th>
              <th scope="col">모델이 본 반복</th>
              <th scope="col">목표 자세일 확률 평균</th>
              <th scope="col">모델 판</th>
            </tr>
          </thead>
          <tbody>
            {scored.map((s) => (
              <tr key={s.id}>
                <td data-label="시작">{dateText(s.started_at)}</td>
                <td data-label="모델이 본 반복" className="num">
                  {s.shadow?.scored_reps}회
                </td>
                <td data-label="목표 자세일 확률 평균" className="num">
                  {Math.round((s.shadow?.mean_p_correct ?? 0) * 100)}%
                </td>
                <td data-label="모델 판">{s.shadow?.model_versions.join(", ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </details>
  );
}

export function MemberDetailPage() {
  const { id = "" } = useParams();
  const detail = useCoachMember(id);

  if (detail.isPending) return <Loading label={STAFF_LOADING} />;
  if (detail.isError)
    return (
      <>
        <ErrorState tone="staff" error={detail.error} onRetry={() => void detail.refetch()} />
        <p>
          <Link to="/coach">담당 회원 목록으로</Link>
        </p>
      </>
    );

  const m = detail.data;
  return (
    <>
      <p>
        <Link to="/coach">← 담당 회원 목록</Link>
      </p>
      <h1>{m.name}</h1>
      <p className="muted">담당 시작 {dateText(m.assigned_at)}</p>

      <section aria-labelledby="program-title">
        <h2 id="program-title">운동 구성</h2>
        {m.program ? (
          <>
            <p className="muted">
              {m.program.version}판 · {dateText(m.program.created_at)} · {m.program.created_by_name ?? "알 수 없음"}
            </p>
            <ul>
              {m.program.items.map((i) => (
                <li key={i.exercise_id}>{itemText(i)}</li>
              ))}
            </ul>
            {m.program.note && <p>코치 메모: {m.program.note}</p>}
          </>
        ) : (
          <p>아직 운동 구성이 없습니다. 회원은 운동을 직접 골라서 하고 있습니다.</p>
        )}
        <Link className="btn btn-primary" to={`/coach/members/${m.id}/program`}>
          운동 구성 바꾸기
        </Link>
      </section>

      <section aria-labelledby="sessions-title">
        <h2 id="sessions-title">최근 30일 운동 기록</h2>
        <Sessions sessions={m.sessions} />
        <Trends trends={m.trends} />
      </section>

      <Shadow sessions={m.sessions} />
    </>
  );
}
