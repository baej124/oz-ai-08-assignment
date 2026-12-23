# fleet: 로봇 4대 시뮬레이터. 화면을 그리지 않으므로 그래픽 설정이 필요 없다.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir \
    numpy==2.5.5 onnxruntime==1.29.0 pydantic==2.14.4 mujoco==4.2.0 websockets==17.4
COPY shared ./shared
COPY sim ./sim
COPY fleet ./fleet
COPY assets/go1 ./assets/go1
COPY scenarios ./scenarios
RUN useradd -m app
USER app
CMD ["python", "-m", "fleet.main"]
