"""비밀번호 해시(Argon2id), 무작위 토큰, 내부 해시(SPEC 11.2).

세션·초대·CSRF 토큰은 원문을 저장하지 않고 SHA-256 해시만 저장한다.
IP와 이메일은 키를 넣은 HMAC로만 다룬다(감사 기록, 시도 제한 키).
"""

import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.core.config import get_settings

# argon2-cffi 기본값은 RFC 9106의 권장 프로필(Argon2id)이다.
_hasher = PasswordHasher()
# 없는 계정에도 같은 시간이 걸리도록 비교에 쓰는 해시
_DUMMY_HASH = _hasher.hash("timing-equalizer-not-a-password")

PASSWORD_MIN = 10
PASSWORD_MAX = 128


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerificationError, InvalidHashError):
        return False


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def keyed_hash(value: str, purpose: str) -> str:
    key = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(key, f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def normalize_email(email: str) -> str:
    return email.strip().lower()
