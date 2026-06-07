# app/middleware/rate_limit.py
import logging
from typing import Any

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings

# lazy redis client (bound to loop when first created)
_redis_client: Any = None


def get_redis_client() -> Any:
    global _redis_client
    if _redis_client is None:
        import redis.asyncio as redis

        _redis_client = redis.from_url(settings.redis_url, decode_responses=True)
    return _redis_client

logger = logging.getLogger(__name__)

RATE_LIMIT_REQUESTS = 60
RATE_LIMIT_WINDOW = 60  # seconds
RATE_LIMITED_PATHS = {"/api/chat"}


class RateLimitMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, redis_client: Any = None):
        super().__init__(app)
        # optional client passed (used in tests); otherwise use lazy getter
        self.redis = redis_client

    async def dispatch(self, request: Request, call_next) -> Response:
        # Only rate limit configured paths
        if request.url.path not in RATE_LIMITED_PATHS:
            return await call_next(request)

        # Identify user by JWT subject — fall back to IP
        user_key = self._extract_user_key(request)
        redis_key = f"rate_limit:{user_key}"

        try:
            client = self.redis or get_redis_client()
            current = await client.incr(redis_key)
            if current == 1:
                # First request in window — set expiry
                await client.expire(redis_key, RATE_LIMIT_WINDOW)

            ttl = await client.ttl(redis_key)

            if current > RATE_LIMIT_REQUESTS:
                logger.warning(f"rate_limit: {user_key!r} exceeded {RATE_LIMIT_REQUESTS} req/min")
                return JSONResponse(
                    status_code=429,
                    content={"detail": f"Rate limit exceeded. Try again in {ttl}s."},
                    headers={"Retry-After": str(ttl)},
                )

        except Exception as e:
            # Redis down or other error — fail open (don't block users)
            logger.error(f"rate_limit: Redis error, skipping limit — {e}")

        return await call_next(request)

    def _extract_user_key(self, request: Request) -> str:
        """Use JWT sub claim if present, otherwise fall back to client IP."""
        try:
            auth = request.headers.get("Authorization", "")
            if auth.startswith("Bearer "):
                from jose import jwt
                token = auth.removeprefix("Bearer ")
                payload = jwt.decode(
                    token,
                    settings.secret_key,
                    algorithms=[settings.algorithm],
                    options={"verify_exp": False},  # expiry checked elsewhere
                )
                return f"user:{payload['sub']}"
        except Exception:
            pass
        # Fallback: X-Forwarded-For or direct IP
        forwarded = request.headers.get("X-Forwarded-For")
        ip = forwarded.split(",")[0].strip() if forwarded else request.client.host
        return f"ip:{ip}"