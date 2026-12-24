"""로그인 시도 제한(SPEC 11.2). 비밀번호가 맞지 않은 로그인 횟수를 Redis에 일정 시간 센다.

키에는 이메일과 IP 원문 대신 HMAC 해시를 쓴다.
"""

from functools import lru_cache

from redis.asyncio import Redis

from app.core.config import get_settings
from app.core.security import keyed_hash


@lru_cache
def get_redis() -> Redis:
    client: Redis = Redis.from_url(get_settings().redis_url)
    return client


def _keys(email: str, ip: str) -> list[str]:
    return [
        f"login_fail:email:{keyed_hash(email, 'login')}",
        f"login_fail:ip:{keyed_hash(ip, 'login')}",
    ]


# 같은 IP에서는 여러 계정을 시도할 수 있으므로 더 넉넉하게 둔다.
_IP_FACTOR = 4


async def retry_after(redis: Redis, email: str, ip: str) -> int | None:
    """막혀 있으면 남은 초, 아니면 None"""
    s = get_settings()
    email_key, ip_key = _keys(email, ip)
    counts = await redis.mget(email_key, ip_key)
    email_n = int(counts[0] or 0)
    ip_n = int(counts[1] or 0)
    if email_n >= s.login_max_failures:
        return max(1, int(await redis.ttl(email_key)))
    if ip_n >= s.login_max_failures * _IP_FACTOR:
        return max(1, int(await redis.ttl(ip_key)))
    return None


async def record_failure(redis: Redis, email: str, ip: str) -> None:
    window = get_settings().login_window_s
    async with redis.pipeline(transaction=True) as p:
        for key in _keys(email, ip):
            p.incr(key)
            p.expire(key, window, nx=True)
        await p.execute()


async def clear_failures(redis: Redis, email: str) -> None:
    await redis.delete(_keys(email, "")[0])
