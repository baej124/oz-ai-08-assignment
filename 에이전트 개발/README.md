# 보행 관제실: 4족보행 로봇 관제·모니터링 대시보드

여러 대의 4족보행 로봇(Unitree Go1, MuJoCo 시뮬레이션)의 **위치, 배터리, 작업 로그**를 웹에서 실시간으로 보고, **정지·재개·충전소 귀환·목적지 이동**을 원격으로 명령하는 관제 대시보드입니다. 로봇이 보내는 관절 센서 값을 AI 모델이 0.1초마다 판정해 **이상 감지, 고장 종류, 의심 관절, 낙상 위험**을 함께 보여줍니다.

- 공개 시연(녹화 재생): <https://go1-control-room.vercel.app> (아래 "시연 모드" 참고)
- 자세한 요구사항: [SPEC.md](SPEC.md) · 화면 규칙: [DESIGN.md](DESIGN.md) · 개발 기록: [PLAN.md](PLAN.md)

![관제 화면 (관리자, 1280×720)](docs/screens/control-admin-1280.png)

## 무엇을 하나

| 기능 | 내용 |
|---|---|
| 실시간 관제 | 창고 지도(24 m × 16 m)에 로봇 4대의 위치·방향·최근 60초 자취. 로봇 목록에 상태와 배터리 |
| 원격 명령 | 정지, 재개, 충전소로 귀환, 지도 클릭으로 목적지 지정. "보내는 중 → 수락됨 / 거절됨: 사유 / 응답 없음" 표시 |
| 배터리 | 관절 출력으로 소모 계산, 20% 미만 경고, 10% 미만 자동 귀환, 충전 후 작업 복귀 (시연용 가정값) |
| AI 판정 | 이상 점수(1D-CNN 오토인코더), 고장 분류·의심 관절·낙상 확률(멀티태스크 TCN). ONNX로 서버에서 4대 묶음 추론 |
| 작업 로그 | 상태 변화, 명령, 배터리, 이상 이벤트, 연결을 "누가 무엇을" 문장으로 저장. 로봇·종류·수준·기간 필터, 이상 이벤트 근거 펼치기 |
| 로그인 | JWT, 관리자(명령 가능)와 조회자(보기만) |

## 구조

```mermaid
flowchart LR
  FLEET["fleet<br/>로봇 4대 시뮬레이터<br/>MuJoCo + 보행 정책"] -- "장치 WebSocket<br/>텔레메트리 0.1초 ↑ 명령 ↓" --> API
  API["api<br/>FastAPI + ONNX Runtime<br/>인증·판정·로그"] --> DB[("SQLite")]
  WEB["web<br/>nginx + React"] -- "REST + 대시보드 WebSocket" --> API
```

- `fleet`은 실제 로봇 자리에 있는 별도 서비스입니다. 장치 WebSocket으로만 통신하므로 실물 로봇으로 바꿔도 `api`와 `web`은 그대로 씁니다.
- 학습 데이터와 실시간 서빙이 같은 코드(`sim.rollout.Walker`, `shared.features`)로 센서 값을 만들고, 정규화는 ONNX 그래프 안에 있습니다.

| 폴더 | 내용 |
|---|---|
| `shared/` | 채널 순서, 고장 클래스, 데이터 형식, 장치 메시지 스키마 |
| `sim/` | 보행, 이동 제어, 배터리, 고장 주입, 학습 데이터 생성 |
| `ml/` | 윈도우 생성, 학습, 평가, ONNX 변환 |
| `fleet/` | 로봇 4대 실시간 실행, 상태 기계, 시나리오 |
| `api/` | FastAPI 앱, 인증, 허브(추론·판정·명령·로그) |
| `web/` | React + TypeScript + Vite 화면 |
| `tools/` | 대시보드 녹화, 시연 묶음 만들기 |

## 실행 (Docker)

필요한 것: Docker Desktop (GPU 불필요)

```powershell
cp .env.example .env
# .env를 열어 JWT_SECRET(32자 이상), ADMIN_PASSWORD, VIEWER_PASSWORD,
# DEVICE_TOKENS(로봇마다 16자 이상)를 채운다. 비어 있으면 api가 시작하지 않는다.
docker compose up --build -d
docker compose ps
Invoke-RestMethod http://localhost:8080/api/health
```

브라우저에서 <http://localhost:8080>을 열고 `.env`의 관리자 또는 조회자 계정으로 로그인합니다. 시나리오(`scenarios/warehouse.json`)대로 90초에 C호의 앞왼쪽 무릎 모터가 약해지고, 150초에 A호가 외부 충격을 받습니다. D호는 배터리가 적은 상태로 시작해 약 70초에 스스로 충전소로 돌아갑니다.

- 시연을 처음부터 다시: 관리자 토큰으로 `POST /api/demo/reset`, 또는 `docker compose restart fleet`
- 끄기: `docker compose down` (기록까지 지우려면 `-v`)

### 로컬 개발

```powershell
uv venv --python 3.13 .venv
uv pip install --python .venv/Scripts/python.exe -e ".[sim,ml,api,fleet,dev]"
# .env를 셸에 읽은 뒤
uvicorn api.main:app --port 8000
python -m fleet.main --api ws://localhost:8000
npm --prefix web ci; npm --prefix web run dev     # http://localhost:5173
```

검사: `ruff check .`, `pytest` (101개), `npm --prefix web run lint`, `npm --prefix web run build`

## 시연 모드 (공개 배포)

Vercel 같은 정적 호스팅은 시뮬레이션과 WebSocket 서버를 돌릴 수 없어서, 공개 주소에는 **로컬 전체 실행에서 녹화한 5분짜리 관제 기록을 재생하는 화면**만 올렸습니다 (SPEC F13).

- 로그인 없이 관리자 화면이 열리고, 위쪽에 시연 모드 안내가 항상 보입니다.
- 명령 버튼을 누르면 "시연 모드라 실제로 전달하지 않았습니다."라고 적고 아무 데도 보내지 않습니다.
- 녹화: `python -m tools.record_dashboard --script` → `python -m tools.build_demo` → `web/public/demo/` (9.9 MB)
- 공개 주소: <https://go1-control-room.vercel.app>
- 빌드: `npm --prefix web run build:demo`, 배포: `web/`에서 `vercel --prod`
- 주소를 직접 열거나 새로 고치면 녹화가 처음부터 재생되어, 상세 화면의 AI 판정은 몇 초 뒤(창 64프레임이 찰 때)부터 보입니다.

## 성능

### 모델 (시뮬레이션 테스트셋, 에피소드 302개)

임계값은 검증셋으로만 정했습니다. r0은 첫 학습, r1은 검증셋을 보고 개선한 최종 모델입니다.

| 지표 | 목표 | r0 | r1 (최종) |
|---|---|---:|---:|
| 이상 탐지 윈도우 AUROC | ≥ 0.95 | 0.866 | **0.868 (미달)** |
| 정상 주행 10분당 오경보 이벤트 | ≤ 1.0 | 3.03 | **2.27 (미달)** |
| 고장 분류 Macro-F1 | ≥ 0.85 | 0.842 | **0.914** |
| 의심 관절 Top-1 | ≥ 0.80 | 0.835 | **0.839** |
| 고장 낙상 Recall | ≥ 0.80 | 1.000 | **0.972** (평균 0.66초 전) |

고장 종류별 감지율: 모터 약화 64%(약한 강도 46%), 관절 마찰 100%, 자세 센서 오차 100%, 외부 충격 74%. 외부 충격 낙상 Recall은 모델 88%, 단순 기울기 규칙 42%입니다.

### 실시간 관제 (Docker, 로봇 4대)

| 항목 | 기준 | 결과 |
|---|---|---|
| 제어 주기 지연 p95 | ≤ 20 ms | 1.6 ms (120초 실행) |
| 4대 묶음 추론 p95 | ≤ 50 ms | 1.0 ms |
| 로봇 데이터 수신 → 대시보드 수신 p95 | ≤ 300 ms | 16 ms (nginx 경유) |
| 시나리오 고장 감지 (C호 모터 약화 0.5) | | 주입 후 약 1초, "모터 약화, 앞왼쪽 무릎" (확률 98%) |
| 고장 없는 10분 실행의 오경보 | 10분당 ≤ 1.0 | **10 로봇·분당 3.85건 (미달)**, 13건 모두 "원인을 특정할 수 없는 이상" |

오경보는 숨기지 않고 화면과 로그에 그대로 보여줍니다. 대부분 멈춤·제자리 회전에서 걷기로 바뀌는 순간에 납니다.

## 화면

| 관제 (조회자, 명령 버튼 없음) | 모바일 375×812 |
|---|---|
| ![](docs/screens/control-viewer-1280.png) | ![](docs/screens/control-admin-375.png) |

| 로봇 상세 | 모델 성능 |
|---|---|
| ![](docs/screens/detail-admin-1280.png) | ![](docs/screens/model-1280.png) |

## 한계

- 모든 데이터가 MuJoCo 시뮬레이션입니다. 실물 로봇에서 같은 성능이 나온다고 주장할 수 없습니다.
- 위치는 시뮬레이터의 참값입니다. 위치 추정 오차, 장애물, 로봇 간 충돌을 다루지 않고 목적지까지 직선으로 갑니다.
- 배터리 모델은 시연용 가정값이며 5배속으로 소모합니다.
- 고장은 순간적으로 들어가는 단순 모델입니다. 서서히 진행되는 고장이나 복합 고장은 없습니다.
- 이상 탐지의 AUROC와 오경보 목표를 달성하지 못했습니다. 오토인코더가 학습 범위를 벗어난 정상 동작(특히 동작 전환)을 이상으로 보는 경우가 있습니다.
- 약한 모터 약화는 절반 정도만 감지합니다. 외부 충격 낙상은 0.3초 안팎에 끝나 미리 경고할 근거가 거의 없습니다.
- 인터넷 연결 없이 동작하도록 글꼴과 모든 화면 자원을 묶어 두었지만, Docker 이미지를 처음 빌드할 때는 패키지를 내려받아야 합니다.

## 출처

- 보행 정책, 장면: [quant-control-bench](https://github.com/Happynood/quant-control-bench) (MIT), [MuJoCo Playground](https://github.com/google-deepmind/mujoco_playground) (Apache-2.0), [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie) Go1 (BSD-3-Clause)
- 글꼴: IBM Plex Sans KR (SIL Open Font License 1.1), `@fontsource/ibm-plex-sans-kr`
- 자세한 고지는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
