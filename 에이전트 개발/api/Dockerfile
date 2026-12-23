# api: FastAPI + ONNX Runtime. 빌드 맥락은 프로젝트 루트다.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir \
    numpy==2.5.5 onnxruntime==1.29.0 pydantic==2.14.4 mujoco==4.2.0 \
    fastapi==0.168.4 "uvicorn[standard]==0.58.0" sqlmodel==0.0.51 PyJWT==2.15.1 bcrypt==5.1.0
COPY shared ./shared
COPY api ./api
COPY fleet/__init__.py fleet/scenario.py ./fleet/
# 시나리오 검증이 sim.faults(FaultSpec)를 쓴다.
COPY sim/__init__.py sim/faults.py ./sim/
COPY artifacts/monitor.onnx artifacts/thresholds.json artifacts/metrics.json artifacts/export.json ./artifacts/
COPY scenarios ./scenarios
RUN useradd -m app && mkdir -p /data && chown app /data
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://localhost:8000/api/health')"
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--log-level", "warning"]
