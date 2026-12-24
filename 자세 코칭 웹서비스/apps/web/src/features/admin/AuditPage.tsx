// 감사 기록(SPEC A3): 누가 언제 누구의 기록을 보거나 바꿨는지. 최근 기록부터 보여 준다.
import { useAuditEvents } from "../../api/queries";
import { Button, Empty, ErrorState, Loading } from "../../ui/ui";
import { dateText } from "../coach/coach";
import { STAFF_LOADING } from "../staff/text";
import { actionText, auditDetail } from "./admin";

export function AuditPage() {
  const events = useAuditEvents();
  if (events.isPending) return <Loading label={STAFF_LOADING} />;
  if (events.isError) return <ErrorState tone="staff" error={events.error} onRetry={() => void events.refetch()} />;
  const items = events.data.pages.flatMap((p) => p.items);

  return (
    <>
      <h1>감사 기록</h1>
      <p className="muted">회원 기록 열람, 운동 구성 변경, 계정과 설정 변경을 최근 순서로 보여 줍니다. 거부된 접근도 남습니다.</p>
      {items.length === 0 ? (
        <Empty>
          <p>아직 감사 기록이 없습니다.</p>
        </Empty>
      ) : (
        <table className="data-table">
          <caption>감사 기록</caption>
          <thead>
            <tr>
              <th scope="col">시각</th>
              <th scope="col">한 사람</th>
              <th scope="col">한 일</th>
              <th scope="col">대상</th>
              <th scope="col">내용</th>
            </tr>
          </thead>
          <tbody>
            {items.map((e) => (
              <tr key={e.id}>
                <td data-label="시각">{dateText(e.at)}</td>
                <td data-label="한 사람">{e.actor_name ?? (e.actor_id ? "다른 기관 또는 삭제된 계정" : "시스템")}</td>
                <td data-label="한 일">{actionText(e.action)}</td>
                <td data-label="대상">{e.target_name ?? (e.target_type === "organization" ? "기관" : e.target_type === "invitation" ? "초대" : "-")}</td>
                <td data-label="내용">{auditDetail(e) || "-"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {events.hasNextPage && (
        <Button busy={events.isFetchingNextPage} onClick={() => void events.fetchNextPage()}>
          더 보기
        </Button>
      )}
    </>
  );
}
