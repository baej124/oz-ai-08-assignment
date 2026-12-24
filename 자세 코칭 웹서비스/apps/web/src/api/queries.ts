// 서버 상태 읽기(TanStack Query). 화면은 이 훅만 쓴다.
import { useQuery } from "@tanstack/react-query";
import { api, ApiError, type DocumentVersions, type Exercise, type Me, type Program, type SessionDetail, type TrendsOut } from "./client";

export const qk = {
  me: ["me"] as const,
  exercises: ["exercises"] as const,
  program: ["me", "program"] as const,
  consents: ["me", "consents"] as const,
  session: (id: string) => ["session", id] as const,
  trends: (exercise: string | null) => ["me", "trends", exercise] as const,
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
