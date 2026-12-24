# api와 worker가 함께 쓰는 이미지. 빌드 맥락은 저장소 루트다(uv.lock이 루트에 있음).
FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.13.10 /uv /bin/uv

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

WORKDIR /src
# 의존성 층을 먼저 만들어 코드만 바뀔 때 다시 설치하지 않는다.
COPY pyproject.toml uv.lock ./
COPY apps/api/pyproject.toml apps/api/pyproject.toml
RUN uv sync --frozen --no-dev --package lower-body-coach-api --no-install-workspace

COPY apps/api apps/api
RUN uv sync --frozen --no-dev --package lower-body-coach-api --no-editable

RUN useradd --create-home --uid 10001 app
USER app
WORKDIR /src/apps/api
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
