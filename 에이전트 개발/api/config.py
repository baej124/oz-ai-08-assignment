"""환경 변수 설정 (SPEC 11).

비밀번호나 비밀키가 비어 있으면 시작하지 않고 이유를 알려준다. 비밀 값 자체는 출력하지
않는다.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from shared import paths

#: 비밀키 최소 길이 (HS256).
MIN_SECRET_LEN = 32


class ConfigError(RuntimeError):
    """설정이 잘못돼 시작할 수 없다."""


@dataclass(frozen=True)
class Settings:
    """api 설정."""

    jwt_secret: str
    admin_username: str
    admin_password: str
    viewer_username: str
    viewer_password: str
    device_tokens: dict[str, str]
    database_url: str = "sqlite:///data/app.db"
    scenario: Path = paths.SCENARIOS / "warehouse.json"
    artifacts: Path = paths.ARTIFACTS
    token_hours: float = 8.0
    cors_origins: tuple[str, ...] = field(default_factory=tuple)
    #: 시간 간격 (테스트에서 줄인다)
    command_timeout_s: float = 3.0
    offline_after_s: float = 2.0

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        """환경 변수에서 읽는다.

        Raises:
            ConfigError: 필요한 값이 없거나 형식이 틀릴 때.
        """
        env = os.environ if env is None else env
        problems = []
        secret = env.get("JWT_SECRET", "")
        if len(secret) < MIN_SECRET_LEN:
            problems.append(f"JWT_SECRET이 비어 있거나 {MIN_SECRET_LEN}자보다 짧다")
        for key in ("ADMIN_PASSWORD", "VIEWER_PASSWORD"):
            if not env.get(key):
                problems.append(f"{key}가 비어 있다")
        tokens: dict[str, str] = {}
        for part in env.get("DEVICE_TOKENS", "").split(","):
            rid, sep, tok = part.strip().partition(":")
            if not rid:
                continue
            if not sep or len(tok.strip()) < 16:
                problems.append(f"DEVICE_TOKENS의 {rid} 토큰이 비어 있거나 16자보다 짧다")
                continue
            tokens[rid.strip()] = tok.strip()
        if not tokens:
            problems.append("DEVICE_TOKENS가 비어 있다")
        if problems:
            raise ConfigError("api를 시작할 수 없다: " + "; ".join(problems))
        scenario = Path(env.get("SCENARIO", "scenarios/warehouse.json"))
        if not scenario.is_absolute():
            scenario = paths.ROOT / scenario
        origins = tuple(o.strip() for o in env.get("CORS_ORIGINS", "").split(",") if o.strip())
        return cls(
            jwt_secret=secret,
            admin_username=env.get("ADMIN_USERNAME", "admin"),
            admin_password=env["ADMIN_PASSWORD"],
            viewer_username=env.get("VIEWER_USERNAME", "viewer"),
            viewer_password=env["VIEWER_PASSWORD"],
            device_tokens=tokens,
            database_url=env.get("DATABASE_URL", "sqlite:///data/app.db"),
            scenario=scenario,
            artifacts=Path(env.get("ARTIFACTS", str(paths.ARTIFACTS))),
            cors_origins=origins,
        )
