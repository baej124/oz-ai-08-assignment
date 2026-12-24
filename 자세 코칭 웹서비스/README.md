# 하체 운동 코치 (lower-body-coach)

웹캠 하나로 하체 운동의 자세와 횟수를 재고 음성으로 안내하는 기관용 건강관리 웹서비스의 R1(과제 제출용)이다. 무엇을 만드는지는 [SPEC.md](SPEC.md), 화면 규칙은 [DESIGN.md](DESIGN.md), 개발 순서와 진행 기록은 [PLAN.md](PLAN.md)에 있다.

> **개발 중이다.** 가상 계정으로 시연하기 위한 단계이며 실제 회원의 개인정보를 받지 않는다. 이 서비스는 의료기기가 아니며 질병을 판단할 수 없다.
>
> 측정 결과, 한계, 출처는 P8에서 이 문서에 정리한다.

## 실행 (Windows PowerShell)

필요한 것: Docker Desktop

```powershell
Copy-Item .env.example .env      # 비밀번호를 바꿔도 된다
docker compose up --build -d     # migrate가 DB를 준비한 뒤 api와 worker가 뜬다
docker compose ps                # 서비스 5개가 healthy, migrate는 Exited (0)
docker compose run --rm api python -m app.seed   # 시연 데이터(가상 기관 2곳, 역할별 계정)
```

시연 계정: `admin.a@demo.invalid`, `coach.a@demo.invalid`, `member1.a@demo.invalid`, `member2.a@demo.invalid`(기관 B는 `.b`). 비밀번호는 `.env`의 `LBC_DEMO_PASSWORD`다. 다시 돌려도 이미 있는 계정은 건너뛴다.

화면: <http://127.0.0.1:8088> · 상태: <http://127.0.0.1:8088/api/v1/health/ready>

## 개발 (Windows PowerShell)

필요한 것: Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js 26

```powershell
uv sync                          # .venv와 개발 도구 설치
.venv\Scripts\Activate.ps1
npm --prefix apps/web ci

ruff check .; ruff format --check .
mypy apps/api scripts tests
pytest
python scripts/check_terms.py    # 금지 표현 검사 (SPEC 2장, DESIGN 9장)
npm --prefix apps/web run lint
npm --prefix apps/web run typecheck
npm --prefix apps/web run test
```

서버 시험은 실제 PostgreSQL과 Redis가 필요하다. 컨테이너에서 돌리는 것이 가장 간단하다.

```powershell
docker compose run --rm api alembic upgrade head
docker compose run --rm api pytest tests --cov=app   # 시험 DB(<DB이름>_test)를 새로 만들어 쓴다
```

서버 주소를 바꾸면 화면 타입을 다시 만든다(다르면 CI가 멈춘다).

```powershell
python scripts/dump_openapi.py               # apps/web/src/api/openapi.json
npm --prefix apps/web run api:types          # apps/web/src/api/schema.d.ts
```

서버 계정·로그인·권한 결정은 [ADR 0003](docs/adr/0003-server-and-access.md).

비밀 정보 검사 (Docker로 실행):

```powershell
docker run --rm -v "${PWD}:/repo" ghcr.io/gitleaks/gitleaks:v8.30.1 dir /repo --config /repo/.gitleaks.toml --redact
```

개발 서버: `docker compose -f compose.yaml -f compose.dev.yaml up --build -d`로 서버를 띄운 뒤 `npm --prefix apps/web run dev` (http://127.0.0.1:5173, `/api`는 8000번으로 전달)

개발용 측정 화면: 개발 서버에서 http://127.0.0.1:5173/dev/measure — 카메라 또는 녹화 파일(파일 고르기, 또는 `public/`에 둔 파일을 `?video=/파일이름.mp4`로)을 넣어 FPS·지연·이동량 그래프·이벤트 기록을 본다. 배포 빌드에는 들어가지 않는다. 결정 사항은 [ADR 0002](docs/adr/0002-camera-and-voice.md).

## 구조

```text
exercises/   운동 정의 YAML과 JSON Schema
apps/web/    React 화면. src/engine은 순수 함수만(React 의존 금지)
apps/api/    FastAPI 서버(app/), arq 작업자(app/workers), 마이그레이션(migrations/)
scripts/     금지 표현 검사, OpenAPI 문서 내보내기
ml/ models/  자세 분류 모델 (P5)
docs/        결정 기록, 운영 안내, 위협 모델, 개인정보 흐름 (P8)
tests/       계약 시험, E2E, 고정 데이터
```

제3자 구성 요소와 라이선스: [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
