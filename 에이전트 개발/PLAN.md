# PLAN: 에이전트 개발 계획

새 세션의 에이전트가 이 문서만 보고 순서대로 개발할 수 있게 쓴 계획이다. 무엇을 만들지는 `SPEC.md`, 어떻게 보일지는 `DESIGN.md`에 있다.

## 1. 새 세션 시작 방법

`에이전트 개발` 폴더에서 새 세션을 열어 아래 문장을 붙여 넣는다.

```text
SPEC.md, DESIGN.md, PLAN.md를 모두 읽고 PLAN.md의 순서대로 개발해 줘.
한 번에 한 단계만 진행하고, 단계마다 검증 결과를 보여준 뒤 멈춰 줘.
내가 "다음"이라고 하면 이어서 진행해. 체크되지 않은 첫 단계부터 시작해 줘.
```

## 2. 에이전트 규칙

1. **한 단계씩 진행한다.** 완료 조건을 모두 통과하기 전에는 다음 단계로 가지 않는다. P5 이후는 사용자 결정(2026-12-23)에 따라 단계마다 검증·커밋하되 멈추지 않고 이어서 진행한다. 검증 실패나 문서와 다르게 해야 할 때만 멈춘다.
2. **실행하지 않은 것을 됐다고 말하지 않는다.** 검증 명령의 실제 출력을 보여준다.
3. **성능 숫자를 지어내지 않는다.** 목표에 못 미치면 그대로 기록하고, 테스트셋을 보며 임계값을 조정하지 않는다.
4. **문서와 다르게 해야 하면 멈추고 묻는다.** 합의되면 해당 문서를 먼저 고친 뒤 코드를 바꾼다.
5. **범위를 넓히지 않는다.** SPEC 1장의 제외 항목은 만들지 않는다.
6. 라이브러리 사용법이 불확실하면 추측하지 말고 설치된 버전의 문서나 소스를 확인한다.
7. 단계가 끝나면 이 문서의 체크박스를 갱신하고 `homework` 저장소에 로컬 커밋을 남긴다. 원격 저장소 푸시는 사용자가 요청할 때만 한다.
8. 비밀번호, 비밀키, 장치 토큰을 코드, 로그, 커밋에 남기지 않는다.
9. 같은 오류를 두 번 고쳐도 해결되지 않으면 원인과 선택지를 정리해 사용자에게 묻는다.

### 개발 환경

- Windows, VS Code의 PowerShell, `.venv` 가상환경(Python 3.13, uv로 설치), Docker Desktop, Node.js
- `mujoco==4.2.0`, `onnxruntime==1.29.0`은 사전 검증에 쓴 조합이다. 나머지는 `pyproject.toml`에 고정한 버전을 쓴다.
- 명령은 PowerShell에서 동작해야 한다. 경로는 `pathlib`으로 다룬다.
- 프로젝트 폴더는 `homework` git 저장소 안의 `에이전트 개발/`이다. 별도 저장소를 만들지 않는다.

## 3. 전체 일정

| 일차 | 단계 | 그날 끝에 있어야 하는 것 |
|---|---|---|
| 1일차 | P0, P1, P2 (완료) | 걷는 로봇, 고장 주입, 데이터 형식 |
| 2일차 | P3, P4 | 목적지로 걸어가는 로봇, 학습 데이터 v2, ONNX 모델과 성능표 |
| 3일차 | P5, P6 | 실시간으로 도는 로봇 4대, 인증·명령·로그가 되는 API |
| 4일차 | P7, P8 | 관제 화면, Docker로 실행되는 완성본, README |

```mermaid
flowchart LR
  P0[P0 준비] --> P1[P1 보행] --> P2[P2 데이터 형식] --> P3[P3 이동·배터리] --> P4[P4 학습·변환]
  P4 --> P5[P5 fleet] --> P6[P6 API] --> P7[P7 화면] --> P8[P8 통합] --> P9[P9 시연 모드 배포]
```

## 4. 단계별 작업

### P0. 프로젝트 준비 ✅

- [x] SPEC 5장의 디렉터리 생성, git 초기화
- [x] `.gitignore`에 `.venv`, `.env`, `data/`, `node_modules/` 추가
- [x] `pyproject.toml`에 의존성, `ruff`, `pytest` 설정
- [x] `shared/`에 채널 순서, 관절 이름, 고장 클래스 정의
- [x] SPEC 3장의 커밋에서 정책과 장면 파일을 `assets/go1/`로 복사
- [x] `THIRD_PARTY_NOTICES.md` 작성

### P1. 보행과 고장 주입 ✅

- [x] `sim/rollout.py`: 정책으로 걷는 에피소드 1개 실행, `--check`로 SPEC 3장 조건 재현
- [x] `sim/faults.py`: 고장 4종 주입
- [x] `sim/render.py`: 640×480 MP4 저장 (기본: 직진 명령, 옆에서 따라가는 카메라)
- [x] 테스트: 관측 48차원 순서, 관절 이름 매핑, 같은 시드의 결과 일치

결과: 정상 20/20 보행, 모터 약화 90% 낙상 15/20, IMU 편향 0.6 낙상 13/20. 사용자가 영상 확인.

### P2. 데이터 형식과 생성 (v1) ✅

- [x] `shared/dataset.py`: 에피소드 Parquet 형식, 에피소드 단위 층화 분할
- [x] `sim/generate.py`: 여러 프로세스로 에피소드 생성, `splits.json`, 요약 출력
- [x] 테스트: 분할 간 에피소드 중복 없음, NaN 없음, 고장 플래그 시점

결과: 2,000 에피소드 13초, 낙상 270개(13.5%), NaN 0. v1은 속도 명령이 고정이라 P3에서 v2로 바꾼다. 형식과 코드는 그대로 쓴다.

### P3. 이동 제어와 배터리 ✅

- [x] `sim/navigation.py`: 목적지 → 속도 명령 (SPEC 6.2), 명령 변화 제한
- [x] 제자리 회전($v_x=0$, $\omega_z\ne0$)이 되는지 확인하고 결과에 따라 SPEC 6.2 확정
- [x] `sim/battery.py`: 소비 전력, 잔량, 충전 (SPEC 6.3)
- [x] `sim/rollout.py`: 에피소드 중 명령을 바꿀 수 있게 확장 (제어기 콜백)
- [x] `sim/generate.py`: v2 데이터 (무작위 목적지 2~4개, 멈춤 0~3초)
- [x] 테스트: 목적지 도착, 정지 명령 시 속도 0, 배터리 감소·충전, 명령 변화 제한

결과: 사각형 경로 정상 20/20 완주·정지, v2 2,000 에피소드(걷기 73%·회전 15%·멈춤 12%, 낙상 18.8%). 사용자가 경로 영상 확인.

**검증**

```powershell
pytest tests/test_navigation.py tests/test_battery.py
python -m sim.navigation --check
python -m sim.render --route square --seed 0 --out data/preview_route.mp4
python -m sim.generate --episodes 50 --out data/smoke_v2 --mode navigation
python -m sim.generate --episodes 2000 --out data/v2 --mode navigation
pytest tests/test_dataset.py
```

**완료 조건**

- 사각형 경로 4개 지점을 순서대로 도착하고, 정지 명령에 멈추고, 넘어지지 않는다 (정상 20회).
- v2 데이터 테스트 통과
- 사용자가 경로 영상을 보고 자연스럽다고 확인한다.

### P4. 학습, 평가, ONNX 변환 ✅

- [x] `ml/windows.py`: 윈도우와 라벨 생성. 경계 시점 단위 테스트 포함
- [x] `ml/models.py`: 오토인코더, 멀티태스크 TCN
- [x] `ml/train.py`: 시드 고정, 조기 종료, 최적 가중치 저장
- [x] `ml/evaluate.py`: SPEC 7.3의 지표, 혼동 행렬, 강도 구간별 성능, 기울기 규칙과 비교
- [x] 임계값은 validation에서만 정해 `thresholds.json`에 저장
- [x] `ml/export.py`: 정규화를 포함해 ONNX로 변환
- [x] 테스트: PyTorch와 ONNX 출력의 최대 절대 오차 $10^{-4}$ 이하
- [x] 로봇 4대 동시 추론 1회의 p50, p95 측정

결과 (test, `artifacts/metrics.json`): 이상 탐지 AUROC 0.868(목표 0.95 미달), 오경보 10분당 2.27건(목표 1건 미달), 고장 분류 Macro-F1 0.914, 의심 관절 Top-1 0.839, 고장 낙상 Recall 0.972. ONNX 오차 최대 1.9e-5, 4대 추론 p95 0.91 ms.
개선 1회 (validation 기준): 클래스 가중치를 역수 → 역수의 제곱근, weight decay 1e-4, dropout 0.2, 오토인코더 80 에포크. validation Macro-F1 0.845 → 0.909. 개선 전 test 결과는 `artifacts/metrics_r0_test.json`.
2회차 후보(채널 표준화 점수)는 validation AUROC +0.019, 오경보 변화 없음이라 적용하지 않았다. 오경보는 멈춤·회전에서 걷기 시작하는 순간에 난다.

**검증**

```powershell
python -m ml.train --data data/v2 --max-epochs 1
python -m ml.train --data data/v2
python -m ml.evaluate --data data/v2 --split test
python -m ml.export
pytest tests/test_windows.py tests/test_export.py
```

**완료 조건:** `artifacts/metrics.json`에 모든 지표가 있고 목표 대비 달성 여부를 표로 보고한다. 변환 오차 테스트 통과, 4대 추론 p95 50 ms 이하.

**목표에 못 미치면:** 라벨과 누수를 먼저 확인하고, validation을 기준으로 최대 2번까지 개선한다. 그 뒤에는 결과를 기록하고 다음 단계로 간다.

### P5. fleet 시뮬레이터 ✅

- [x] `shared/messages.py`: 장치 메시지 Pydantic 모델 (SPEC 9.3)
- [x] `fleet/robot.py`: 로봇 1대의 동작 상태 기계 (SPEC 8.1, 8.3), 이동 제어, 배터리, 고장
- [x] `fleet/scenario.py`: `scenarios/warehouse.json` 읽기, 정해진 시각에 고장 주입
- [x] `fleet/main.py`: 로봇 4대를 실시간으로 돌리고 장치 WebSocket으로 송수신. 끊기면 다시 연결
- [x] `scenarios/warehouse.json`: 지도, 순찰 경로, 충전소, 고장 시나리오
- [x] 테스트: 상태 전이와 명령 수락·거절, 배터리 자동 귀환, 시간 맞춤

**검증**

```powershell
pytest tests/test_fleet.py
python -m fleet.main --scenario scenarios/warehouse.json --dry-run --seconds 120
```

`--dry-run`은 서버 없이 돌리며 로봇별 위치·상태·배터리를 10초마다 출력하고, 제어 주기 지연 p95를 보고한다.

**완료 조건:** 4대가 120초 동안 실시간으로 돌고 제어 주기 지연 p95 20 ms 이하. 시나리오 고장이 정해진 로봇과 시각에 들어간다.

**결과 (2026-12-23):** 120초 실시간 실행에서 제어 주기 지연 p50 0.98 ms, p95 1.57 ms, 최대 3.67 ms, 시계 재조정 0회. C호 고장이 정확히 90.00초에 들어갔다. D호가 69.6초에 배터리 10% 미만으로 자동 귀환해 97.7초에 충전을 시작했다. 처음 정한 모터 약화 0.8은 실시간 실행에서 9초 뒤 넘어져 0.6으로 낮췄다 (SPEC 11 표). 학습 데이터와 같은 코드로 센서 값을 만들도록 `sim.rollout.Walker`로 한 주기 처리를 분리했고, 바꾸기 전후 기록이 완전히 같음(최대 차이 0.0)을 확인했다. `tests/test_fleet.py` 15개 통과.

### P6. API ✅

- [x] `api/db.py`: SQLModel 테이블 (SPEC 10장), 시작 시 계정·로봇 생성
- [x] `api/auth.py`: 로그인, JWT, 권한 의존성, bcrypt
- [x] 장치 WebSocket: 인증, 텔레메트리 수신, 명령 전달, 응답 시간 초과
- [x] 추론 서비스: 로봇별 최근 64프레임 버퍼, 4대 묶음 추론
- [x] 경고 판정과 이상 이벤트 열기·닫기 (SPEC 8.2), 연결 끊김 감시
- [x] 대시보드 WebSocket: 인증, `fleet`·`detail`·`log`·`command_update` 전송, 구독
- [x] REST 엔드포인트와 오류 형식 (SPEC 9.2)
- [x] 텔레메트리 1초 단위 저장과 24시간 정리
- [x] 테스트: 로그인 성공·실패, 토큰 없음 401, 조회자 명령 403, 명령 왕복, 연결 끊김 로그, 이상 이벤트, 로그 필터
- [x] 실제 대시보드 메시지를 `web/src/mocks/`에 저장

**검증**

```powershell
pytest tests/test_auth.py tests/test_api.py tests/test_state.py
uvicorn api.main:app --port 8000
python -m fleet.main --scenario scenarios/warehouse.json --api ws://localhost:8000
```

**완료 조건:** fleet을 붙여 10분 돌렸을 때 시나리오 고장 로봇에서 이상 이벤트가 열린다. 나머지 로봇에서 열린 이상 이벤트 수는 오경보로 그대로 보고한다. 명령이 로봇까지 갔다가 결과가 돌아온다.

**결과 (2026-12-23):** `test_auth` 10개, `test_api` 9개, `test_state` 9개 통과. fleet을 붙여 10분 실시간 실행 (`tools/record_dashboard.py --script`):

- C호 고장(모터 약화 0.6)은 주입 직후 이상 이벤트가 열리고 1초 뒤 "모터 약화, 앞왼쪽 무릎"(확률 100%)으로 분류됐다. 다만 59초 뒤 넘어져 시나리오를 0.5로 낮췄다 (300초 실행 0/5 낙상, SPEC 11).
- A호 외란은 "외부 충격"(68%)으로 분류됐고 넘어지지 않았다.
- 명령 5건 왕복: 이동 → 수락 → 도착(완료), 정지·재개 수락, 충전 중 재개는 거절(지금 상태에서 받을 수 없음).
- 고장 없는 로봇의 이상 이벤트(오경보) 14건 (로봇 3대 × 10분). D호 9건은 직선 왕복 끝의 180° 회전에서 났다 → 경로를 직사각형으로 바꿨다 (SPEC 11). 고장 없는 시나리오의 정식 측정은 P8에서 한다.
- 추론 p95 1.14 ms (4대 묶음), 로봇 데이터 수신 → 대시보드 수신 p95 76 ms.
- 실제 메시지를 `web/src/mocks/`에 저장했다.

### P7. 화면 ✅

- [x] DESIGN 2~4장의 토큰을 CSS 변수로 정의, 글꼴 포함
- [x] 로그인 화면, 토큰 저장, 만료 처리, 권한별 메뉴
- [x] 저장한 메시지로 관제 화면 구현: 요약 줄, 지도, 로봇 목록, 선택한 로봇 패널
- [x] 실제 WebSocket 연결, 다시 연결, 위치 보간
- [x] 원격 명령: 버튼, 지도 클릭 목적지, 상태 표시
- [x] 로봇 상세: 발자국 기록, 원인 후보, 로봇 그림, 관절 토크 차트
- [x] 작업 로그 화면 (필터, 더 보기), 모델 성능 화면
- [x] 빈 상태와 오류 상태 문구

**검증**

```powershell
npm --prefix web run lint
npm --prefix web run build
npm --prefix web run dev
```

**완료 조건:** DESIGN 10장의 확인 목록을 모두 통과한다. 관리자·조회자 각각 1280×720과 375×812 화면을 캡처해 보여준다.

**결과 (2026-12-23):** `npm run lint`(eslint + tsc), `npm run build` 통과. api와 fleet을 실제로 띄우고 Chrome(playwright-core)으로 관리자·조회자 각각 1280×720, 375×812를 캡처했다. 콘솔 오류 0건, 화면 글자에 코드 이름(`FL_calf`, `motor_weak`, `patrolling` 등) 0건.

DESIGN 10 확인: 정상일 때 주황·빨강 없음, 상태는 아이콘+글자, 로봇은 글자(A~D)로 구분, 다리 순서는 모든 구역에서 앞왼쪽·앞오른쪽·뒤왼쪽·뒤오른쪽, 1280×720에서 지도·목록·상태 문장이 함께 보임, 숫자는 `tabular-nums`, 조회자에게 명령 버튼 없음, 글꼴은 `@fontsource`로 포함.

고친 것: SVG 안의 포커스 외곽선이 지도 단위(m)로 그려져 크게 번지던 문제, 캔버스 차트가 CSS 변수 색을 못 읽던 문제, 지도 높이가 정해지지 않아 아래 패널을 덮던 문제.

### P8. 통합과 마무리 ✅

- [x] `fleet`, `api`, `web` Dockerfile과 `docker-compose.yml`, 상태 확인 설정
- [x] nginx에서 `/api`, `/ws` 연결
- [x] 고장 없는 시나리오로 10분 실행해 실시간 오경보 수 측정 (SPEC 7.3)
- [x] README: 소개, 실행 방법, 구조, 화면 캡처, 성능표, 한계, 출처
- [~] 인터넷을 끊고 전체 시연 1회 (부분: 아래 참고)

**검증**

```powershell
docker compose down
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost:8080/api/health
```

**완료 조건:** 폴더를 새로 복제하고 README만 따라 해도 실행된다. 로그인, 4대 관제, 명령, 로그 조회, 이상 감지가 모두 동작한다.

**결과 (2026-12-23):** `docker compose up --build` 후 api(healthy), fleet, web이 모두 뜨고 로봇 4대가 연결됐다. nginx(8080)를 거쳐 로그인, REST, 대시보드 WebSocket이 동작하고 화면 캡처에서 콘솔 오류가 없었다.

- 고장 없는 시나리오 10분 (`fleet --no-faults`): 이상 이벤트 13건 / AI 판정 33.8 로봇·분 = 10 로봇·분당 3.85건 (목표 1.0 미달, SPEC 13). 모두 "알 수 없는 이상".
- 로봇 데이터 수신 → 대시보드 수신 p95 16 ms, 4대 묶음 추론 p95 1.0 ms.
- 고친 것: 폴더 이름이 한글이라 compose 프로젝트 이름이 비어 `name:`을 넣었다. fleet 이미지에 pandas가 없어 `shared/dataset.py`의 pandas를 함수 안에서 불러오게 했다. api 이미지에 시나리오 검증용 mujoco를 넣었다.
- 인터넷 차단 시연: 실제로 네트워크를 끊지는 못했다. 대신 빌드 결과에 외부 주소(글꼴·CDN)가 없음을 확인했다. Docker 이미지 첫 빌드에는 인터넷이 필요하다.

### P9. 시연 모드 배포 (Vercel) ✅

- [x] 로컬 전체 실행에서 대시보드 메시지를 3~5분 녹화해 `web/public/demo/` 에 저장 (압축 전 10 MB 이하)
- [x] `VITE_MODE=demo` 빌드: 로그인 없이 녹화 재생, 명령은 흉내, 시연 모드 안내 (DESIGN 5.6)
- [x] `vercel.json`: 정적 빌드 설정, SPA 경로 처리
- [x] 번들에 비밀 값·로컬 주소가 없는지 확인
- [x] `vercel --prod`로 배포하고 공개 주소에서 화면 확인

**검증**

```powershell
npm --prefix web run build:demo
vercel --prod
```

**완료 조건:** 공개 주소에서 로봇 4대가 움직이고, 이상 감지 장면이 재생되고, 시연 모드 안내가 보인다.

**결과 (2026-12-23):** 공개 주소 <https://go1-control-room.vercel.app>. Docker 전체 실행에서 nginx를 거쳐 300초를 녹화했고, 줄인 뒤 `record.jsonl` 9.9 MB(메시지 12,796개)다. 공개 주소에서 Chrome으로 관제·상세·로그·모델 화면과 375px 화면을 열었고 콘솔 오류는 0건이었다. 로봇 4대가 움직이고, 상세 화면에 발자국·토크·원인 후보가 재생되며, 시연 모드 안내가 보인다. 번들과 녹화에서 토큰·비밀번호·비밀키 문자열은 0건이었다. 응답에 `X-Robots-Tag: noindex`가 붙는다.

## 5. 일정이 밀릴 때

아래 순서대로 줄이고, 줄일 때마다 사용자에게 알리고 SPEC을 고친다.

1. 낙상 예측 헤드 제외 (이상 탐지와 고장 분류만)
2. 관절 토크 차트 제외
3. 모델 성능 화면을 README의 표로 대체
4. 로봇 4대 → 3대

**줄이지 않는 것:** 로그인과 권한, 원격 명령 왕복, 작업 로그, 지도, 에피소드 단위 분할, 테스트셋 평가, Docker 실행

| 시점 | 기준 | 못 지켰다면 |
|---|---|---|
| 2일차 끝 | P4 완료 | 추가 개선 없이 현재 모델 사용 |
| 3일차 끝 | API에 fleet 연결 | 1번 축소 적용 |
| 4일차 점심 | 관제 화면 동작 | 2~4번 축소 적용 |

## 6. 시연 순서 (약 5분)

1. **로그인:** 조회자로 들어가 명령 버튼이 없음을 보여주고, 관리자로 다시 로그인한다.
2. **관제:** 4대가 순찰하는 지도, 로봇 목록, 배터리를 보여준다.
3. **원격 명령:** 한 대를 정지·재개하고, 지도를 클릭해 목적지로 보낸다. 로그에 명령과 결과가 남는다.
4. **이상 감지:** 시나리오 고장이 들어간 로봇에 "이상 감지"가 뜨고, 상세에서 발자국 무늬가 깨진 모습과 원인 후보를 보여준다. 충전소로 귀환시킨다.
5. **작업 로그와 모델 성능:** 로그를 로봇·종류로 거르고, 모델 성능과 한계를 설명한다.

## 7. 전체 완료 기준

- [x] SPEC 4장의 F1~F12가 모두 동작한다.
- [x] `docker compose up --build`만으로 실행된다.
- [x] README의 성능 숫자가 `artifacts/metrics.json`과 같다.
- [x] 시뮬레이션 데이터와 시연용 배터리 모델이라는 한계가 README와 화면에 적혀 있다.
- [x] 비밀 값이 저장소에 없다.
