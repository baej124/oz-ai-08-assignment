// 부하 시험(PLAN P8, SPEC 13장): 동시 50명이 운동 하나를 저장하는 흐름을 반복한다. 목표: API p95 300 ms 이하.
// 실행(서버가 떠 있고 시연 데이터가 있을 때, 저장소 루트에서):
//   k6 run -e BASE=http://127.0.0.1:8088 -e PASSWORD=<LBC_DEMO_PASSWORD> tests/load/sessions.js
// k6를 설치하지 않았으면 Docker로(nginx를 거쳐 같은 경로로 부른다):
//   docker run --rm -i --network lower-body-coach_default -e BASE=http://web -e PASSWORD=... grafana/k6 run - < tests/load/sessions.js
// 시연 회원(member1.a, member1.b)에 운동 기록이 많이 쌓인다. 시연 DB에서만 돌린다.
import http from "k6/http";
import { check, fail, sleep } from "k6";

const BASE = __ENV.BASE || "http://127.0.0.1:8088";
const ORIGIN = __ENV.ORIGIN || "http://127.0.0.1:8088"; // 서버가 허용한 출처(CSRF·Origin 확인)
const MEMBERS = ["member1.a@demo.invalid", "member1.b@demo.invalid"];

export const options = {
  noCookiesReset: true, // k6는 반복마다 쿠키를 지우는 것이 기본이다. 로그인 쿠키를 VU 동안 유지한다.
  scenarios: {
    members: { executor: "constant-vus", vus: 50, duration: __ENV.DURATION || "1m" },
  },
  thresholds: {
    http_req_duration: ["p(95)<300"],
    // 주소별 p95를 결과에 보이게 한다.
    "http_req_duration{name:login}": ["p(95)<300"],
    "http_req_duration{name:POST /sessions}": ["p(95)<300"],
    "http_req_duration{name:POST /sessions/{id}/sets}": ["p(95)<300"],
    "http_req_duration{name:POST /sets/{id}/reps:batch}": ["p(95)<300"],
    "http_req_duration{name:POST /sessions/{id}/complete}": ["p(95)<300"],
    "http_req_duration{name:POST /sessions/{id}/report}": ["p(95)<300"],
    "http_req_duration{name:GET /sessions/{id}}": ["p(95)<300"],
    "http_req_duration{name:GET /me/trends}": ["p(95)<300"],
    http_req_failed: ["rate<0.01"],
    checks: ["rate>0.99"],
  },
};

let csrf = null;

function headers(extra) {
  return Object.assign({ "Content-Type": "application/json", Origin: ORIGIN, "X-CSRF-Token": csrf }, extra || {});
}

function login() {
  const email = MEMBERS[__VU % MEMBERS.length];
  const r = http.post(`${BASE}/api/v1/auth/login`, JSON.stringify({ email, password: __ENV.PASSWORD }), {
    headers: { "Content-Type": "application/json", Origin: ORIGIN },
    tags: { name: "login" },
  });
  if (r.status !== 200) {
    sleep(1); // 서버가 멈췄을 때 쉬지 않고 다시 부르지 않게 한다.
    fail(`로그인 응답 ${r.status}`);
  }
  csrf = r.json("csrf_token");
}

function reps() {
  const out = [];
  for (let i = 1; i <= 10; i++) {
    out.push({ seq: i, result: i % 5 === 0 ? "partial" : "full", started_at_ms: i * 3000, duration_ms: 2500, peak: 80 + (i % 3), quality: 0.9, cues: i % 4 === 0 ? ["trunk_lean"] : [] });
  }
  return out;
}

export default function () {
  if (csrf === null) login();
  const s = http.post(`${BASE}/api/v1/sessions`, JSON.stringify({ engine_version: "0.1.0" }), { headers: headers(), tags: { name: "POST /sessions" } });
  if (!check(s, { "세션 열기 201": (r) => r.status === 201 })) return;
  const sid = s.json("id");
  const st = http.post(`${BASE}/api/v1/sessions/${sid}/sets`, JSON.stringify({ exercise_id: "squat", exercise_version: 1, target: 10 }), {
    headers: headers(),
    tags: { name: "POST /sessions/{id}/sets" },
  });
  if (!check(st, { "세트 열기 201": (r) => r.status === 201 })) return;
  const b = http.post(`${BASE}/api/v1/sets/${st.json("id")}/reps:batch`, JSON.stringify({ reps: reps() }), {
    headers: headers({ "Idempotency-Key": `load-${__VU}-${__ITER}-${sid}` }),
    tags: { name: "POST /sets/{id}/reps:batch" },
  });
  check(b, { "반복 저장 200": (r) => r.status === 200 });
  const c = http.post(`${BASE}/api/v1/sessions/${sid}/complete`, null, { headers: headers(), tags: { name: "POST /sessions/{id}/complete" } });
  check(c, { "세션 마침 200": (r) => r.status === 200 });
  const rep = http.post(`${BASE}/api/v1/sessions/${sid}/report`, null, { headers: headers(), tags: { name: "POST /sessions/{id}/report" } });
  check(rep, { "리포트 200": (r) => r.status === 200 || r.status === 202 });
  check(http.get(`${BASE}/api/v1/sessions/${sid}`, { tags: { name: "GET /sessions/{id}" } }), { "결과 200": (r) => r.status === 200 });
  check(http.get(`${BASE}/api/v1/me/trends`, { tags: { name: "GET /me/trends" } }), { "추이 200": (r) => r.status === 200 });
  sleep(1);
}
