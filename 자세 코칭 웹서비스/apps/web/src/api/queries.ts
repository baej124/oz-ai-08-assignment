// 서버 상태 읽기(TanStack Query). 화면은 이 훅만 쓴다.
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import {
  api,
  ApiError,
  type AssignmentOut,
  type AuditPage,
  type DocumentVersions,
  type Exercise,
  type Me,
  type MemberDetail,
  type MemberRow,
  type Program,
  type ProgramPage,
  type ReportOut,
  type SessionDetail,
  type SettingsOut,
  type TrendsOut,
  type UserPage,
} from "./client";

export const qk = {
  me: ["me"] as const,
  exercises: ["exercises"] as const,
  program: ["me", "program"] as const,
  consents: ["me", "consents"] as const,
  session: (id: string) => ["session", id] as const,
  report: (id: string) => ["session", id, "report"] as const,
  trends: (exercise: string | null) => ["me", "trends", exercise] as const,
  coachMembers: ["coach", "members"] as const,
  coachMember: (id: string) => ["coach", "members", id] as const,
  coachProgram: (id: string) => ["coach", "members", id, "program"] as const,
  users: ["admin", "users"] as const,
  assignments: ["admin", "assignments"] as const,
  audit: ["admin", "audit"] as const,
  settings: ["admin", "settings"] as const,
};

/** 로그인하지 않았으면 null */
export function useMe() {
  return useQuery({
    queryKey: qk.me,
    queryFn: async (): Promise<Me | null> => {
      try {
        return await api<Me>("/me");
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) return null;
        throw e;
      }
    },
    staleTime: 60_000,
  });
}

export function useExercises() {
  return useQuery({ queryKey: qk.exercises, queryFn: () => api<Exercise[]>("/exercises"), staleTime: Infinity });
}

export function useProgram() {
  return useQuery({ queryKey: qk.program, queryFn: () => api<Program | null>("/me/program") });
}

export function useDocumentVersions() {
  return useQuery({ queryKey: qk.consents, queryFn: () => api<DocumentVersions>("/me/consents"), staleTime: Infinity });
}

export function useSessionDetail(id: string, refetchMs: number | false = false) {
  return useQuery({
    queryKey: qk.session(id),
    queryFn: () => api<SessionDetail>(`/sessions/${id}`),
    refetchInterval: refetchMs,
  });
}

export function useTrends(exercise: string | null) {
  return useQuery({
    queryKey: qk.trends(exercise),
    queryFn: () => api<TrendsOut>("/me/trends", { query: { exercise_id: exercise ?? undefined } }),
  });
}

// 코치 화면(DESIGN 7.6)
export function useCoachMembers() {
  return useQuery({ queryKey: qk.coachMembers, queryFn: () => api<MemberRow[]>("/coach/members") });
}

export function useCoachMember(id: string) {
  return useQuery({ queryKey: qk.coachMember(id), queryFn: () => api<MemberDetail>(`/coach/members/${id}`), retry: false });
}

export function useCoachProgram(id: string) {
  return useQuery({ queryKey: qk.coachProgram(id), queryFn: () => api<ProgramPage>(`/coach/members/${id}/program`), retry: false });
}

// 관리자 화면(DESIGN 7.7). 목록은 커서로 더 불러온다.
const PAGE = "100";

export function useUsers() {
  return useInfiniteQuery({
    queryKey: qk.users,
    queryFn: ({ pageParam }) => api<UserPage>("/admin/users", { query: { cursor: pageParam, limit: PAGE } }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useAssignments() {
  return useQuery({ queryKey: qk.assignments, queryFn: () => api<AssignmentOut[]>("/admin/assignments") });
}

export function useAuditEvents() {
  return useInfiniteQuery({
    queryKey: qk.audit,
    queryFn: ({ pageParam }) => api<AuditPage>("/admin/audit-events", { query: { cursor: pageParam, limit: "50" } }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (last) => last.next_cursor ?? undefined,
  });
}

export function useSettings() {
  return useQuery({ queryKey: qk.settings, queryFn: () => api<SettingsOut>("/admin/settings") });
}

const REPORT_POLL_MS = 2000;

/** 운동 리포트: 없으면 만들기를 요청하고, 작성 중이면 2초마다 다시 읽는다. enabled=false면 요청하지 않는다. */
export function useReport(sessionId: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.report(sessionId),
    enabled,
    queryFn: async (): Promise<ReportOut> => {
      try {
        return await api<ReportOut>(`/sessions/${sessionId}/report`);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return api<ReportOut>(`/sessions/${sessionId}/report`, { method: "POST" });
        throw e;
      }
    },
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "queued" || q.state.data.status === "running") ? REPORT_POLL_MS : false),
  });
}
