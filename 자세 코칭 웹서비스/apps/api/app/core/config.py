"""환경 변수 설정. 값은 .env 또는 컨테이너 환경에서 읽는다."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

# 컨테이너에서는 /src/exercises, 저장소에서는 루트의 exercises/
_DEFAULT_EXERCISES = Path(__file__).resolve().parents[4] / "exercises"
# 자세 분류 모델 묶음(섀도 모드). 컨테이너에서는 /src/models/pose-classifier/v1
_DEFAULT_POSE_MODELS = Path(__file__).resolve().parents[4] / "models" / "pose-classifier" / "v1"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="LBC_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"
    # 실행 중인 서버가 쓰는 계정. 행 수준 보안을 우회할 권한이 없다(SPEC 9.2).
    database_url: SecretStr = SecretStr("postgresql+psycopg://localhost:5432/lbc")
    # 마이그레이션과 시험 DB 준비에만 쓰는 소유자 계정. 서버 코드는 읽지 않는다.
    migration_database_url: SecretStr | None = None
    # 마이그레이션이 만드는 애플리케이션 계정의 비밀번호
    app_db_password: SecretStr | None = None
    redis_url: str = "redis://localhost:6379/0"
    # IP 해시와 같은 내부 서명에 쓰는 키
    secret_key: SecretStr = SecretStr("dev-only-secret-change-me")

    exercises_dir: Path = _DEFAULT_EXERCISES
    pose_model_dir: Path = _DEFAULT_POSE_MODELS
    session_hours: int = 12
    # 이 주소에서 온 요청만 상태를 바꿀 수 있다(CSRF, Origin 확인)
    allowed_origins: list[str] = [
        "http://127.0.0.1:8088",
        "http://localhost:8088",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    ]
    # 운동 리포트의 LLM(SPEC 12장). OpenAI 호환 /chat/completions 주소를 쓴다.
    # off: 템플릿만, external: 상용 API(기관 허용 + 회원 동의 + 키가 모두 있어야 보냄), local: 로컬
    # 모델
    llm_mode: Literal["off", "external", "local"] = "off"
    llm_base_url: str | None = None
    llm_api_key: SecretStr | None = None
    llm_model: str | None = None
    llm_timeout_s: float = 30.0
    login_max_failures: int = 5
    login_window_s: int = 900

    @property
    def secure_cookies(self) -> bool:
        return self.env == "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
