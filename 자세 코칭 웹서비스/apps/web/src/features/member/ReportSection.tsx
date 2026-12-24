// 운동 리포트(SPEC 5.1 U10, 12장). 측정값만 근거로 한 요약과 작성 주체를 보여 준다.
// LLM을 쓸 수 없거나 결과가 확인을 통과하지 못하면 서버가 템플릿으로 채우므로, 화면은 늘 같은 모양이다.
import type { ReportOut } from "../../api/client";
import { useReport } from "../../api/queries";
import { EXERCISES } from "../../exercises";
import { ErrorState, Loading } from "../../ui/ui";

export const WRITING_TEXT = "운동 기록을 정리하고 있어요. 다른 화면을 봐도 괜찮아요.";

const SOURCE_TEXT: Record<NonNullable<ReportOut["source"]>, string> = {
  llm: "작성: AI 요약. 이번 운동의 측정값만 보고 썼고, 숫자는 위 기록과 같아요.",
  template: "작성: 정해진 문장. 이번 운동의 측정값을 채워 넣었어요.",
  fixed: "작성: 정해진 안내. 아파서 멈춘 운동에는 늘 같은 안내를 보여 줘요.",
};

export function ReportSection({ sessionId, enabled }: { sessionId: string; enabled: boolean }) {
  const report = useReport(sessionId, enabled);
  if (!enabled) return null;

  let body: React.ReactNode;
  if (report.isPending || report.data?.status === "queued" || report.data?.status === "running") {
    body = <Loading label={WRITING_TEXT} />;
  } else if (report.isError || !report.data?.content) {
    body = <ErrorState error={report.error} onRetry={() => void report.refetch()} />;
  } else {
    const c = report.data.content;
    body = (
      <>
        <p className="report-headline">{c.headline}</p>
        {c.did_well.length > 0 && (
          <>
            <h3>잘한 점</h3>
            <ul>
              {c.did_well.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </>
        )}
        {c.to_practice.length > 0 && (
          <>
            <h3>다음에 연습할 점</h3>
            <ul>
              {c.to_practice.map((t) => (
                <li key={`${t.exercise_id}-${t.based_on}`}>
                  <strong>{EXERCISES.get(t.exercise_id)?.name ?? t.exercise_id}</strong>: {t.tip}
                </li>
              ))}
            </ul>
          </>
        )}
        <p>{c.measurement_note}</p>
        {report.data.source && <p className="muted report-source">{SOURCE_TEXT[report.data.source]}</p>}
      </>
    );
  }
  return (
    <section className="report" aria-labelledby="report-title">
      <h2 id="report-title">운동 리포트</h2>
      {body}
    </section>
  );
}
