"""api 테스트 공통 준비."""

from __future__ import annotations

import os
import secrets

import pytest

from api.config import Settings
from shared.paths import ROOT

# conftest가 두 번 불러와져도 같은 값을 쓰도록 실행마다 한 번 만들어 환경 변수에 둔다.
ADMIN_PW = os.environ.setdefault("TEST_ADMIN_PW", secrets.token_urlsafe(12))
VIEWER_PW = os.environ.setdefault("TEST_VIEWER_PW", secrets.token_urlsafe(12))
TOKENS = {
    rid: os.environ.setdefault(f"TEST_TOKEN_{rid}", secrets.token_urlsafe(24))
    for rid in ("go1-a", "go1-b", "go1-c", "go1-d")
}


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(
        jwt_secret=secrets.token_urlsafe(48),
        admin_username="admin",
        admin_password=ADMIN_PW,
        viewer_username="viewer",
        viewer_password=VIEWER_PW,
        device_tokens=dict(TOKENS),
        database_url=f"sqlite:///{(tmp_path / 'app.db').as_posix()}",
        scenario=ROOT / "scenarios" / "warehouse.json",
        command_timeout_s=0.5,
        offline_after_s=0.6,
    )
