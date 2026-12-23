# SPEC: 4족보행 로봇 관제·모니터링 대시보드

| 항목 | 내용 |
|---|---|
| 서비스 이름 | 보행 관제실 (가칭) |
| 저장소 위치 | `homework/에이전트 개발/` (프로젝트 이름 `quadruped-monitor`) |
| 작성일 | 2026-12-23 (주제 변경 반영) |
| 관련 문서 | 화면 규칙은 `DESIGN.md`, 개발 순서는 `PLAN.md` |

문서끼리 내용이 다르면 기능·데이터·API는 이 문서를, 화면은 `DESIGN.md`를 따른다.

## 1. 개요

여러 대의 4족보행 로봇(Unitree Go1, MuJoCo 시뮬레이션)이 가상 창고를 순찰한다. 관리자는 **웹 대시보드**에서 로봇마다 현재 위치, 배터리, 작업 상태, 작업 로그를 원격으로 확인하고 정지·재개·충전소 귀환·목적지 지정 명령을 내린다. 백엔드는 로봇에서 들어오는 센서 데이터로 AI 이상 탐지를 돌려, 고장 난 로봇을 대시보드에 표시하고 원인 후보를 보여준다.

**사용자**

| 역할 | 할 수 있는 일 |
|---|---|
| 관리자 (`admin`) | 모든 화면 보기, 원격 명령, 시연 초기화 |
| 조회자 (`viewer`) | 모든 화면 보기. 명령 버튼은 보이지 않는다 |

**사용자가 답을 얻어야 하는 질문**

1. 로봇들이 지금 어디에 있고 무엇을 하고 있나?
2. 배터리가 부족하거나 연결이 끊긴 로봇이 있나?
3. 이상이 생긴 로봇은 어느 것이고, 어느 관절의 무슨 문제인가?
4. 언제 무슨 일이 있었고, 누가 어떤 명령을 내렸나?

### 이번 버전에 포함하지 않는 것

실물 로봇 연결, 공개 URL 배포, 장애물 회피와 경로 계획(목적지까지 직선 이동), 로봇 간 충돌, 휴머노이드, 회원 가입·비밀번호 변경, 모바일 앱, LLM 진단 리포트

### 원래 계획에서 바뀐 점

처음 계획은 "로봇 1대의 녹화 로그를 재생하며 이상을 탐지하는 서비스"였다. 과제 조건(웹서비스 기술)에 맞춰 아래처럼 바꿨다.

| 항목 | 처음 계획 | 바뀐 계획 |
|---|---|---|
| 대상 | 로봇 1대, 녹화 재생 | 로봇 4대, 실시간 시뮬레이션 |
| 화면 중심 | 로봇 영상과 발자국 기록 | 창고 지도, 로봇 목록, 작업 로그 |
| 제어 | 재생·일시정지만 | 정지, 재개, 충전소 귀환, 목적지 지정 |
| 인증 | 없음 | 로그인(JWT), 관리자·조회자 권한 |
| AI | 이상 탐지, 고장 분류, 낙상 예측, LLM 리포트 | 이상 탐지, 고장 분류, 낙상 예측 (LLM 제외) |
| 재사용 | — | P0~P2의 정책·시뮬레이션·고장 주입·데이터 형식 |

## 2. 사용 흐름

1. 관리자가 로그인한다.
2. 관제 화면에서 창고 지도 위의 로봇 4대와 로봇 목록(상태, 배터리, 작업)을 본다.
3. 로봇 하나를 고르면 상세 패널에 위치, 속도, 배터리, 발자국 기록, AI 상태가 나온다.
4. 지도를 클릭해 목적지를 지정하거나, 정지·재개·귀환 명령을 보낸다. 명령 결과가 작업 로그에 남는다.
5. 배터리가 부족하면 경고가 뜨고, 기준 아래로 떨어지면 로봇이 스스로 충전소로 돌아간다.
6. 시연 시나리오에 따라 한 로봇에 고장이 생기면 "이상 감지"가 뜨고, 원인 후보와 의심 관절을 확인한다.
7. 작업 로그 화면에서 기간·로봇·종류로 걸러 지난 기록을 본다.

## 3. 사전 검증 결과

### 3.1 보행 정책 (처음 계획 때 검증)

**검증 환경:** Linux CPU, Python 3.13, `mujoco 4.2.0`, `onnxruntime 1.29.0`

**정책 출처:** [Happynood/quant-control-bench](https://github.com/Happynood/quant-control-bench) (MIT)

- 커밋 `b2b9847184ca880ae5c33eb9f5d84428f2e9f81a`
- `web/assets/onnx/policy_fp32.onnx`, SHA-256 `aa130f16ab72c314b5f93222696f0a77c896cef28a5f9efdd783bad515ed8922`
- `web/assets/scene/` 전체

**보행 확인:** 정상 조건 20회(각 10초) 모두 넘어지지 않았다. 속도 0.5 m/s에서 보행 주파수 1.75 Hz, 1.0 m/s에서 2.63 Hz이며 대각선 다리가 함께 움직이는 trot 보행이다.

**고장 주입 결과** (조건당 20회, 3초에 주입, 이후 7초 관찰)

| 고장 | 강도 | 낙상 (Linux) | 낙상 (Windows, P1) | 주입 후 낙상까지 중앙값 (Linux / Windows) |
|---|---|---|---|---|
| 모터 약화 | 50% | 0/20 | 0/20 | 해당 없음 |
| 모터 약화 | 70% | 0/20 | 6/20 | 해당 없음 / 3.85초 |
| 모터 약화 | 90% | 7/20 | 15/20 | 1.72초 / 1.10초 |
| 관절 마찰 | +5 N·m | 0/20 | 0/20 | 해당 없음 |
| 관절 마찰 | +15 N·m | 1/20 | 6/20 | 1.98초 / 1.06초 |
| IMU 편향 | 0.4 | 0/20 | 0/20 | 해당 없음 |
| IMU 편향 | 0.6 | 14/20 | 13/20 | 1.81초 / 1.96초 |
| 외란 | 2 m/s | 4/20 | 8/20 | 0.35초 / 0.32초 |
| 외란 | 3 m/s | 13/20 | 11/20 | 0.28초 / 0.26초 |

Windows 측정은 대상 관절과 속도 명령을 시드로 무작위로 정했다. 사전 검증과 조건이 완전히 같지 않아 모터 약화·마찰의 낙상 수가 다르다. 숫자를 맞추지 않고 그대로 기록한다.

### 3.2 정지 명령 (주제 변경 때 검증)

- 정책에 속도 명령 (0, 0, 0)을 주면 네 발을 모두 디딘 채 서 있다. 10초 동안 이동 거리 0.00 m.
- 걷다가 명령을 0으로 바꿔도 넘어지지 않았다.
- 그래서 정지는 별도 제어기 없이 **속도 명령을 0으로 두는 것**으로 구현한다.

**설계에 반영한 점**

- 정책이 약한 고장을 스스로 보상한다. 그래서 낙상만으로는 고장을 알 수 없고, 이상 탐지가 따로 필요하다.
- 외란에 의한 낙상은 0.3초 안팎에 끝나 미리 경고할 근거가 없다. 낙상 예측 지표는 고장과 외란으로 나눠 보고한다.
- 실시간 운용에서는 속도 명령이 계속 바뀌고 멈춤 구간도 있다. 학습 데이터도 같은 이동 제어기로 만들어야 정상 동작을 이상으로 오인하지 않는다 (6.3).

## 4. 기능 요구사항

| ID | 기능 | 완료 조건 |
|---|---|---|
| F1 | 로그인과 권한 | 관리자·조회자 로그인. 토큰 없이 API·WebSocket에 접근하면 401. 조회자의 명령 요청은 403 |
| F2 | 로봇 목록 | 4대의 이름, 상태, 배터리, 현재 작업, 마지막 수신 시각을 1초 이내 지연으로 표시 |
| F3 | 위치 지도 | 창고 지도 위에 로봇 위치와 방향을 5 Hz 이상으로 갱신. 최근 60초 이동 자취, 순찰 경로, 충전소 표시 |
| F4 | 배터리 | 잔량(%), 예상 남은 시간 표시. 20% 미만 경고, 10% 미만 자동 귀환, 충전소에서 충전 |
| F5 | 원격 제어 | 정지, 재개, 충전소 귀환, 목적지 지정(지도 클릭). 로봇의 수락·완료·실패 응답을 화면과 로그에 표시 |
| F6 | 작업 로그 | 상태 변화, 명령, 배터리 경고, 이상 이벤트, 연결 끊김을 DB에 저장. 로봇·종류·기간으로 걸러 조회 |
| F7 | 연결 상태 | 로봇 데이터가 2초 넘게 오지 않으면 "연결 끊김"으로 표시하고 로그에 남김 |
| F8 | 이상 탐지 | 로봇마다 0.1초마다 이상 점수 갱신. 이상이면 지도·목록·상세에 표시 |
| F9 | 고장 분류·낙상 예측 | 원인 후보 5개 클래스 확률, 의심 관절, 1초 내 낙상 확률 표시 |
| F10 | 로봇 상세 | 선택한 로봇의 발자국 기록, 관절 토크, AI 상태, 최근 로그 |
| F11 | 모델 성능 | 테스트셋 지표와 한계를 한 화면에 표시 |
| F12 | 시연 시나리오 | 정해진 시각에 정해진 로봇에 고장을 주입하는 시나리오 파일. 관리자가 시연 초기화 가능 |

## 5. 아키텍처

```mermaid
flowchart LR
  subgraph offline["오프라인 (내 PC의 .venv)"]
    NAV["MuJoCo + 보행 정책<br/>+ 이동 제어기 + 고장 주입"] --> DS[("에피소드 Parquet")]
    DS --> TR["PyTorch 학습·평가"]
    TR --> OX["ONNX 모델<br/>+ thresholds.json"]
  end
  subgraph compose["Docker Compose"]
    FLEET["fleet<br/>로봇 4대 시뮬레이터"]
    API["api<br/>FastAPI + ONNX Runtime"]
    DB[("SQLite")]
    WEB["web<br/>nginx + React"]
    FLEET -- "장치 WebSocket<br/>텔레메트리 ↑ 명령 ↓" --> API
    WEB -- "REST + 대시보드 WebSocket" --> API
    API --> DB
  end
  OX --> API
```

**왜 `fleet`을 따로 두는가:** 실제 관제 시스템에서 로봇은 서버 밖의 장치다. 시뮬레이터를 별도 서비스로 두고 장치 WebSocket으로만 통신하게 하면, 나중에 실물 로봇으로 바꿔도 API와 화면을 고치지 않아도 된다. `fleet`은 화면을 그리지 않으므로 컨테이너 안에서 MuJoCo를 그래픽 설정 없이 돌릴 수 있다.

### 구성 요소

| 구성 요소 | 책임 | 기술 |
|---|---|---|
| `sim` | 보행, 이동 제어, 배터리, 고장 주입, 학습 데이터 생성 | MuJoCo, ONNX Runtime |
| `fleet` | 로봇 4대를 실시간으로 돌리고 API와 통신 | `sim` + asyncio, websockets |
| `ml` | 윈도우 생성, 학습, 평가, ONNX 변환 | PyTorch 2.x, scikit-learn |
| `api` | 인증, REST, WebSocket, AI 추론, 상태 판정, 로그 저장 | FastAPI, SQLModel, SQLite, PyJWT |
| `web` | 관제 화면 | React, TypeScript, Vite, uPlot |

학습과 서빙이 다른 전처리를 쓰는 사고를 막기 위해 **정규화는 ONNX 그래프 안에 넣고**, 채널 순서는 `shared/channels.py` 한 곳에서만 정의한다. 장치 메시지 형식도 `shared/`에 Pydantic 모델로 한 번만 정의하고 `fleet`과 `api`가 함께 쓴다.

### 디렉터리

```text
에이전트 개발/
├─ SPEC.md  DESIGN.md  PLAN.md  README.md  THIRD_PARTY_NOTICES.md
├─ docker-compose.yml  .env.example  pyproject.toml
├─ shared/        # 채널 순서, 클래스, 데이터 형식, 장치 메시지 스키마
├─ sim/           # rollout.py  faults.py  navigation.py  battery.py  generate.py  render.py
├─ fleet/         # main.py  robot.py  scenario.py  Dockerfile
├─ ml/            # windows.py  models.py  train.py  evaluate.py  export.py
├─ api/           # main.py  auth.py  routers/  services/  db.py  Dockerfile
├─ web/           # src/  nginx.conf  Dockerfile
├─ assets/go1/    # 정책 ONNX, 장면 XML, STL
├─ artifacts/     # 학습된 ONNX, thresholds.json, metrics.json
├─ scenarios/     # 창고 지도와 시연 시나리오 (JSON)
├─ data/          # 학습 데이터 (git 제외)
└─ tests/
```

## 6. 시뮬레이션과 데이터

### 6.1 시뮬레이션 설정

| 항목 | 값 |
|---|---|
| 물리 스텝 / 제어 주기 | 0.004초 / 0.02초 (50 Hz, 제어 1회당 물리 5스텝) |
| 목표 관절각 | $q^{*} = q_0 + 0.5\,a$ |
| 초기 자세 | keyframe `home` |
| 센서 노이즈 | 균등분포. 관절각 0.03, 관절속도 1.5, 자이로 0.2, 중력 0.05, 선속도 0.1 |
| 낙상 정의 | 몸통 up 벡터 z < 0.5 또는 몸통 높이 < 0.15 m |

**정책 입력 48차원 순서:** 선속도(3), 자이로(3), 중력 방향(3), $q-q_0$(12), 관절속도(12), 직전 액션(12), 속도 명령(3)

**관절 순서는 FR, FL, RR, RL이다.** 화면은 FL, FR, RL, RR 순서로 배치하므로 이름으로 매핑하고 인덱스를 직접 쓰지 않는다.

### 6.2 이동 제어기 `sim/navigation.py`

목적지 좌표를 받아 속도 명령 $(v_x, v_y, \omega_z)$를 만든다. 경로 계획 없이 목적지를 향해 직선으로 간다.

| 항목 | 값 |
|---|---|
| 속도 명령 범위 | $v_x\in\{0\}\cup[0.4,1.0]$, $v_y=0$, $\omega_z\in[-0.5,0.5]$ |
| 방향 제어 | $\omega_z = \mathrm{clip}(1.5\,e_\psi, \pm0.5)$, $e_\psi$는 목적지 방향과의 각도 차 |
| 속도 | 거리 2 m 이상이면 1.0, 그 아래는 거리에 비례해 줄이되 최소 0.4. $|e_\psi|>60°$이면 0.4 |
| 도착 | 거리 0.3 m 이내면 도착, 명령 0 |
| 명령 변화 제한 | $v_x$ 1.0 m/s², $\omega_z$ 2.0 rad/s² (급격한 변화 방지) |

- 정책은 $v_x \ge 0.4$에서 학습됐으므로 제자리 회전이 되는지 P2에서 확인한다. 안 되면 최소 회전 반경을 지켜 돌아간다.
- 위치는 시뮬레이터의 몸통 좌표를 쓴다. 실제 로봇이라면 위치 추정이 필요하지만 이번 범위가 아니다.

### 6.3 배터리 모델 `sim/battery.py`

실제 Go1 배터리 사양이 아니라 **시연용 가정값**이다. 화면에도 "시연용 배터리 모델"이라고 적는다.

| 항목 | 값 |
|---|---|
| 용량 | 100 Wh (가정) |
| 소비 전력 | 기본 60 W + 관절 기계 출력 $\sum_j |\tau_j \dot q_j|$ |
| 시연 배속 | 5배 (완충에서 약 8~10분이면 바닥나도록) |
| 충전 | 충전소에서 초당 1% |
| 경고 / 자동 귀환 | 20% 미만 / 10% 미만 |

### 6.4 고장 주입

| 클래스 | 주입 방법 | 강도 범위 |
|---|---|---|
| `normal` | 없음 | 해당 없음 |
| `motor_weak` | 관절 1개의 kp와 토크 한계를 $(1-s)$배 | $s\in[0.5,0.95]$ |
| `joint_friction` | 관절 1개의 마찰손실 $+s$, 감쇠 $+0.2s$ | $s\in[3,15]$ |
| `imu_bias` | 측정된 중력 방향에 수평 편향 $s$ 추가 | $s\in[0.15,0.6]$ |
| `push` | 몸통 수평 속도에 순간 변화 $s$ m/s | $s\in[1,4]$ |

- 대상 관절은 허벅지와 무릎 8개로 한정한다.
- 학습 데이터에서 주입 시점은 2~6초 사이 무작위. 실제 주입은 그 이후 첫 제어 프레임이며, 라벨에는 실제 주입 시각을 쓴다.
- 편향이 더해진 IMU 값은 정책 입력과 저장 로그에 똑같이 들어간다.

### 6.5 학습 데이터 (v2)

P2에서 만든 v1은 에피소드마다 속도 명령이 고정이었다. 실시간 운용과 분포를 맞추기 위해 **v2는 이동 제어기로 만든다.**

- 에피소드마다 무작위 목적지 2~4개를 차례로 가고, 목적지 사이에 0~3초 멈춘다.
- 정상 600개, 고장별 350개, 합계 2,000 에피소드. 에피소드당 최대 10초.
- **에피소드 단위**로 train 70%, validation 15%, test 15%. 클래스 비율을 유지한다. 같은 에피소드의 윈도우가 두 분할에 들어가면 테스트가 실패해야 한다.

### 6.6 모델 입력

윈도우 길이 $W=64$(1.28초), 추론 간격 5스텝(0.1초).

| 채널 | 개수 |
|---|---|
| 관절각 편차 $q-q_0$ | 12 |
| 관절속도 | 12 |
| 관절토크 | 12 |
| 목표 관절각 편차 $q^{*}-q_0$ | 12 |
| 자이로 | 3 |
| 중력 방향 | 3 |
| 속도 명령 | 3 |
| **합계** | **57** |

시뮬레이터만 아는 값(실제 선속도, 몸통 높이, 발 접촉)은 모델에 넣지 않는다. 발 접촉은 화면 표시에만 쓴다.

### 6.7 라벨

윈도우 마지막 시점 $t$를 기준으로 정한다.

- **고장:** 주입 후 0.2초가 지나면 해당 클래스. 주입 직후 0~0.2초는 학습에서 제외
- **외란:** 주입 후 0.2~1.0초만 `push`. 넘어지지 않았다면 1.0~2.5초는 제외하고 이후는 `normal`
- **낙상:** $y_t=\mathbb{1}[\,t_{\text{fall}}\in(t,\,t+H]\,]$, $H=50$스텝(1초)
- 낙상 이후 윈도우는 모두 제외

## 7. 모델

### 7.1 이상 탐지: 1D-CNN 오토인코더

정상 윈도우만으로 학습한다. 학습하지 않은 종류의 이상도 잡는 것이 목적이다.

$$s_t=\frac{1}{WC}\sum_{i=1}^{W}\sum_{c=1}^{C}\left(\tilde{x}_{i,c}-\hat{x}_{i,c}\right)^2$$

- $\tilde{x}$는 정상 train 통계로 정규화한 입력, $C=57$
- 임계값 $\tau_a$: 정상 validation 점수의 99.5 백분위수
- 채널별 오차를 관절별로 합산해 "어느 센서가 평소와 다른지"를 근거로 제공한다.

### 7.2 고장 분류와 낙상 예측: 멀티태스크 TCN

잔차 블록 4개, 채널 64, 커널 5, dilation 1·2·4·8. 헤드는 고장 종류(5), 의심 관절(8), 낙상(1)이다.

$$\mathcal{L}=\mathcal{L}_{\text{fault}}+\lambda_j\,m_t\,\mathcal{L}_{\text{joint}}+\lambda_f\,\mathcal{L}_{\text{fall}}$$

- $m_t$는 고장이 `motor_weak` 또는 `joint_friction`일 때만 1
- $\mathcal{L}_{\text{fall}}$은 양성 가중치를 둔 BCE. 초기값 $\lambda_j=\lambda_f=1$
- 임계값 $\tau_f$는 validation에서 정한다.

참고 논문: Bai et al., 2018 ([arXiv:1803.01271](https://arxiv.org/abs/1803.01271))

### 7.3 평가

아래는 **잠정 목표**이며 아직 측정한 값이 아니다. 미달해도 숫자를 고치지 않고 실제 결과와 원인을 기록한다.

| 과제 | 지표 | 목표 |
|---|---|---|
| 이상 탐지 | 윈도우 AUROC | 0.95 이상 |
| 이상 탐지 | 정상 주행 10분당 오경보 이벤트 | 1건 이하 |
| 고장 분류 | Macro-F1 | 0.85 이상 |
| 의심 관절 | Top-1 정확도 | 0.80 이상 |
| 낙상 예측 (고장) | 낙상 에피소드 Recall | 0.80 이상 |
| 낙상 예측 (외란) | Recall, 선행 시간 | 목표 없이 결과만 보고 |

- 낙상 예측은 "몸통 기울기가 기준을 넘으면 경고"하는 단순 규칙과 비교한다.
- 이상 탐지와 분류 성능은 고장 강도 구간별로도 나눠 보고한다.
- **실시간 오경보 확인:** `fleet`을 고장 없이 10분 돌려 이상 이벤트 수를 센다 (P8).

## 8. 로봇 상태와 판정 규칙

### 8.1 동작 상태 (로봇이 보고)

| 상태 | 뜻 |
|---|---|
| `idle` 대기 | 할 일 없이 서 있음 |
| `patrolling` 순찰 중 | 시나리오의 순찰 경로를 돎 |
| `moving` 이동 중 | 관리자가 지정한 목적지로 감 |
| `returning` 귀환 중 | 충전소로 감 (명령 또는 배터리 10% 미만) |
| `charging` 충전 중 | 충전소에서 충전. 100%가 되면 이전 작업으로 돌아감 |
| `stopped` 정지 | 관리자가 정지시킴. 재개 명령을 기다림 |
| `fallen` 넘어짐 | 낙상 정의를 충족. 모든 이동 명령 거부 |

### 8.2 경고 상태 (서버가 판정)

| 상태 | 조건 |
|---|---|
| 연결 끊김 | 마지막 텔레메트리 후 2초 초과 |
| 낙상 위험 | 낙상 확률 > $\tau_f$ 가 2회 연속 |
| 이상 감지 | 이상 점수 > $\tau_a$ 가 3회 연속 |
| 배터리 부족 | 잔량 20% 미만 |
| 준비 중 | 데이터가 64프레임 쌓이기 전 (AI 판정 없음) |

- 화면에 하나만 보여야 하면 연결 끊김 > 넘어짐 > 낙상 위험 > 이상 감지 > 배터리 부족 > 동작 상태 순으로 고른다.
- `charging`, `fallen` 상태에서는 AI 판정을 하지 않는다.
- 이상 감지나 낙상 위험이 되면 이상 이벤트를 열고, 2초 동안 정상이면 닫는다. 넘어지거나 연결이 끊겨도 닫는다.
- 고장 종류는 이벤트가 열린 뒤 확률의 평균으로 정하고 1초 후 확정한다. 그 전에는 "분석 중"이다.
- 이상 점수는 높은데 분류가 `normal`이면 "알 수 없는 이상"으로 표시한다.

### 8.3 명령 처리

| 명령 | 받을 수 있는 상태 | 결과 |
|---|---|---|
| `stop` | `fallen` 외 모두 | `stopped` |
| `resume` | `stopped`, `idle` | 정지 전 작업, 없으면 순찰 |
| `return_to_dock` | `fallen`, `charging` 외 | `returning` |
| `goto` (x, y) | `fallen`, `charging` 외, 지도 범위 안 | `moving`, 도착하면 `idle` |

명령마다 `command_id`가 있고 로봇은 `accepted` 또는 `rejected`(사유 포함)로 응답한다. 3초 안에 응답이 없으면 `timeout`이다. 목적지에 도착하면 `completed`를 보낸다.

## 9. API

### 9.1 인증

- `POST /api/auth/login` `{"username", "password"}` → `{"access_token", "role", "expires_in"}`
- JWT(HS256), 만료 8시간. 비밀키와 계정은 환경 변수에서 읽는다.
- 비밀번호는 해시(bcrypt)로만 저장한다.
- REST는 `Authorization: Bearer`, 대시보드 WebSocket은 연결 직후 첫 메시지 `{"type": "auth", "token"}`으로 인증한다. 3초 안에 인증하지 않으면 끊는다.
- 장치 WebSocket은 로봇별 장치 토큰(환경 변수)으로 인증한다.

### 9.2 REST

| 메서드 | 경로 | 권한 | 설명 |
|---|---|---|---|
| POST | `/api/auth/login` | 없음 | 로그인 |
| GET | `/api/auth/me` | 로그인 | 내 정보 |
| GET | `/api/health` | 없음 | 모델·DB 상태, 연결된 로봇 수 |
| GET | `/api/map` | 로그인 | 창고 크기, 충전소, 순찰 경로 |
| GET | `/api/robots` | 로그인 | 로봇 목록과 최신 상태 |
| GET | `/api/robots/{id}` | 로그인 | 상세, 최신 AI 결과 |
| GET | `/api/robots/{id}/trail` | 로그인 | 최근 이동 자취. `seconds` 지원 (최대 600) |
| POST | `/api/robots/{id}/commands` | 관리자 | 명령. 본문 `{"action", "target"}` |
| GET | `/api/commands` | 로그인 | 명령 기록. `robot_id`, `limit` |
| GET | `/api/logs` | 로그인 | 작업 로그. `robot_id`, `kind`, `level`, `since`, `until`, `limit`, `cursor` |
| GET | `/api/anomalies/{id}` | 로그인 | 이상 이벤트 상세와 근거 |
| GET | `/api/metrics` | 로그인 | 테스트셋 지표 |
| POST | `/api/demo/reset` | 관리자 | 시연 초기화 |

오류 형식은 `{"error": {"code": "...", "message": "..."}}`로 통일한다.

### 9.3 장치 WebSocket `/ws/device/{robot_id}` (`fleet` ↔ `api`)

로봇 → 서버, 0.1초마다:

```json
{
  "type": "telemetry", "seq": 1042, "t": 104.2,
  "pose": {"x": 12.4, "y": 6.1, "yaw": 1.57},
  "velocity": {"vx": 0.82, "wz": 0.10},
  "mode": "patrolling", "task": {"kind": "patrol", "waypoint": 3},
  "battery": {"percent": 63.5, "power_w": 148.2},
  "samples": {
    "t": [104.12, 104.14, 104.16, 104.18, 104.20],
    "q": [[0.0]], "dq": [[0.0]], "tau": [[0.0]], "q_target": [[0.0]],
    "gyro": [[0.0]], "gravity": [[0.0]], "command": [[0.0]],
    "contact": [[1, 0, 0, 1]]
  }
}
```

배열은 줄여 적었다. 실제로는 5프레임이 들어간다. 관절 배열은 시뮬레이터 순서, `contact`는 FL, FR, RL, RR 순서다.

서버 → 로봇: `{"type": "command", "command_id", "action", "target"}`
로봇 → 서버: `{"type": "command_result", "command_id", "status": "accepted" | "rejected" | "completed", "reason"}`
그 외: `{"type": "mode_changed", "from", "to", "reason"}`, `{"type": "fallen"}`

### 9.4 대시보드 WebSocket `/ws/dashboard`

서버 → 화면:

| 메시지 | 주기 | 내용 |
|---|---|---|
| `fleet` | 0.2초 | 로봇마다 위치, 방향, 상태, 경고, 배터리, 작업, 마지막 수신 시각 |
| `detail` | 0.1초 | 구독한 로봇 1대의 센서 5프레임과 AI 결과 |
| `log` | 발생 시 | 새 작업 로그 한 줄 |
| `command_update` | 발생 시 | 명령 상태 변화 |

화면 → 서버: `{"type": "subscribe", "robot_id"}` (상세를 볼 로봇, 한 번에 1대)

AI 결과 형식:

```json
{
  "anomaly_score": 1.84, "anomaly_threshold": 1.10,
  "fault_probs": {"normal": 0.05, "motor_weak": 0.81, "joint_friction": 0.09, "imu_bias": 0.02, "push": 0.03},
  "joint_probs": {"FL_calf": 0.77},
  "fall_prob": 0.22, "fall_threshold": 0.50,
  "latency_ms": 3.1
}
```

**연결이 끊기면** 화면은 1, 2, 4, 8초 간격으로 다시 연결하고, 다시 연결되면 REST로 목록과 최근 로그를 다시 받는다.

## 10. 저장 구조

| 테이블 | 열 |
|---|---|
| `users` | `id`, `username`, `password_hash`, `role` |
| `robots` | `id`, `name`, `dock_slot`, `created_at` |
| `telemetry` | `robot_id`, `t`, `x`, `y`, `yaw`, `battery`, `mode`, `created_at` (1초에 1행으로 줄여 저장, 24시간 보관) |
| `commands` | `id`, `robot_id`, `user_id`, `action`, `target_json`, `status`, `reason`, `created_at`, `updated_at` |
| `logs` | `id`, `robot_id`, `kind`, `level`, `message`, `data_json`, `created_at` |
| `anomalies` | `id`, `robot_id`, `opened_at`, `closed_at`, `peak_anomaly`, `peak_fall_prob`, `fault_class`, `fault_confidence`, `suspect_joint`, `evidence_json`, `fell` |

`logs.kind`: `mode`, `command`, `battery`, `anomaly`, `connection`, `system`. `level`: `info`, `warning`, `danger`.

## 11. 시나리오 파일 `scenarios/warehouse.json`

```json
{
  "map": {"width": 24.0, "height": 16.0, "docks": [{"slot": 1, "x": 2.0, "y": 2.0}]},
  "robots": [
    {"id": "go1-a", "name": "A호", "start": {"x": 3, "y": 3, "yaw": 0},
     "patrol": [[3, 3], [20, 3], [20, 13], [3, 13]]}
  ],
  "faults": [
    {"robot_id": "go1-c", "at_s": 90, "kind": "motor_weak", "severity": 0.8, "joint": "FL_calf"}
  ]
}
```

- 로봇 4대, 충전소 4칸. 예시는 줄여 적었다.
- 시연 시나리오는 고장 1건(모터 약화, 낙상 없음)과 외란 1건을 넣는다. 정확한 값은 P5에서 실제로 돌려보고 정한다.

### 환경 변수

```dotenv
JWT_SECRET=
ADMIN_USERNAME=admin
ADMIN_PASSWORD=
VIEWER_USERNAME=viewer
VIEWER_PASSWORD=
DEVICE_TOKENS=go1-a:...,go1-b:...,go1-c:...,go1-d:...
DATABASE_URL=sqlite:////data/app.db
SCENARIO=scenarios/warehouse.json
BATTERY_SPEEDUP=5
```

`.env`는 git에 올리지 않는다. 비밀번호나 비밀키가 비어 있으면 api는 시작하지 않고 이유를 출력한다.

## 12. 비기능 요구사항

| 항목 | 기준 |
|---|---|
| 실행 | `docker compose up --build` 한 번으로 실행, GPU 불필요 |
| 실시간성 | 로봇 4대가 실시간(시뮬레이션 1초 = 실제 1초)으로 돈다. 제어 주기 지연 p95 20 ms 이하 |
| 추론 지연 | 로봇 4대 합쳐 0.1초 갱신 1회당 p95 50 ms 이하 (CPU) |
| 화면 지연 | 로봇 데이터 수신부터 화면 갱신까지 p95 300 ms 이하 |
| 보안 | 비밀번호 해시 저장, 토큰 없는 접근 차단, 명령 API는 관리자만. 비밀 값은 코드·로그·커밋에 남기지 않음 |
| 오프라인 시연 | 인터넷 없이 동작. 글꼴도 로컬에 포함 |
| 재현성 | 모든 생성·학습 코드가 시드를 받고, 의존성 버전을 고정 |
| 코드 | 타입 힌트, Docstring, 예외 처리. `ruff`, `pytest`, `eslint`, `tsc` 통과 |
| 라이선스 | 정책(MIT), Go1 모델(BSD-3-Clause), MuJoCo Playground(Apache-2.0) 고지 포함 |

## 13. 한계

- 모든 데이터가 시뮬레이션이다. 실물 로봇에서 같은 성능이 나온다고 주장할 수 없다.
- 위치는 시뮬레이터의 참값이다. 실제 로봇의 위치 추정 오차를 다루지 않는다.
- 배터리 모델은 시연용 가정값이다.
- 목적지까지 직선으로 가며 장애물과 로봇 간 충돌을 다루지 않는다.
- 고장 모델은 단순화돼 있다. 서서히 진행되는 고장이나 복합 고장은 다루지 않는다.
- 오토인코더는 학습 범위를 벗어난 정상 동작도 이상으로 볼 수 있다.

## 14. 참고 자료

- MuJoCo Playground, 2025: [arXiv:2502.08844](https://arxiv.org/abs/2502.08844)
- Go1 모델: [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie)
- 보행 정책: [quant-control-bench](https://github.com/Happynood/quant-control-bench)
- FastAPI WebSocket: <https://fastapi.tiangolo.com/advanced/websockets/>
