# ADR 0003: 서버 계정·로그인·권한의 세부 결정

- 상태: 채택 (P3, 2026-12-24)
- 관련: SPEC 9.2, 10, 11.2, 13장 · 코드 `apps/api/app/core/`, `apps/api/app/modules/`, `apps/api/migrations/`

SPEC이 정하지 않은 부분을 구현하면서 정한 것들이다. R1(가상 계정 시연) 기준이며 R2 전에 다시 본다.

## 1. DB 계정 두 개

| 계정 | 쓰는 곳 | 권한 |
|---|---|---|
| 소유자(`POSTGRES_USER`) | 마이그레이션(`migrate` 서비스), 시연 데이터(`python -m app.seed`), 시험 DB 준비 | 테이블 소유자. 행 수준 보안의 적용을 받지 않는다 |
| `lbc_app` | 실행 중인 api·worker | LOGIN만. 슈퍼유저·`BYPASSRLS`·역할 생성 없음, 테이블 소유 없음. 비밀번호는 `LBC_APP_DB_PASSWORD`로 첫 마이그레이션이 만든다 |

- 서버 코드는 `LBC_DATABASE_URL`(lbc_app)만 읽는다. 소유자 주소(`LBC_MIGRATION_DATABASE_URL`)는 Alembic, 시드, 시험만 읽는다.
- **R1에서는 api 컨테이너에도 소유자 주소를 넣는다.** PLAN의 검증 명령(`docker compose run --rm api alembic upgrade head`, `... pytest tests`)이 api 이미지로 돌기 때문이다. worker에는 넣지 않는다. 배포 환경(R2)에서는 마이그레이션 작업에만 넣는다.
- 테이블별 권한: `audit_events`는 SELECT·INSERT만(고치거나 지울 수 없음), `organizations`는 SELECT·UPDATE, `users`는 SELECT·INSERT·UPDATE. 나머지는 SELECT·INSERT·UPDATE·DELETE.

## 2. 행 수준 보안

- 요청마다 한 트랜잭션을 열고, 로그인 확인 뒤 `set_config('app.org_id' / 'app.user_id', ..., true)`로 이 트랜잭션의 기관과 사용자를 정한다. 값이 없으면 어떤 행도 보이지 않는다.
- 기관 소속 테이블 14개에는 `org_id = app_org()` 정책, `organizations`는 `id = app_org()`.
- `users`에는 `org_id`가 없다(한 사용자가 여러 기관에 속할 여지를 남김). 정책은 "본인이거나, 같은 기관의 소속 기록이 있는 사용자"다.
- 로그인 전에는 기관을 모르므로 세 가지 조회만 `SECURITY DEFINER` 함수로 둔다: `auth_find_login(email)`, `auth_find_session(token_hash)`, `auth_find_invitation(token_hash)`. `PUBLIC`의 실행 권한을 빼고 `lbc_app`에만 준다. 함수는 필요한 열만 돌려준다.
- 행 수준 보안은 **기관 사이**만 막는다. 같은 기관 안의 사람 단위 권한(회원은 본인 기록, 코치는 담당 회원, 관리자는 개인 운동 기록 없음)은 서비스 코드가 확인한다.

## 3. 한 사람은 한 기관에

R1에서는 `memberships.user_id`를 유일하게 두어 한 사람이 한 기관에만 속한다. 이미 다른 기관에 있는 이메일로 초대를 수락하면 409 `email_taken`. 여러 기관 소속은 R2에서 정한다.

## 4. 로그인과 CSRF

- 세션 토큰은 HttpOnly 쿠키 `lbc_session`(SameSite=Lax, `Path=/api`, 운영에서는 Secure). DB에는 토큰의 SHA-256만 둔다. 유효 시간 12시간.
- CSRF: 로그인 때 별도 토큰을 만들어 해시를 세션에 두고, 원문은 HttpOnly가 아닌 `lbc_csrf` 쿠키(SameSite=Strict)로 준다. 화면은 이 값을 `X-CSRF-Token` 헤더로 보낸다. 서버는 쿠키가 아니라 **세션에 저장된 해시**와 비교한다. 상태를 바꾸는 요청은 Origin 허용 목록도 확인한다.
- 비밀번호는 Argon2id(argon2-cffi 기본값). 없는 계정도 같은 비교를 거쳐 응답 시간과 응답 내용을 같게 한다.
- 로그인 시도 제한: 15분 동안 같은 이메일 5회, 같은 IP 20회. Redis 키에는 원문 대신 HMAC(`LBC_SECRET_KEY`)을 쓴다. 넘으면 429와 `Retry-After`.
- 클라이언트 IP는 `X-Forwarded-For`의 **마지막** 값(nginx가 본 주소)이다. api 포트는 nginx 뒤에서만 열린다는 전제다. 감사 기록에는 IP의 HMAC만 남긴다.

## 5. 응답 규칙

- 오류는 RFC 9457 `application/problem+json`에 `code`, `request_id`를 더한다. 입력 검사 오류는 받은 값을 되돌려주지 않는다.
- **대상 id가 들어간 주소는 권한이 없으면 404**(다른 기관, 담당이 아닌 회원, 관리자가 회원 세션을 볼 때). 대상 확인은 본문 검사보다 먼저 해서, 본문이 틀려도 남의 대상이면 404가 먼저 나온다.
- **대상이 없는 주소는 역할이 다르면 403** `forbidden_role`(예: 회원이 `/coach/members`).
- 교차 기관 시험은 OpenAPI 문서의 경로 목록을 읽어 만든다. 새 대상 id 매개변수가 생기면 표에 채우기 전까지 시험이 통과하지 않는다.
- 담당이 아닌 회원 조회는 404와 함께 `member.view_denied`를 **별도 트랜잭션**으로 남긴다(요청 트랜잭션이 되돌려져도 남도록).
- 반복 저장은 `Idempotency-Key`(8~128자)가 필수다. (user_id, 키)를 `INSERT ... ON CONFLICT DO NOTHING`으로 먼저 잡고, 같은 키·같은 본문의 재요청에는 처음 응답을 돌려주고, 같은 키에 다른 본문이면 422 `idempotency_key_reused`. 반복은 (set_id, seq) 유일 조건으로 한 번만 들어간다.

## 6. 동의

- 필수 동의는 `service`, `health`. 둘 중 하나라도 없으면 세션 시작이 403 `consent_required`(빠진 종류를 `missing`에 담음).
- **동의 문서 버전은 모두 `2026-12-draft`(초안)**이다. 실제 문서와 법률 검토는 R2 준비 단계다. 옛 버전으로 동의하면 409 `document_version_outdated`.

## 7. 이번 단계에서 만들지 않은 것

- 프로그램·리포트·모델 점수 테이블은 SPEC 9.2대로 만들었지만 주소는 아직 없다.
- `/me/export`, 삭제 요청, 추세 조회는 P4, 프로그램 저장(PUT)은 P6에서 만든다.

## 8. 시험 환경

- 시험은 실제 PostgreSQL과 Redis에 대고 돈다. 소유자 주소의 DB 이름 뒤에 `_test`를 붙인 DB를 매번 새로 만들고 마이그레이션한 뒤, 앱은 `lbc_app`으로 접속한다. Redis는 15번 DB를 쓴다.
- Windows 호스트에서는 psycopg 비동기가 기본 루프(Proactor)를 지원하지 않아 Selector 루프를 쓴다(`pytest_asyncio_loop_factories`).
- SQLAlchemy 비동기는 greenlet 위에서 돌기 때문에 시험 범위 측정에 `concurrency = ["thread", "greenlet"]`을 준다. 이 설정이 없으면 await 뒤의 줄이 빠져 82%로 낮게 나왔다(설정 후 95%).
- 화면 타입: `scripts/dump_openapi.py`가 `apps/web/src/api/openapi.json`을 쓰고, `npm run api:types`(openapi-typescript 7.13.0)가 `schema.d.ts`를 만든다. openapi-typescript는 TypeScript 5를 요구하지만 화면은 6을 쓰므로 `overrides`로 6을 쓰게 했고, 만든 파일이 typecheck를 통과하는 것을 확인했다. CI는 두 파일이 서버와 다르면 멈춘다.
