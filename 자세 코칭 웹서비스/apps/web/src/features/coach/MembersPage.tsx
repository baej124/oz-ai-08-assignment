// 담당 회원 목록(DESIGN 7.6): 확인 필요 구역 → 표. 우선순위는 순서와 문장으로 알린다.
import { useState } from "react";
import { Link } from "react-router";
import { useCoachMembers } from "../../api/queries";
import { Empty, ErrorState, Loading } from "../../ui/ui";
import { STAFF_LOADING } from "../staff/text";
import { attentionText, cueText, filterMembers, qualityText, relativeDay, SORT_TEXT, sortMembers, weekText, type SortKey } from "./coach";

export function MembersPage() {
  const members = useCoachMembers();
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("attention");

  if (members.isPending) return <Loading label={STAFF_LOADING} />;
  if (members.isError) return <ErrorState tone="staff" error={members.error} onRetry={() => void members.refetch()} />;

  const now = new Date();
  const all = members.data;
  const attention = sortMembers(
    all.filter((m) => m.attention.length > 0),
    "attention",
  );
  const rows = sortMembers(filterMembers(all, query), sort);

  return (
    <>
      <h1>담당 회원 {all.length}명</h1>
      {all.length === 0 ? (
        <Empty>
          <p>아직 담당 회원이 없습니다. 관리자에게 담당 배정을 요청해 주세요.</p>
        </Empty>
      ) : (
        <>
          {attention.length > 0 && (
            <section aria-labelledby="attention-title" className="attention">
              <h2 id="attention-title">확인 필요 {attention.length}명</h2>
              <ul>
                {attention.map((m) => (
                  <li key={m.id}>
                    <strong>{m.name}</strong>
                    <span>{m.attention.map((a) => attentionText(a, now)).join(" · ")}</span>
                    <Link className="btn btn-secondary" to={`/coach/members/${m.id}`} aria-label={`${m.name} 기록 보기`}>
                      기록 보기
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <div className="filters">
            <label className="field">
              이름 검색
              <input type="text" value={query} onChange={(e) => setQuery(e.target.value)} />
            </label>
            <div className="field">
              <label htmlFor="member-sort">정렬</label>
              <select id="member-sort" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
                {(Object.keys(SORT_TEXT) as SortKey[]).map((k) => (
                  <option key={k} value={k}>
                    {SORT_TEXT[k]}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {rows.length === 0 ? (
            <Empty>
              <p>“{query.trim()}”에 맞는 회원이 없습니다. 이름을 다시 확인해 주세요.</p>
            </Empty>
          ) : (
            <table className="data-table">
              <caption>담당 회원</caption>
              <thead>
                <tr>
                  <th scope="col">이름</th>
                  <th scope="col">최근 운동</th>
                  <th scope="col">이번 주</th>
                  <th scope="col">자주 나온 안내</th>
                  <th scope="col">측정 품질</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((m) => (
                  <tr key={m.id}>
                    <td data-label="이름">
                      <Link to={`/coach/members/${m.id}`}>{m.name}</Link>
                    </td>
                    <td data-label="최근 운동">{relativeDay(m.last_session_at, now)}</td>
                    <td data-label="이번 주" className="num">
                      {weekText(m)}
                    </td>
                    <td data-label="자주 나온 안내">{m.top_cue ? `${cueText(m.top_cue.exercise_id, m.top_cue.cue)} (${m.top_cue.count}회)` : "없음"}</td>
                    <td data-label="측정 품질">
                      {qualityText(m.quality)}
                      {m.quality === "low" && <span className="tag">측정 품질 낮음 · 값 해석에 주의</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </>
      )}
    </>
  );
}
