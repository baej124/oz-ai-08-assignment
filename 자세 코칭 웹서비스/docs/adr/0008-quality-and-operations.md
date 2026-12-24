# ADR 0008: 품질 점검에서 정한 것(부하, 장애, 접근성, 공급망)

- 상태: 채택 (P8, 2026-12-24)
- 관련: SPEC 11.2, 13장, 14장 · 결과 [measurements.md](../measurements.md), [accessibility.md](../accessibility.md), [threat-model.md](../threat-model.md), [runbook.md](../runbook.md)

## 1. 요청마다 응답 전에 커밋한다

- 문제: `get_db`는 `yield`하는 FastAPI 의존성이다. 지금 쓰는 FastAPI(0.168)의 기본 scope(`"request"`)는 **응답을 보낸 뒤** 정리 코드(`db.begin()`의 커밋)를 돈다. 부하 시험에서 `POST /sessions`가 201을 돌려준 직후의 세트 열기가 404, 리포트 요청이 409를 받았다(1분에 7건). 커밋 오류가 나도 클라이언트는 성공 응답을 이미 받은 뒤가 된다.
- 결정: 모든 곳에서 `Depends(get_db, scope="function")`로 쓴다. 경로 함수가 끝나면 커밋하고, 그다음 응답을 보낸다.
- 확인: `tests/test_db_scope.py`가 `app/` 안의 모든 `Depends(get_db ...)`에 scope가 있는지 검사한다. 고친 뒤 부하 시험 실패 0건.

## 2. 추이는 최근 100개 점만 읽는다

- 문제: `trends_for_subject`가 회원의 세트와 반복(8채널 특징 포함)을 모두 읽은 뒤 마지막 100개(`TREND_LIMIT`)만 썼다. 기록이 쌓일수록 느려지고, 리포트와 코치 상세도 이 함수를 불러 같이 느려졌다.
- 결정: 최근 100개 (세션, 운동) 묶음을 DB에서 먼저 고르고, 반복은 `set_id`, `result`, `peak` 열만 읽는다. 결과는 바뀌지 않는다(창 밖의 점과는 원래도 비교하지 않았다).
- 확인: `test_trends_keep_only_latest_points`(창 크기를 3으로 줄여 순서, 값, 변화 판정이 같은지). `GET /me/trends` p95 2.38 s → 150 ms.

## 3. 비밀번호 해시는 스레드에서 돈다

- 문제: Argon2id 확인이 비동기 함수 안에서 그대로 돌아, 로그인 하나가 수백 ms 동안 이벤트 루프를 막았다. 그동안 다른 모든 요청이 기다렸다.
- 결정: `verify_password`, `hash_password`를 `asyncio.to_thread`로 부른다. 해시 매개변수(보안 수준)는 바꾸지 않는다.
- 남은 것: 50명이 동시에 로그인하면 로그인 p95 1.42 s. 매개변수를 낮추면 빨라지지만 보안과 맞바꾸는 일이라 R1에서는 그대로 둔다.

## 4. nginx는 api 주소를 다시 찾는다

- 문제: `proxy_pass http://api:8000;`은 nginx가 시작할 때 이름을 한 번만 찾는다. api 컨테이너만 다시 만들면 주소가 바뀌어 web을 재시작할 때까지 502가 났다.
- 결정: `resolver 127.0.0.11 valid=10s`(Docker 내장 DNS)와 변수(`set $api_upstream http://api:8000; proxy_pass $api_upstream;`)를 쓴다. 변수에 URI가 없으므로 요청 경로는 전과 같이 그대로 넘어간다.

## 5. Redis가 멈추면 새 로그인을 받지 않는다

- 상황: 로그인 시도 제한(ADR 0003)은 Redis에서 센다. Redis가 멈추면 셀 수 없다.
- 결정: 제한 없이 로그인을 받지 않는다(지금 동작 유지, 약 10초 뒤 500). 이미 로그인한 사용자는 세션이 DB에 있어 계속 쓴다. 리포트는 대기열 대신 템플릿(ADR 0007)이다.
- 이유: 시도 제한을 끄면 그동안 비밀번호를 무작위로 넣어 보는 공격을 막을 수 없다. 기관용 서비스에서 새 로그인을 잠시 막는 쪽이 덜 위험하다.
- 남은 것: 응답이 일반 500이고 10초를 기다린다. 운영 전에 503과 짧은 연결 제한 시간으로 정리할 수 있다.

## 6. 부하 시험 기준

- 스크립트는 전체와 주소별 p95를 모두 300 ms로 검사한다. 주소별 기준은 어느 주소가 느린지 보이게 하려고 넣었다.
- 로그인은 주소별 기준을 넘는다. 기준을 느슨하게 고치지 않고 결과를 그대로 적는다(PLAN). k6는 "기준 넘음"으로 끝난다.
- k6는 반복마다 쿠키를 지우는 것이 기본이다. 가상 사용자마다 한 번 로그인하고 쿠키를 유지한다(`noCookiesReset: true`).

## 7. 접근성 자동 검사

- axe-core를 Playwright 시험에 넣는다(`@axe-core/playwright`, MPL-2.0, 개발용). 규칙은 WCAG 2.0·2.1·2.2의 A·AA 묶음. 주요 화면 13개를 검사하고, 그중 12개는 1280·390 px 두 폭으로 검사한다.
- 추이 그래프는 Recharts의 키보드 탐색(`accessibilityLayer`)을 끈다. 같은 내용의 표가 있고(DESIGN 11장), 탐색 기능이 `aria-hidden` 안에 포커스를 만들어 위반이 났다.
- 화면 낭독기와 사람의 키보드 확인은 자동화하지 않는다. 목록은 accessibility.md.

## 8. 의존성 취약점

- CI에 `audit` 작업을 더한다. Python 전체(서버, 작업자, 개발 도구, 모델 학습)를 `uv export`로 뽑아 `pip-audit`, 화면은 `npm audit --audit-level=high`.
- 고칠 판이 없고 서버 이미지에 들어가지 않는 개발용 2건(lightgbm CVE-2026-92786, pillow CVE-2026-137940)만 이유를 적고 뺀다(threat-model.md). 새 취약점이 나오면 CI가 멈춘다.
- torch(CPU판)는 PyPI에 없는 판이라 pip-audit이 검사하지 못한다. 학습에만 쓴다.
