# api와 worker가 함께 쓰는 이미지. 빌드 맥락은 저장소 루트다(uv.lock이 루트에 있음).
# PYTHONPATH: 이미지 안 원본(/src/apps/api/app)을 불러와 시험 범위(--cov=app)가 측정되게 한다.
# COVERAGE_FILE·PYTEST_ADDOPTS: 앱 계정은 /src에 쓸 수 없어 시험 부산물을 /tmp에 둔다.
# COVERAGE_RCFILE: 시험 범위 설정(greenlet)은 루트 pyproject.toml에 있다.
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    LBC_EXERCISES_DIR=/src/exercises \
    LBC_POSE_MODEL_DIR=/src/models/pose-classifier/v1 \
    PYTHONPATH=/src/apps/api \
    COVERAGE_FILE=/tmp/.coverage \
    COVERAGE_RCFILE=/src/pyproject.toml \
    PYTEST_ADDOPTS="-o cache_dir=/tmp/.pytest_cache"

WORKDIR /src
# 의존성 층을 먼저 만들어 코드만 바뀔 때 다시 설치하지 않는다.
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
# 시험 도구(test 묶음)도 넣는다: `docker compose run --rm api pytest tests --cov=app`(PLAN P3).
RUN uv sync --frozen --no-dev --group test --package lower-body-coach-api --no-install-workspace

# 운동 정의(exercises/*.yaml)는 화면과 서버가 함께 쓰는 원본이다.
COPY exercises exercises
# 자세 분류 모델 묶음(섀도 모드, SPEC 8.1). 학습 코드와 데이터는 넣지 않는다.
COPY models/pose-classifier models/pose-classifier
# 리포트 평가 사례(만든 측정값 30개). 서버 시험과 평가 스크립트가 읽는다(SPEC 12장).
COPY tests/fixtures/reports tests/fixtures/reports
COPY apps/api apps/api
RUN uv sync --frozen --no-dev --group test --package lower-body-coach-api --no-editable

RUN useradd --create-home --uid 10001 app
USER app
WORKDIR /src/apps/api
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
