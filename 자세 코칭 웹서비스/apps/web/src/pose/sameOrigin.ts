// 자세 추정 Worker 안의 fetch를 같은 출처로만 제한한다.
// MediaPipe Tasks는 사용 통계(작업 이름, 실행 방식, 처리 시간)를 외부 주소로 보내는 기능을 항상 켠다.
// 영상이나 좌표는 아니지만 회원 기기에서 밖으로 나가는 요청이므로 막는다(SPEC 9.1). 배포 환경의 CSP connect-src 'self'와 이중으로 막는다.

export type FetchLike = (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>;

function urlOf(input: RequestInfo | URL, base: string): URL | null {
  try {
    if (input instanceof URL) return input;
    if (typeof input === "string") return new URL(input, base);
    return new URL(input.url, base);
  } catch {
    return null;
  }
}

/** origin과 다른 곳으로 가는 요청은 보내지 않고 오류로 돌려준다. blob:, data:는 기기 안의 자료라 허용한다. */
export function sameOriginOnly(inner: FetchLike, origin: string, onBlocked?: (url: string) => void): FetchLike {
  return (input, init) => {
    const u = urlOf(input, origin);
    if (u && (u.origin === origin || u.protocol === "blob:" || u.protocol === "data:")) return inner(input, init);
    const shown = u ? `${u.origin}${u.pathname}` : String(input);
    onBlocked?.(shown);
    return Promise.reject(new TypeError(`같은 출처가 아닌 요청을 막았습니다: ${shown}`));
  };
}
