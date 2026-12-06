"""Redis-backed rate limiting with an in-process development fallback."""

import hashlib
import time
from typing import Any

from fastapi import HTTPException, Request

from app_config import REDIS_URL

try:
    import redis
except Exception:  # pragma: no cover - Redis is optional for local development
    redis = None


_memory_limits: dict[str, list[float]] = {}
_redis_client: Any | None = None


def check_rate_limit(key: str, limit: int, window_seconds: int, detail: str) -> None:
    global _redis_client
    redis_key = f"couple-template:rate:{hashlib.sha256(key.encode()).hexdigest()}"
    if redis is not None and REDIS_URL.lower() not in {"", "0", "false", "no", "off", "disabled"}:
        try:
            if _redis_client is None:
                _redis_client = redis.Redis.from_url(
                    REDIS_URL,
                    decode_responses=True,
                    socket_connect_timeout=1,
                    socket_timeout=1,
                )
            count = int(_redis_client.incr(redis_key))
            if count == 1:
                _redis_client.expire(redis_key, window_seconds)
            if count > limit:
                raise HTTPException(status_code=429, detail=detail)
            return
        except HTTPException:
            raise
        except Exception:
            _redis_client = None

    now = time.monotonic()
    if len(_memory_limits) > 5000:
        oldest_allowed = now - max(window_seconds, 3600)
        stale_keys = [item for item, values in _memory_limits.items() if not values or values[-1] < oldest_allowed]
        for stale_key in stale_keys[:1000]:
            _memory_limits.pop(stale_key, None)
    bucket = [timestamp for timestamp in _memory_limits.get(key, []) if now - timestamp < window_seconds]
    if len(bucket) >= limit:
        _memory_limits[key] = bucket
        raise HTTPException(status_code=429, detail=detail)
    bucket.append(now)
    _memory_limits[key] = bucket


def request_ip(request: Request) -> str:
    real_ip = request.headers.get("x-real-ip", "").strip()
    return (real_ip or (request.client.host if request.client else "")).strip()[:80]
