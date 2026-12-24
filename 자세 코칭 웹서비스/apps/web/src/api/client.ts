// 서버 API 호출. 타입은 OpenAPI 문서에서 만든 schema.d.ts를 쓴다(SPEC 10).
// 로그인은 HttpOnly 쿠키로 하고, 상태를 바꾸는 요청에는 lbc_csrf 쿠키 값을 X-CSRF-Token 헤더로 보낸다.
import type { components } from "./schema";

export type Schemas = components["schemas"];
export type Me = Schemas["MeOut"];
export type Exercise = Schemas["ExerciseOut"];
export type Program = Schemas["ProgramOut"];
export type SessionOut = Schemas["SessionOut"];
export type SessionDetail = Schemas["SessionDetail"];
export type SetOut = Schemas["SetOut"];
export type RepIn = Schemas["RepIn"];
export type RepsOut = Schemas["RepsOut"];
export type TrendsOut = Schemas["TrendsOut"];
export type TrendPoint = Schemas["TrendPoint"];
export type ConsentType = Schemas["ConsentItem"]["type"];
export type DocumentVersions = Schemas["DocumentVersions"];
export type StopReason = Schemas["StopIn"]["reason"];
export type MemberRow = Schemas["MemberRow"];
export type MemberDetail = Schemas["MemberDetail"];
export type SessionSummary = Schemas["SessionSummary"];
export type ProgramPage = Schemas["ProgramPage"];
export type ProgramVersion = Schemas["ProgramVersion"];
export type ProgramItemIO = Schemas["ProgramItemIO"];
export type UserOut = Schemas["UserOut"];
export type UserPage = Schemas["UserPage"];
export type InviteOut = Schemas["InviteOut"];
export type AssignmentOut = Schemas["AssignmentOut"];
export type AuditEventOut = Schemas["AuditEventOut"];
export type AuditPage = Schemas["AuditPage"];
export type SettingsOut = Schemas["SettingsOut"];
export type Role = UserOut["role"];
export type ReportOut = Schemas["ReportOut"];

export const API_BASE = "/api/v1";
const CSRF_COOKIE = "lbc_csrf";
const SAFE = new Set(["GET", "HEAD"]);

/** 서버가 돌려준 오류(RFC 9457) 또는 연결 문제 */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    readonly requestId: string | null,
    readonly body: Record<string, unknown> = {},
  ) {
    super(code);
    this.name = "ApiError";
  }

  /** 연결이 끊겨 서버에 닿지 못했다(status 0) */
  get offline(): boolean {
    return this.status === 0;
  }
}

export function readCookie(name: string, cookie = typeof document === "undefined" ? "" : document.cookie): string | null {
  for (const part of cookie.split(";")) {
    const [k, ...v] = part.trim().split("=");
    if (k === name) return decodeURIComponent(v.join("="));
  }
  return null;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  query?: Record<string, string | undefined>;
  signal?: AbortSignal;
}

function url(path: string, query?: Record<string, string | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v !== undefined) q.set(k, v);
  const s = q.toString();
  return `${API_BASE}${path}${s ? `?${s}` : ""}`;
}

async function send(path: string, o: RequestOptions): Promise<Response> {
  const method = o.method ?? "GET";
  const headers: Record<string, string> = { Accept: "application/json", ...o.headers };
  if (o.body !== undefined) headers["Content-Type"] = "application/json";
  if (!SAFE.has(method)) {
    const csrf = readCookie(CSRF_COOKIE);
    if (csrf) headers["X-CSRF-Token"] = csrf;
  }
  let res: Response;
  try {
    const init: RequestInit = { method, headers, credentials: "same-origin" };
    if (o.body !== undefined) init.body = JSON.stringify(o.body);
    if (o.signal) init.signal = o.signal;
    res = await fetch(url(path, o.query), init);
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "network", null);
  }
  if (!res.ok) {
    let body: Record<string, unknown> = {};
    try {
      body = (await res.json()) as Record<string, unknown>;
    } catch {
      // 본문이 JSON이 아니면(프록시 오류 등) 상태 코드만 쓴다.
    }
    const code = typeof body.code === "string" ? body.code : `http_${res.status}`;
    const rid = typeof body.request_id === "string" ? body.request_id : res.headers.get("X-Request-ID");
    // 502·503·504는 서버에 닿지 못한 것과 같게 다룬다(나중에 다시 보낸다).
    if (res.status === 502 || res.status === 503 || res.status === 504) throw new ApiError(0, code, rid, body);
    throw new ApiError(res.status, code, rid, body);
  }
  return res;
}

export async function api<T>(path: string, o: RequestOptions = {}): Promise<T> {
  const res = await send(path, o);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

/** 파일 내려받기(내 데이터). 본문을 Blob으로 받는다. */
export async function apiBlob(path: string, o: RequestOptions = {}): Promise<Blob> {
  return (await send(path, o)).blob();
}

/** 코치·관리자 화면의 오류 문장(~합니다 말투). 처리하지 않는 코드는 null */
function staffMessage(e: ApiError): string | null {
  if (e.offline) return "서버에 연결할 수 없습니다. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.";
  switch (e.code) {
    case "not_authenticated":
      return "로그인이 끝났습니다. 다시 로그인해 주세요.";
    case "not_found":
      return "이 기록을 찾을 수 없습니다. 담당 회원인지 확인해 주세요.";
    case "csrf_failed":
    case "origin_not_allowed":
      return "보안 확인이 끝나지 않았습니다. 페이지를 새로 고친 뒤 다시 시도해 주세요.";
    case "forbidden_terms":
      return "메모에 쓸 수 없는 표현이 있습니다. 표시된 표현을 바꿔 주세요.";
    case "note_too_long":
      return "메모는 200자까지 쓸 수 있습니다. 줄여 주세요.";
    case "program_conflict":
      return "다른 사람이 먼저 운동 구성을 바꿨습니다. 새로 불러온 뒤 다시 저장해 주세요.";
    case "program_items_count":
    case "duplicate_exercise":
    case "unknown_exercise":
    case "invalid_weekdays":
      return "운동 구성을 저장하지 못했습니다. 운동은 1~6개, 운동마다 요일을 하나 이상 골라 주세요.";
    case "last_admin":
      return "마지막 관리자는 역할을 바꾸거나 비활성화할 수 없습니다. 다른 관리자를 먼저 지정해 주세요.";
    case "already_member":
      return "이미 이 이메일로 가입한 사람이 있습니다. 이메일을 확인해 주세요.";
    case "already_assigned":
      return "이 회원에게는 이미 담당 코치가 있습니다. 기존 배정을 끝낸 뒤 다시 배정해 주세요.";
    case "role_mismatch":
      return "코치와 회원을 바르게 골라 주세요.";
    case "validation_error":
      return "입력한 값을 확인해 주세요.";
    default:
      return null;
  }
}

/** 화면에 보여 줄 오류 문장: 무슨 일이 있었는지 + 무엇을 하면 되는지(DESIGN 9장). */
export function errorMessage(e: unknown, tone: "member" | "staff" = "member"): string {
  if (tone === "staff") {
    if (e instanceof ApiError) return staffMessage(e) ?? `요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요. (문의 번호 ${e.requestId ?? e.code})`;
    return "문제가 생겼습니다. 페이지를 새로 고친 뒤 다시 시도해 주세요.";
  }
  if (e instanceof ApiError) {
    if (e.offline) return "서버에 연결할 수 없어요. 인터넷 연결을 확인한 뒤 다시 시도해 주세요.";
    switch (e.code) {
      case "not_authenticated":
        return "로그인이 끝났어요. 다시 로그인해 주세요.";
      case "not_found":
        return "기록을 찾을 수 없어요. 주소를 확인해 주세요.";
      case "consent_required":
        return "운동을 시작하려면 필수 동의가 필요해요. 내 데이터에서 동의해 주세요.";
      case "too_many_attempts":
        return "로그인 시도가 많아요. 15분쯤 뒤에 다시 시도해 주세요.";
      case "invalid_credentials":
        return "이메일이나 비밀번호가 맞지 않아요. 다시 입력해 주세요.";
      case "csrf_failed":
      case "origin_not_allowed":
        return "보안 확인이 끝나지 않았어요. 페이지를 새로 고친 뒤 다시 시도해 주세요.";
      default:
        return `요청을 처리하지 못했어요. 잠시 뒤 다시 시도해 주세요. (문의 번호 ${e.requestId ?? e.code})`;
    }
  }
  return "문제가 생겼어요. 페이지를 새로 고친 뒤 다시 시도해 주세요.";
}
