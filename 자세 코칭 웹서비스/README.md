# 하체 운동 코치 (lower-body-coach)

웹캠 하나로 하체 운동의 자세와 횟수를 재고, 음성으로 바로 안내하고, 담당 코치가 수행 기록을 함께 보는 **기관용 건강관리 웹서비스**의 R1(과제 제출용)이다. 영상과 관절 좌표는 브라우저 안에서만 쓰고 서버로 보내지 않는다.

> **실제 회원에게 쓸 수 없다.** R1은 가상 계정으로 시연하는 단계다.
> - 실제 사람의 개인정보를 받지 않는다. 동의 문구, 보관 기간, 처리방침은 법률 검토 전의 초안이다.
> - 의료기기가 아니며 질병이나 몸 상태를 판단하지 않는다. 각도는 카메라 한 대로 잰 추정값이다.
> - 횟수 정확도는 아직 실제 사람으로 재지 않았고, 운동 정의와 안내 문구는 전문가 검토 전이다.
> - TLS, 2단계 인증, 백업이 없다. SPEC 14장의 R2 조건을 모두 통과해야 시범 운영을 할 수 있다.

무엇을 만드는지는 [SPEC.md](SPEC.md), 화면 규칙은 [DESIGN.md](DESIGN.md), 개발 순서와 진행 기록은 [PLAN.md](PLAN.md)에 있다.

## 무엇을 하나

| 사용자 | 할 수 있는 것 |
|---|---|
| 회원 | 동의(필수·선택 분리) → 오늘의 운동 → 운동 전 확인 → 카메라 준비·개인 기준 측정 → 운동(횟수, 목표 호, 음성 안내, 일시정지, 통증으로 멈춤) → 결과와 리포트 → 추이 → 내 데이터(내려받기, 동의 철회, 기록·계정 삭제) |
| 코치 | 담당 회원 목록(확인 필요 표시) → 회원 상세(수행률, 세션, 안내 종류) → 운동 구성 편집(판마다 이력, 회원에게 보이는 메모) |
| 기관 관리자 | 초대, 역할, 비활성화, 담당 배정, 감사 기록, 기관 설정(외부 LLM 허용, 보관 기간) |

운동 6개: 스쿼트, 무릎 높이 들기, 제자리 런지, 옆 런지, 앉았다 일어서기, 다리 앞으로 들기(`exercises/*.yaml`).

## 실행 (Windows PowerShell)

필요한 것: Docker Desktop

```powershell
git clone https://github.com/baej124/oz-ai-08-assignment.git
cd "oz-ai-08-assignment/자세 코칭 웹서비스"
Copy-Item .env.example .env      # 비밀번호를 바꿔도 된다
docker compose up --build -d --wait   # migrate가 DB를 준비한 뒤 api와 worker가 뜬다
docker compose ps                # 서비스 5개가 healthy, migrate는 Exited (0)
docker compose run --rm api python -m app.seed   # 시연 데이터(가상 기관 2곳, 역할별 계정)
```

시연 계정: `admin.a@demo.invalid`, `coach.a@demo.invalid`, `member1.a@demo.invalid`, `member2.a@demo.invalid`(기관 B는 `.b`). 비밀번호는 `.env`의 `LBC_DEMO_PASSWORD`다. 다시 돌려도 이미 있는 계정은 건너뛴다.

화면: <http://127.0.0.1:8088> · 상태: <http://127.0.0.1:8088/api/v1/health/ready>

카메라는 최신 Chrome이나 Edge에서 `127.0.0.1`(또는 `localhost`)로 열어야 켜진다. 끄려면 `docker compose down`(데이터 유지), 데이터까지 지우려면 `docker compose down -v`.

## 구조

```mermaid
flowchart LR
  subgraph 브라우저
    CAM[카메라] --> MP[MediaPipe WASM] --> ENG[측정 엔진<br/>apps/web/src/engine]
    ENG --> UI[React 화면·음성]
  end
  UI -->|반복별 측정값, 8채널 신호| NG[nginx web]
  NG --> API[FastAPI api]
  API --> PG[(PostgreSQL<br/>행 수준 보안)]
  API --> RD[(Redis)]
  RD --> WK[arq worker<br/>리포트]
  WK -.->|선택, 기본 꺼짐| LLM[LLM]
```

```text
exercises/   운동 정의 YAML과 JSON Schema
apps/web/    React 화면, nginx 설정. src/engine은 순수 함수만(React 의존 금지)
apps/api/    FastAPI 서버(app/modules/*), arq 작업자(app/workers), 마이그레이션(migrations/)
ml/ models/  자세 분류 모델 학습·변환(ml/)과 배포 묶음(models/)
scripts/     금지 표현 검사, OpenAPI 내보내기, 리포트 평가
docs/        결정 기록(adr/), 운영 안내, 위협 모델, 개인정보 흐름, 측정 결과, 접근성
tests/       E2E(e2e/), 부하 시험(load/), 계약 시험, 고정 데이터(fixtures/)
```

| 문서 | 내용 |
|---|---|
| [docs/adr/](docs/adr/) | 결정 기록 0001~0008(측정 엔진, 카메라·음성, 서버·권한, 회원 화면, 모델, 코치·관리자, 리포트, 품질 점검) |
| [docs/runbook.md](docs/runbook.md) | DB, Redis, LLM 장애, 잘못된 모델 배포, 개인정보 유출 의심 때의 첫 대응 |
| [docs/threat-model.md](docs/threat-model.md) | 위협과 대응, 의존성·비밀 정보 검사 결과, 남은 위험 |
| [docs/privacy-flow.md](docs/privacy-flow.md) | 어떤 정보가 어디서 생겨 어디로 가고 어디에 남는지 |
| [docs/measurements.md](docs/measurements.md) | 부하·장애 시험 결과, 횟수 정확도 실측 순서와 양식 |
| [docs/accessibility.md](docs/accessibility.md) | 접근성 자동 검사 결과와 수동 확인 목록 |
| [models/pose-classifier/v1/MODEL_CARD.md](models/pose-classifier/v1/MODEL_CARD.md) | 자세 분류 모델(섀도)의 평가 결과와 한계 |

## 측정 결과

2026-12-24 P8에서 실제로 돌린 값이다. 자세한 조건은 [docs/measurements.md](docs/measurements.md). **"실측 전"은 아직 재지 않았다는 뜻이다.**

| 항목 | 목표(SPEC 13장) | 결과 |
|---|---|---|
| API 응답, 동시 50명(k6, 1분) | p95 300 ms 이하 | 전체 p95 **161.5 ms**, 실패 0건 / 12,727건. **로그인만 p95 1.42 s**(50명이 동시에 로그인할 때, Argon2id 비용) |
| 반복 횟수 정확도 | 총횟수 오차 평균 0.5회 이하 | **실측 전**(합성 신호 사전 시험만: 보통 환경 96.0%, SPEC 3.2) |
| 자세 추정 속도 | 초당 20프레임 이상 | **실측 전** |
| 안내 지연 | p95 500 ms 이하 | **실측 전** |
| 네트워크 끊김 | 세트 계속, 연결 후 저장 | E2E 통과 |
| 접근성 | WCAG 2.2 AA | axe 위반 0건(13개 화면), 키보드 자동 시험 통과. **화면 낭독기 수동 확인 전** |
| 테스트 범위 | 측정 엔진 분기 90%, 서버 80% | 측정 엔진 분기 **92.13%**(Vitest 267개), 서버 **96.4%**(pytest 168개, 실제 PostgreSQL·Redis) |
| 영상·관절 좌표 미전송 | 네트워크 기록에 없음 | E2E가 운동 중 모든 요청을 기록해 확인(같은 출처만, 이미지·영상·바이너리 없음, 허용된 키만) |
| 금지 표현 | 화면·음성·리포트에 없음 | `scripts/check_terms.py` 0건, 리포트 출력 검사, 리포트 평가 사례 30/30 |
| 다른 기관·담당 아닌 코치 차단 | 시험 통과 | `test_cross_org.py`, `test_coach_admin.py` 통과 |
| 의존성 취약점 | 검사 | 화면 0건, 서버 이미지 0건. 개발용 2건은 고칠 판이 없어 이유를 적고 받아들임([위협 모델](docs/threat-model.md#공급망과-비밀-정보)) |
| 리포트 LLM 통과율 | 평가 사례 | **잴 수 없음**(LLM 없이 제출. 템플릿과 고정 문구만 확인) |

자세 분류 모델(섀도, 회원에게 보이지 않음)의 사람 단위 교차검증 AUROC는 0.78~0.96이다. 학습 데이터가 Kinect로 찍은 건강한 성인 10명이고, 웹캠 검증 세트가 없어 어떤 운동도 승격 조건을 충족하지 않는다([모델 카드](models/pose-classifier/v1/MODEL_CARD.md)).

## 한계

- **횟수와 각도.** 카메라 한 대로 잰 추정값이며 임상 측정 도구를 대신하지 않는다. 화면 깊이 방향의 움직임은 정확히 알기 어렵고, 옆 촬영에서는 무릎이 안쪽으로 모이는지 판단하지 않는다. 헐렁한 옷, 어두운 조명, 가림, 여러 사람이 있는 환경에서 정확도가 떨어진다.
- **검증되지 않은 값.** 횟수 정확도, 초당 프레임 수, 안내 지연은 실제 사람과 웹캠으로 재지 않았다. 횟수 세기는 합성 신호로만 시험했다. 규칙과 임계값은 전문가 검토 전의 초기값이다.
- **실제 카메라 확인.** 자동 시험은 카메라 대신 합성 관절 좌표 기록을 재생한다. 실제 웹캠과 MediaPipe 연결은 개발용 측정 화면으로 사람이 확인해야 한다(PLAN P2의 남은 항목).
- **모델.** 자세 분류 모델은 섀도 모드다. 학습 데이터(UI-PRMD)는 Kinect 좌표, 건강한 성인 10명뿐이라 웹캠, 고령자, 질환이 있는 사람에게 맞는지 알 수 없다.
- **리포트.** LLM으로 만든 리포트의 품질은 평가하지 않았다. 기본값은 정해진 문장(템플릿)이다.
- **접근성.** 자동 검사만 통과했다. 화면 낭독기와 사람의 키보드 확인 전이라 WCAG 2.2 AA를 충족한다고 말할 수 없다.
- **운영.** TLS, 2단계 인증, 백업·복구, 모의 해킹이 없다. 보관 기간이 지난 기록과 삭제 요청 계정의 이름·이메일을 지우는 작업이 없다. Redis가 멈추면 새 로그인이 막힌다. 50명이 한꺼번에 로그인하면 로그인이 1초 넘게 걸린다.
- **음성.** 기기에 로컬 한국어 음성이 없으면 브라우저가 네트워크 음성을 쓰고, 이때 안내 문장이 브라우저 제공사로 간다([개인정보 흐름](docs/privacy-flow.md#외부로-나가는-경우)).
- **브라우저.** 최신 Chrome, Edge만 확인했다. Safari는 R2.

## 개발 (Windows PowerShell)

필요한 것: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 26

```powershell
uv sync                          # .venv와 개발 도구 설치
.venv\Scripts\Activate.ps1
npm --prefix apps/web ci

ruff check .; ruff format --check .
mypy apps/api scripts tests ml
pytest
python scripts/check_terms.py    # 금지 표현 검사 (SPEC 2장, DESIGN 9장)
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run test
```

서버 시험은 실제 PostgreSQL과 Redis가 필요하다. 컨테이너에서 돌리는 것이 가장 간단하다.

```powershell
docker compose run --rm api pytest tests --cov=app   # 시험 DB(<DB이름>_test)를 새로 만들어 쓴다
```

서버 주소를 바꾸면 화면 타입을 다시 만든다(다르면 CI가 멈춘다).

```powershell
python scripts/dump_openapi.py               # apps/web/src/api/openapi.json
npm --prefix apps/web run api:types          # apps/web/src/api/schema.d.ts
```

보안 검사(CI의 `secrets`, `audit` 작업과 같다):

```powershell
docker run --rm -v "${PWD}:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 dir /repo --config /repo/.gitleaks.toml --redact
uv export --frozen --all-packages --all-groups --no-hashes --no-emit-workspace --no-header -o $env:TEMP\req.txt
uvx pip-audit==2.10.1 -r $env:TEMP\req.txt --disable-pip --no-deps --ignore-vuln CVE-2026-92786 --ignore-vuln CVE-2026-137940
npm --prefix apps/web audit --audit-level=high
```

개발 서버: `docker compose -f compose.yaml -f compose.dev.yaml up --build -d`로 서버를 띄운 뒤 `npm --prefix apps/web run dev` (http://127.0.0.1:5173, `/api`는 8000번으로 전달)

개발용 측정 화면: 개발 서버에서 http://127.0.0.1:5173/dev/measure — 카메라 또는 녹화 파일(파일 고르기, 또는 `public/`에 둔 파일을 `?video=/파일이름.mp4`로)을 넣어 FPS·지연·이동량 그래프·이벤트 기록을 본다. 배포 빌드에는 들어가지 않는다. 결정 사항은 [ADR 0002](docs/adr/0002-camera-and-voice.md).

회원 화면에서 연결이 끊기면 기록을 이 기기(localStorage)에 보관했다가 다시 연결되면 보낸다([ADR 0004](docs/adr/0004-member-screens.md)). 코치·관리자 화면의 기준은 [ADR 0006](docs/adr/0006-coach-admin.md), 서버 계정·로그인·권한은 [ADR 0003](docs/adr/0003-server-and-access.md).

### 화면 자동 시험 (Playwright)

서버를 띄우고 시연 데이터를 넣은 뒤 이 폴더에서 실행한다.

```powershell
docker compose -f compose.yaml -f compose.dev.yaml up --build -d --wait
docker compose -f compose.yaml -f compose.dev.yaml exec api python -m app.seed
npx --prefix apps/web playwright install chromium   # 처음 한 번
npx --prefix apps/web playwright test               # member, coach, admin, a11y(접근성)
```

시험은 카메라 대신 관절 좌표 기록 파일(`tests/fixtures/pose/squat-side-10.json`, 측정 엔진의 합성기로 만든 옆모습 스쿼트 10회)을 재생하는 시험 전용 빌드(`VITE_POSE_REPLAY=1`, `apps/web/dist-e2e`)를 5173번에 띄워 쓴다. 배포 빌드에는 재생 코드가 들어가지 않는다. 시연 회원 `member1.a`에 운동 기록이 쌓이고, `member2.a`는 건강 관련 정보 동의를 철회한 상태로 끝난다(다시 돌리면 동의부터 다시 한다). 코치 시험은 `member1.a`의 운동 구성을 바꿨다가 끝에 오늘이 아닌 요일로 되돌리고, 관리자 시험은 매번 새 시험 계정(`e2e-*@demo.invalid`)을 만들어 비활성 상태로 남긴다. 접근성 시험은 member 시험이 남긴 운동 기록을 쓴다.

### 부하 시험 (k6)

배포 설정으로 띄운 뒤 Docker로 k6를 돌린다(설치 불필요). 시연 회원 2명에게 운동 기록이 쌓이므로 시연 DB에서만 돌린다.

```powershell
Get-Content tests/load/sessions.js | docker run --rm -i --network lower-body-coach_default -e BASE=http://web -e PASSWORD=<LBC_DEMO_PASSWORD> grafana/k6 run -
```

### 운동 리포트

결과 화면 아래에 이번 운동의 측정값만 근거로 한 요약이 나온다. **기본값은 외부 전송 꺼짐**이라 정해진 문장(템플릿)으로 바로 나오고, 통증으로 멈춘 운동은 늘 같은 상담 안내를 보여 준다. LLM은 `.env`의 `LBC_LLM_MODE`(off·external·local), `LBC_LLM_BASE_URL`, `LBC_LLM_MODEL`, `LBC_LLM_API_KEY`로 켠다(OpenAI 호환 `/chat/completions`). 외부 API는 관리자가 기관 설정에서 허용하고 회원이 외부 LLM 전송에 동의해야 쓰며, 작업자(arq)가 비동기로 부른다. LLM 출력은 형식·숫자·금지 표현·운동량 권유·근거를 확인하고, 걸리면 한 번 더, 그래도 안 되면 템플릿을 쓴다. 결정 사항은 [ADR 0007](docs/adr/0007-reports.md).

```powershell
python scripts/eval_reports.py               # 평가 사례 30개(tests/fixtures/reports) 통과율 표. LLM 설정이 없으면 템플릿만 확인
```

### 자세 분류 모델 (섀도 모드)

반복 1회가 기준 동작과 비슷한지를 확률로 내는 모델이다. **결과는 서버에 저장하고 회원에게 보여주지 않는다**(SPEC 8.1). 코치 회원 상세의 접힌 "시험 중인 기능" 구역에만 세션별 요약이 나온다(DESIGN 7.6). 결정 사항은 [ADR 0005](docs/adr/0005-pose-classifier.md).

학습 데이터 UI-PRMD(PDDL 1.0)는 커밋하지 않는다. 저자 페이지(<https://www.idahofallshighered.org/vakanski/ui-prmd.html>)에 연결된 Zenodo 사본(record 23104965)에서 `Segmented Movements.zip`, `Incorrect Segmented Movements.zip`을 받아 MD5를 확인한 뒤(값은 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)) `ml/data/raw/` 아래에 푼다. Kinect 폴더만 있으면 되며 폴더 이름은 상관없다.

```powershell
python -m ml.prepare --check       # 파일 1,200개, 좌표 합성 점검, 가공 데이터 점검
python -m ml.prepare               # ml/data/processed/feat-v1.npz 만들기
python -m ml.prepare --figures     # 뼈대 그림 ml/figures/*.png
python -m ml.train --cv subject    # 규칙·LightGBM·1D-CNN 사람 단위 교차검증 → models/pose-classifier/v1/cv_results.json
python -m ml.export                # 운동별 ONNX, metadata.json, MODEL_CARD.md (변환 오차 1e-4 확인)
pytest tests/ml                    # 원본 데이터 없이 도는 시험
python -m ml.prepare --fixture     # (특징 계산을 바꿨을 때만) 공용 시험 예제 다시 만들기
```

화면은 반복이 끝날 때 MediaPipe 월드 좌표의 관절 8개로 같은 8채널 특징(`apps/web/src/engine/features.ts`)을 만들어 반복과 함께 보내고(관절 좌표 자체는 보내지 않는다), 서버는 `models/pose-classifier/v1/`의 ONNX 모델로 점수를 계산해 `model_scores`에 `shadow=true`로 저장한다. 모델이 없거나 계산할 수 없어도 반복 저장은 그대로 된다.

## 출처

- 자세 추정: Google MediaPipe [Pose Landmarker](https://developers.google.com/edge/mediapipe/solutions/vision/pose_landmarker/web_js) 모델과 `@mediapipe/tasks-vision`(Apache-2.0). 모델 파일 해시와 라이선스는 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
- 학습 데이터: Vakanski A. 외, "A Data Set of Human Body Movements for Physical Rehabilitation Exercises", *Data* 3(1), 2018 ([논문](https://pmc.ncbi.nlm.nih.gov/articles/PMC5773117/)), UI-PRMD, PDDL 1.0.
- 필터: Casiez G., Roussel N., Vogel D., "1 € Filter: A Simple Speed-based Low-pass Filter for Noisy Input in Interactive Systems", CHI 2012.
- 측정 특성: SPEC 3.1의 연구 인용(단일 카메라 각도 오차, 스쿼트 무릎 각도 측정 특성).
- 제품 경계: 식약처 「의료기기와 개인용 건강관리(웰니스) 제품 판단기준」(2026년 2월), [디지털의료제품법](https://www.law.go.kr/lsInfoP.do?lsId=014601). 설계 기준으로 정리한 것이며 법률 자문이 아니다(SPEC 2장).
- 글꼴: Wanted Sans(SIL OFL 1.1).
- 검사 도구: axe-core(MPL-2.0, 접근성), k6(Grafana Labs, 부하 시험, Docker 이미지로 실행만 함), gitleaks, pip-audit.
- 그 밖의 라이브러리와 라이선스: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
