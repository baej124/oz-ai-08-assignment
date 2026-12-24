# 위협 모델

SPEC 11장(보안과 개인정보)의 위협과 통제가 R1 코드에서 어떻게 구현되고 무엇으로 확인되는지를 적는다. 대상은 로컬 시연 환경(`docker compose`, localhost만 열림)이다. 정보가 어디로 가는지는 [privacy-flow.md](privacy-flow.md), 사고가 나면 [runbook.md](runbook.md).

## 지킬 것과 경계

| 자산 | 왜 중요한가 |
|---|---|
| 운동 기록, 통증으로 멈춘 기록 | 건강에 관한 정보로 해석될 수 있다(SPEC 11.3) |
| 이름, 이메일 | 운동 기록과 연결되면 개인을 알아볼 수 있다 |
| 카메라 영상 | 집 안 모습. **서버로 보내지 않는 것으로 위험 자체를 없앴다** |
| 코치·관리자 계정 | 여러 회원의 기록과 계정을 다룬다 |
| 비밀 값 | `LBC_SECRET_KEY`, DB 비밀번호, LLM 키 |

신뢰 경계:
1. 브라우저 ↔ nginx(같은 출처 `/api`). 브라우저에서 오는 값은 모두 믿지 않는다.
2. api·작업자 ↔ PostgreSQL. 앱 계정 `lbc_app`은 행 수준 보안을 우회할 수 없다.
3. 작업자 ↔ 외부 LLM(기본값 꺼짐). 나가는 값은 사실 묶음뿐이고, 들어오는 값은 검사 전까지 믿지 않는다.

## 위협과 대응

| 위협 | 대응(R1 구현) | 확인 |
|---|---|---|
| 다른 기관 기록 조회 | 모든 업무 테이블에 `org_id` + PostgreSQL 행 수준 보안. 요청마다 트랜잭션 안에서 기관·사용자를 정함. 추측할 수 없는 UUID | `test_cross_org.py`, `test_schema_rls.py`(정책이 없는 테이블, 우회 권한이 있으면 실패) |
| 담당이 아닌 코치의 조회·변경 | 배정(`coach_assignments`)이 살아 있을 때만 허용. 아니면 존재를 숨기고 404, 감사 기록 `member.view_denied`·`program.update_denied` | `test_coach_admin.py`, `test_coach_program.py` |
| 관리자의 운동 기록 조회 | 관리자 역할에는 운동 기록 주소가 없음(SPEC 11.1) | `test_coach_admin.py` |
| 코치 계정 탈취 | Argon2id, 로그인 시도 제한(15분에 같은 이메일 5회, 같은 IP 20회, 429와 `Retry-After`), 비활성화하면 모든 로그인 종료, 감사 기록. 2단계 인증은 R2 | `test_auth.py` |
| 세션 쿠키 탈취·위조 | HttpOnly, SameSite, `Secure`(운영 설정), DB에는 토큰의 SHA-256만, 12시간 만료, 로그아웃 시 폐기 | `test_auth.py` |
| CSRF | 상태를 바꾸는 요청은 `X-CSRF-Token`(세션에 저장된 해시와 비교) + Origin 허용 목록 | `test_auth.py` |
| XSS, 외부 스크립트 | CSP `default-src 'self'`, `connect-src 'self'`, 인라인 스크립트 없음, React 기본 이스케이프. LLM 문장도 글자로만 표시 | 설정(`apps/web/nginx.conf`). 자동 시험은 없다 |
| 카메라 무단 사용 우려 | `Permissions-Policy: camera=(self)`, 켜짐 상태를 항상 표시, 화면을 떠나면 즉시 종료(DESIGN 7.3) | E2E, ADR 0002 |
| 영상·관절 좌표 유출 | 서버로 보내는 코드가 없음. 반복 묶음은 허용된 키만 받음(서버 스키마가 다른 키를 거절) | E2E가 운동 중 모든 요청을 기록해 확인(`member.spec.ts`) |
| LLM으로 개인정보 유출 | 이름, 이메일, 메모, 회원·세션 ID를 넣지 않음. 기관 허용 + 회원 동의 + 키가 모두 있어야 외부 전송 | `test_report_logic.py`(`test_facts_hold_only_measurements`, 경로 선택) |
| 코치 메모를 통한 프롬프트 조작 | 자유 입력을 LLM에 넣지 않음. 출력은 형식·숫자·금지 표현·운동량 권유·근거를 검사하고 걸리면 템플릿 | `test_report_logic.py`, 평가 사례 30개 |
| 측정값 조작 | 서버에서 범위·순서·중복 검사, 같은 요청 다시 보내기는 `Idempotency-Key`로 한 번만 반영. 경쟁·보상 기능 없음 | `test_sessions.py` |
| 감사 기록 변조 | 앱 계정에 UPDATE·DELETE 권한 없음 | `test_schema_rls.py::test_audit_events_are_append_only` |
| 로그에 개인정보 | 구조화 로그에 이름·이메일·측정값·토큰 없음. 오류 응답에 내부 정보 없음 | `test_logs_errors.py` |
| 큰 요청으로 자원 고갈 | nginx 요청 본문 1 MB 제한, 서버 스키마의 개수·길이 제한(묶음당 반복 100개, 특징 4,096자) | 스키마(`sessions/router.py`). 개수 제한 자체의 시험은 없다 |

## 공급망과 비밀 정보

2026-12-24 P8 실행 결과.

| 검사 | 명령 | 결과 |
|---|---|---|
| 화면 의존성 | `npm --prefix apps/web audit --audit-level=high` | 취약점 0건 |
| 서버·도구 의존성(Python 전체: 서버, 작업자, 개발 도구, 모델 학습) | `uv export --all-packages --all-groups ...` → `pip-audit` | 2건(아래), torch는 PyPI에 없는 CPU판이라 검사하지 못함 |
| 서버 이미지에 들어가는 것만 | `uv export --package lower-body-coach-api` → `pip-audit` | 취약점 0건 |
| 저장소 비밀 정보 | gitleaks v8.30.1 | 커밋된 파일 0건. 로컬 `.env`(git이 무시하는 파일)만 걸림 |

받아들인 위험(CI의 `audit` 작업에서 이 두 개만 뺀다. 고칠 판이 나오면 올리고 뺀 것을 지운다):

| 패키지 | ID | 내용 | 받아들인 이유 |
|---|---|---|---|
| lightgbm 4.7.0 | CVE-2026-92786 | 조작된 텍스트 모델 파일을 SHAP 계산에 넣으면 메모리 범위 밖 쓰기 | 고칠 판 없음. 개발용(`ml`) 묶음에만 있고 서버 이미지에 들어가지 않는다. 학습 때 우리가 만든 모델만 읽고, 서버는 ONNX로 바꾼 모델만 쓴다 |
| pillow 13.0.0 | CVE-2026-137940 | 조작된 TIFF를 `ImageMath`로 계산할 때 정수 나눗셈 문제 | 고칠 판 없음. matplotlib(그림 그리기)을 거쳐 개발용 묶음에만 있다. 밖에서 받은 이미지를 열지 않는다 |

CI(`lower-body-coach.yml`)는 매번 ruff·mypy·pytest·금지 표현·OpenAPI 비교, 화면 검사·시험·빌드, gitleaks, 의존성 검사, `docker compose` 기동과 서버 시험을 돈다. 잠금 파일은 `uv.lock`, `apps/web/package-lock.json`.

## 남은 위험(R1에서 받아들임)

| 위험 | 지금 상태 | 언제 |
|---|---|---|
| 전송 암호화 없음 | 로컬 시연이라 localhost만 연다. TLS 없음 | R2 필수 |
| 2단계 인증 없음 | 코치·관리자도 비밀번호만 | R2 필수 |
| Redis가 멈추면 새 로그인 불가 | 시도 제한을 셀 수 없을 때 제한 없이 받지 않는다(안전한 쪽). 이미 로그인한 사용자는 그대로 쓴다. 약 10초 뒤 500 | 운영 전 응답 코드와 대기 시간 정리 |
| 동시 로그인에 느려짐 | Argon2id 비용 때문에 50명이 한꺼번에 로그인하면 p95 1.42초([measurements.md](measurements.md#부하-시험)). 시도 제한이 한 IP의 반복은 막지만 여러 IP에서 몰리면 느려진다 | 운영 전 매개변수와 서버 크기 결정 |
| 네트워크 음성 | 로컬 한국어 음성이 없으면 브라우저 제공사 음성 서비스로 안내 문장이 간다 | R2 전 결정 |
| 보관 기간 정리, 삭제 요청 계정 정리 없음 | 저장만 하고 지우는 작업이 없다 | R2 전 |
| 백업·복구 없음 | 수동 `pg_dump`만 | R2 필수 |
| 모의 해킹 없음 | 자동 시험과 이 문서뿐 | R2 필수 |
