"""로그인, JWT, 권한 (SPEC 9.1)."""

from __future__ import annotations

import hmac
import time
from dataclasses import dataclass

import bcrypt
import jwt

ALGORITHM = "HS256"


class AuthError(Exception):
    """인증 실패."""


@dataclass(frozen=True)
class Principal:
    """로그인한 사용자."""

    user_id: int
    username: str
    role: str

    @property
    def is_admin(self) -> bool:
        """관리자면 True."""
        return self.role == "admin"


def hash_password(password: str) -> str:
    """Bcrypt 해시."""
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    """비밀번호가 해시와 맞으면 True."""
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("ascii"))
    except ValueError:
        return False


#: 없는 아이디일 때도 같은 시간이 걸리도록 비교에 쓰는 해시.
DUMMY_HASH = hash_password("not-a-real-password")


def issue_token(secret: str, p: Principal, hours: float) -> tuple[str, int]:
    """JWT를 만든다. (토큰, 만료까지 초)."""
    now = int(time.time())
    exp = int(hours * 3600)
    payload = {
        "sub": str(p.user_id),
        "name": p.username,
        "role": p.role,
        "iat": now,
        "exp": now + exp,
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM), exp


def read_token(secret: str, token: str) -> Principal:
    """JWT를 검증한다.

    Raises:
        AuthError: 형식이 틀리거나 만료됐을 때.
    """
    try:
        data = jwt.decode(
            token, secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
    except jwt.ExpiredSignatureError as e:
        raise AuthError("token_expired") from e
    except jwt.PyJWTError as e:
        raise AuthError("invalid_token") from e
    role = data.get("role")
    if role not in ("admin", "viewer"):
        raise AuthError("invalid_token")
    return Principal(user_id=int(data["sub"]), username=str(data.get("name", "")), role=role)


def check_device_token(expected: dict[str, str], robot_id: str, header: str | None) -> bool:
    """장치 토큰 헤더 ``Bearer <토큰>``이 맞으면 True."""
    want = expected.get(robot_id)
    if not want or not header or not header.startswith("Bearer "):
        return False
    return hmac.compare_digest(header.removeprefix("Bearer ").encode(), want.encode())
