# SPEC: 4족보행 로봇 관제·이상 탐지 웹서비스

| 항목 | 내용 |
|---|---|
| 서비스 이름 | 보행 관제실 (가칭) |
| 저장소 이름 | `quadruped-monitor` |
| 작성일 | 2026-12-23 |
| 관련 문서 | 화면 규칙은 `DESIGN.md`, 개발 순서는 `PLAN.md` |

문서끼리 내용이 다르면 기능·데이터·API는 이 문서를, 화면은 `DESIGN.md`를 따른다.

## 1. 개요

MuJoCo에서 만든 4족보행 로봇(Unitree Go1)의 센서 로그를 실시간처럼 재생하면서, AI가 이상을 탐지하고 원인을 분류하고 낙상을 미리 경고하는 관제 웹서비스다. 이상이 끝나면 LLM이 탐지 결과를 근거로 진단 리포트를 쓴다.

**사용자:** 로봇의 상태를 책임지는 운용 담당자. 로봇 공학 전문가가 아닐 수 있다.

**사용자가 답을 얻어야 하는 질문**

1. 지금 로봇이 정상인가?
2. 곧 넘어지는가?
3. 어느 관절의 무슨 문제인가?
4. 무엇부터 점검해야 하는가?

### 이번 버전에 포함하지 않는 것

실시간 고장 주입, 여러 로봇 동시 관제, 휴머노이드, 실물 로봇 연결, 로그인, 공개 URL 배포

## 2. 사용 흐름

1. 시나리오 목록에서 하나를 고른다. (예: "앞왼쪽 무릎 모터 약화")
2. 로봇 영상과 센서 차트가 함께 흐르고, 이상 점수와 낙상 위험이 갱신된다.
3. 이상이 감지되면 알림이 뜨고 이벤트가 기록된다.
4. 이벤트를 열어 원인 후보, 의심 관절, 근거 센서를 확인한다.
5. 진단 리포트를 생성해 점검 순서를 읽는다.

## 3. 사전 검증 결과

보행 정책이 동작하지 않으면 프로젝트 전체가 막히므로 문서 작성 전에 먼저 실행해 확인했다.

**검증 환경:** Linux CPU, Python 3.13, `mujoco 4.2.0`, `onnxruntime 1.29.0`. Windows에서는 아직 실행하지 않았다.

**정책 출처:** [Happynood/quant-control-bench](https://github.com/Happynood/quant-control-bench) (MIT)

- 커밋 `b2b9847184ca880ae5c33eb9f5d84428f2e9f81a`
- `web/assets/onnx/policy_fp32.onnx`, SHA-256 `aa130f16ab72c314b5f93222696f0a77c896cef28a5f9efdd783bad515ed8922`
- `web/assets/scene/` 전체

**보행 확인:** 정상 조건 20회(각 10초) 모두 넘어지지 않았다. 속도 0.5 m/s에서 보행 주파수 1.75 Hz, 1.0 m/s에서 2.63 Hz이며 대각선 다리가 함께 움직이는 trot 보행이다.

**고장 주입 결과** (조건당 20회, 3초에 주입, 이후 7초 관찰)

| 고장 | 강도 | 낙상 | 주입 후 낙상까지 중앙값 | 속도 추종 오차 (정상 0.065) |
|---|---|---|---|---|
| 모터 약화 | 50% | 0/20 | 해당 없음 | 0.080 |
| 모터 약화 | 70% | 0/20 | 해당 없음 | 0.109 |
| 모터 약화 | 90% | 7/20 | 1.72초 | 0.189 |
| 관절 마찰 | +5 N·m | 0/20 | 해당 없음 | 0.101 |
| 관절 마찰 | +15 N·m | 1/20 | 1.98초 | 0.147 |
| IMU 편향 | 0.4 | 0/20 | 해당 없음 | 0.321 |
| IMU 편향 | 0.6 | 14/20 | 1.81초 | 0.444 |
| 외란 | 2 m/s | 4/20 | 0.35초 | 0.411 |
| 외란 | 3 m/s | 13/20 | 0.28초 | 1.507 |

**설계에 반영한 점**

- 정책이 약한 고장을 스스로 보상한다. 그래서 낙상만으로는 고장을 알 수 없고, 이상 탐지가 따로 필요하다.
- 고장에 의한 낙상은 대체로 1초 이상 여유가 있어 예측 구간을 1초로 잡는다.
- 외란에 의한 낙상은 0.3초 안팎에 끝난다. 밀리기 전에는 예측할 근거가 없으므로 **낙상 예측 지표를 고장과 외란으로 나눠 보고한다.**
- 마찰은 낙상으로 거의 이어지지 않고 모터 약화와 증상이 비슷하다. 두 클래스의 혼동을 혼동 행렬로 확인한다.

## 4. 기능 요구사항

| ID | 기능 | 완료 조건 |
|---|---|---|
| F1 | 시나리오 목록 | 최소 6개 시나리오를 이름, 길이, 설명과 함께 표시 |
| F2 | 실시간 재생 | 영상과 차트의 시간 차이가 150 ms 이내. 일시정지·재개·처음부터 지원 |
| F3 | 이상 탐지 | 0.1초마다 이상 점수 갱신, 임계값과 함께 표시 |
| F4 | 고장 분류 | 5개 클래스 확률과 의심 관절 표시 |
| F5 | 낙상 예측 | 향후 1초 안에 넘어질 확률을 0.1초마다 표시 |
| F6 | 이벤트 기록 | 이상 시작·종료, 최고 점수, 분류 결과를 DB에 저장하고 다시 조회 가능 |
| F7 | 진단 리포트 | 이벤트마다 생성. LLM이 실패해도 템플릿 리포트가 반드시 나옴 |
| F8 | 정답 비교 | 토글을 켜면 실제 고장 시점과 종류를 표시. 기본값은 꺼짐 |
| F9 | 모델 성능 | 테스트셋 지표와 한계를 한 화면에 표시 |

## 5. 아키텍처

```mermaid
flowchart LR
  subgraph offline["오프라인 (내 PC의 .venv)"]
    SIM["MuJoCo + 보행 정책<br/>고장 주입"] --> DS[("에피소드 Parquet")]
    DS --> TR["PyTorch 학습·평가"]
    TR --> OX["ONNX 모델<br/>+ thresholds.json"]
    SIM --> SC["시연 시나리오<br/>MP4 + Parquet"]
  end
  subgraph compose["Docker Compose"]
    WEB["web<br/>nginx + React"]
    API["api<br/>FastAPI + ONNX Runtime"]
    DB[("SQLite")]
    WEB -- "REST / WebSocket" --> API
    API --> DB
  end
  OX --> API
  SC --> WEB
  SC --> API
  API -- "OpenAI 호환 API" --> LLM["상용 API 또는 Ollama"]
```

**시뮬레이션과 렌더링은 컨테이너에 넣지 않는다.** 컨테이너 안에서 MuJoCo 화면을 그리려면 별도 그래픽 설정이 필요하고, 시연에는 결과 파일만 있으면 되기 때문이다.

### 구성 요소

| 구성 요소 | 책임 | 기술 |
|---|---|---|
| `sim` | 보행, 고장 주입, 로그·영상 생성 | MuJoCo, ONNX Runtime |
| `ml` | 윈도우 생성, 학습, 평가, ONNX 변환 | PyTorch 2.x, scikit-learn |
| `api` | 재생, 추론, 이벤트 판정, 리포트 | FastAPI, SQLModel, SQLite |
| `web` | 관제 화면 | React, TypeScript, Vite, uPlot |

학습과 서빙이 다른 전처리를 쓰는 사고를 막기 위해 **정규화는 ONNX 그래프 안에 넣고**, 채널 순서는 `shared/channels.py` 한 곳에서만 정의한다.

### 디렉터리

```text
quadruped-monitor/
├─ SPEC.md  DESIGN.md  PLAN.md  README.md  THIRD_PARTY_NOTICES.md
├─ docker-compose.yml  .env.example  pyproject.toml
├─ shared/        # 채널 순서, 클래스, 공용 스키마
├─ sim/           # rollout.py  faults.py  generate.py  render.py
├─ ml/            # windows.py  models.py  train.py  evaluate.py  export.py
├─ api/           # main.py  routers/  services/  db.py  Dockerfile
├─ web/           # src/  nginx.conf  Dockerfile
├─ assets/go1/    # 정책 ONNX, 장면 XML, STL
├─ artifacts/     # 학습된 ONNX, thresholds.json, metrics.json
├─ scenarios/     # 시연용 MP4, Parquet, scenarios.json
├─ data/          # 학습 데이터 (git 제외)
└─ tests/
```

## 6. 데이터

### 6.1 시뮬레이션 설정

| 항목 | 값 |
|---|---|
| 물리 스텝 / 제어 주기 | 0.004초 / 0.02초 (50 Hz, 제어 1회당 물리 5스텝) |
| 목표 관절각 | $q^{*} = q_0 + 0.5\,a$ |
| 초기 자세 | keyframe `home` |
| 속도 명령 | $v_x\in[0.4,1.2]$, $v_y\in[-0.3,0.3]$, $\omega_z\in[-0.5,0.5]$, 에피소드 동안 고정 |
| 센서 노이즈 | 균등분포. 관절각 0.03, 관절속도 1.5, 자이로 0.2, 중력 0.05, 선속도 0.1 |
| 낙상 정의 | 몸통 up 벡터 z < 0.5 또는 몸통 높이 < 0.15 m |

**정책 입력 48차원 순서:** 선속도(3), 자이로(3), 중력 방향(3), $q-q_0$(12), 관절속도(12), 직전 액션(12), 속도 명령(3)

**관절 순서는 FR, FL, RR, RL이다.** 화면은 FL, FR, RL, RR 순서로 배치하므로 이름으로 매핑하고 인덱스를 직접 쓰지 않는다.

### 6.2 고장 주입

| 클래스 | 주입 방법 | 강도 범위 |
|---|---|---|
| `normal` | 없음 | 해당 없음 |
| `motor_weak` | 관절 1개의 kp와 토크 한계를 $(1-s)$배 | $s\in[0.5,0.95]$ |
| `joint_friction` | 관절 1개의 마찰손실 $+s$, 감쇠 $+0.2s$ | $s\in[3,15]$ |
| `imu_bias` | 측정된 중력 방향에 수평 편향 $s$ 추가 | $s\in[0.15,0.6]$ |
| `push` | 몸통 수평 속도에 순간 변화 $s$ m/s | $s\in[1,4]$ |

- 대상 관절은 허벅지와 무릎 8개로 한정한다.
- 주입 시점은 2~6초 사이에서 무작위로 정한다.
- 편향이 더해진 IMU 값은 정책 입력과 저장 로그에 똑같이 들어간다.

### 6.3 데이터 규모와 분할

- 정상 600개, 고장별 350개, 합계 2,000 에피소드. 에피소드당 최대 10초
- 검증 환경에서 에피소드 하나에 약 0.13초가 걸렸다. PC에 따라 달라진다.
- **에피소드 단위**로 train 70%, validation 15%, test 15%. 클래스 비율을 유지한다. 같은 에피소드의 윈도우가 두 분할에 들어가면 테스트가 실패해야 한다.
- 시연 시나리오는 test 분할에서만 고른다.

### 6.4 모델 입력

윈도우 길이 $W=64$(1.28초), 추론 간격 5스텝(0.1초). 가장 느린 보행에서도 두 주기 이상이 들어간다.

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

시뮬레이터만 아는 값(실제 선속도, 몸통 높이, 발 접촉)은 모델에 넣지 않는다. 실제 로봇에서 바로 얻기 어려운 값이라 성능이 부풀려진다. 발 접촉은 화면 표시에만 쓴다.

### 6.5 라벨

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

**선택 이유와 한계:** 인코더를 공유하면 CPU 추론이 한 번으로 끝난다. 대신 과제끼리 간섭할 수 있어, 낙상 성능이 떨어지면 $\lambda_f$를 먼저 조정한다. TCN 구조의 참고 논문은 Bai et al., 2018 ([arXiv:1803.01271](https://arxiv.org/abs/1803.01271))이다.

### 7.3 평가

아래는 **잠정 목표**이며 아직 측정한 값이 아니다. 미달해도 숫자를 고치지 않고 실제 결과와 원인을 기록한다.

| 과제 | 지표 | 목표 |
|---|---|---|
| 이상 탐지 | 윈도우 AUROC | 0.95 이상 |
| 이상 탐지 | 정상 주행 10분당 오경보 이벤트 | 1건 이하 |
| 고장 분류 | Macro-F1 | 0.85 이상 |
| 의심 관절 | Top-1 정확도 | 0.80 이상 |
| 낙상 예측 (고장) | 낙상 에피소드 Recall | 0.80 이상 |
| 낙상 예측 (고장) | 경고 선행 시간 중앙값 | 0.5초 이상 |
| 낙상 예측 (외란) | Recall, 선행 시간 | 목표 없이 결과만 보고 |

- 낙상 예측은 "몸통 기울기가 기준을 넘으면 경고"하는 단순 규칙과 비교한다. 모델이 규칙보다 낫지 않다면 그대로 보고한다.
- 이상 탐지와 분류 성능은 고장 강도 구간별로도 나눠 보고한다.

## 8. 실시간 판정 규칙

| 상태 | 조건 |
|---|---|
| 낙상 위험 | 낙상 확률 > $\tau_f$ 가 2회 연속 |
| 이상 감지 | 이상 점수 > $\tau_a$ 가 3회 연속 |
| 정상 | 위 둘 다 아님 |
| 준비 중 | 재생 후 첫 1.28초 (윈도우가 차기 전) |
| 넘어짐 | 낙상 정의를 충족. 추론 중단 |

- 조건이 겹치면 넘어짐, 낙상 위험, 이상 감지 순으로 우선한다.
- 이상 감지나 낙상 위험이 되면 이벤트를 열고, 2초 동안 정상이면 닫는다. 넘어지거나 재생이 끝나도 닫는다.
- 고장 종류는 이벤트가 열린 뒤 확률의 평균으로 정하고, 1초 후 확정한다. 그 전에는 "분석 중"으로 표시한다.
- 이상 점수는 높은데 분류가 `normal`이면 "알 수 없는 이상"으로 표시한다.
- "넘어짐" 판정에는 시뮬레이터의 몸통 높이를 쓴다. AI 입력이 아니라 화면 상태 표시용이다.

## 9. API

### REST

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/health` | 모델·DB·LLM 설정 상태 |
| GET | `/api/scenarios` | 시나리오 목록 |
| GET | `/api/scenarios/{id}` | 상세. 정답은 `include_truth=true`일 때만 포함 |
| GET | `/api/events` | 이벤트 목록. `scenario_id`, `limit` 지원 |
| GET | `/api/events/{id}` | 이벤트 상세와 최신 리포트 |
| POST | `/api/events/{id}/report` | 리포트 생성. 본문 `{"provider": "api" \| "local"}` |
| GET | `/api/metrics` | 테스트셋 지표 |

오류 형식은 `{"error": {"code": "...", "message": "..."}}`로 통일한다.

### WebSocket `/ws/runs/{scenario_id}`

클라이언트가 보내는 메시지: `{"type": "pause" | "resume" | "restart"}`

서버는 0.1초마다 센서 5프레임과 추론 결과를 묶어 보낸다.

```json
{
  "type": "tick",
  "seq": 42,
  "t": 4.2,
  "state": "anomaly",
  "samples": {
    "t": [4.12, 4.14, 4.16, 4.18, 4.20],
    "q": [[0.0]], "tau": [[0.0]], "gyro": [[0.0]], "gravity": [[0.0]],
    "contact": [[1, 0, 0, 1]]
  },
  "inference": {
    "anomaly_score": 1.84,
    "anomaly_threshold": 1.10,
    "fault_probs": {"normal": 0.05, "motor_weak": 0.81, "joint_friction": 0.09, "imu_bias": 0.02, "push": 0.03},
    "joint_probs": {"FL_calf": 0.77},
    "fall_prob": 0.22,
    "fall_threshold": 0.50,
    "latency_ms": 3.1
  }
}
```

위 숫자는 형식을 보여주는 예시다. 배열은 줄여 적었으며 실제로는 5프레임이 들어간다. `contact` 순서는 FL, FR, RL, RR이다. 준비 중에는 `inference`가 `null`이다.

그 외 메시지: `event_opened`, `event_updated`, `event_closed`, `run_ended`, `error`

**시간 기준은 서버의 `t`다.** 화면은 영상 시간이 150 ms 넘게 어긋날 때만 영상을 맞춘다. 연결이 끊기면 처음부터 다시 재생한다.

## 10. 저장 구조

**events:** `id`, `scenario_id`, `run_id`, `opened_t`, `closed_t`, `peak_anomaly`, `peak_fall_prob`, `fault_class`, `fault_confidence`, `suspect_joint`, `evidence_json`, `fell`, `created_at`

**reports:** `id`, `event_id`, `source`(`api`·`local`·`template`), `model`, `content_json`, `created_at`

## 11. LLM 진단 리포트

상용 API와 Ollama를 모두 **OpenAI 호환 API**로 호출한다. 클라이언트는 하나만 두고 주소, 키, 모델 이름만 바꾼다.

**입력:** 이벤트의 탐지 결과만 넣는다(분류 확률, 의심 관절, 오차가 큰 센서, 최고 낙상 확률, 낙상 여부). 시나리오 이름과 정답은 넣지 않는다.

**출력:**

```json
{
  "summary": "두 문장 이내 요약",
  "likely_cause": "가장 가능성 높은 원인",
  "evidence": ["입력에 있는 수치를 인용한 근거"],
  "checks": [{"order": 1, "action": "점검할 일", "reason": "이유"}],
  "uncertainty": "확신할 수 없는 부분"
}
```

**처리 순서**

1. LLM 호출 (제한 시간 30초)
2. Pydantic으로 형식 검증. 실패하면 한 번만 재시도
3. 그래도 실패하면 규칙 기반 템플릿으로 생성하고 `source`를 `template`으로 저장

화면에는 리포트를 누가 썼는지(모델 이름 또는 템플릿)를 항상 표시한다.

### 환경 변수

```dotenv
LLM_API_BASE_URL=
LLM_API_KEY=
LLM_API_MODEL=
LLM_LOCAL_BASE_URL=http://host.docker.internal:11434/v1
LLM_LOCAL_MODEL=
LLM_TIMEOUT_S=30
DATABASE_URL=sqlite:////data/app.db
```

키가 비어 있어도 서비스는 실행돼야 한다. `.env`는 git에 올리지 않는다.

## 12. 비기능 요구사항

| 항목 | 기준 |
|---|---|
| 실행 | `docker compose up --build` 한 번으로 실행, GPU 불필요 |
| 추론 지연 | 갱신 1회당 p95 50 ms 이하 (CPU) |
| 오프라인 시연 | 인터넷이 없어도 리포트까지 동작 (템플릿 사용). 글꼴도 로컬에 포함 |
| 재현성 | 모든 생성·학습 코드가 시드를 받고, 의존성 버전을 고정 |
| 코드 | 타입 힌트, Docstring, 예외 처리. `ruff`와 `pytest` 통과 |
| 라이선스 | 정책(MIT)과 Go1 모델(BSD-3-Clause) 고지를 포함 |

## 13. 한계

- 모든 데이터가 시뮬레이션이다. 실물 로봇에서 같은 성능이 나온다고 주장할 수 없다.
- 고장 모델은 단순화돼 있다. 실제 마모처럼 서서히 진행되는 고장이나 복합 고장은 다루지 않는다.
- 로봇 1종, 정책 1개, 평지만 사용한다. 정책이 바뀌면 정상 보행 패턴도 바뀌므로 다시 학습해야 한다.
- 오토인코더는 학습 범위를 벗어난 정상 동작도 이상으로 볼 수 있다.

## 14. 참고 자료

- MuJoCo Playground, 2025: [arXiv:2502.08844](https://arxiv.org/abs/2502.08844)
- Go1 보행 환경 코드: [mujoco_playground/go1/joystick.py](https://github.com/google-deepmind/mujoco_playground/blob/main/mujoco_playground/_src/locomotion/go1/joystick.py)
- Go1 모델: [MuJoCo Menagerie](https://github.com/google-deepmind/mujoco_menagerie)
- 보행 정책: [quant-control-bench](https://github.com/Happynood/quant-control-bench)
