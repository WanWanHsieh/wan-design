import logging
from collections.abc import Callable

from fastapi import HTTPException, Request

from app.core.config import settings
from app.core.rate_limiter import RateLimiter, pick_client_ip

logger = logging.getLogger("uvicorn.error")
limiter = RateLimiter()
_diagnostic_logs_left = 5


def rate_limit(scope: str, limit: int, window_seconds: int) -> Callable[[Request], None]:
    """FastAPI dependency: allow `limit` calls per client IP per `window_seconds` for `scope`.

    Over the limit -> HTTP 429 with a Retry-After header.
    """

    def dependency(request: Request) -> None:
        if not settings.RATE_LIMIT_ENABLED:
            return
        global _diagnostic_logs_left
        peer = request.client.host if request.client else None
        xff = request.headers.get("x-forwarded-for")
        ip = pick_client_ip(xff, peer, settings.RATE_LIMIT_XFF_FROM_RIGHT)
        if _diagnostic_logs_left > 0:
            # Temporary: lets the owner confirm which X-Forwarded-For entry is the real visitor
            # on Render (a shared proxy/CDN address here would put everyone in one bucket).
            _diagnostic_logs_left -= 1
            logger.warning(
                "rate-limit ip check: xff=%r cf-connecting-ip=%r peer=%r picked=%r",
                xff,
                request.headers.get("cf-connecting-ip"),
                peer,
                ip,
            )
        retry_after = limiter.check(f"{scope}:{ip}", limit, window_seconds)
        if retry_after:
            raise HTTPException(
                status_code=429,
                detail="操作太頻繁，請稍後再試。",
                headers={"Retry-After": str(retry_after)},
            )

    return dependency


# One shared bucket for login/register/self-update (admin + storefront), so alternating
# between them does not multiply an attacker's attempts.
auth_rate_limit = rate_limit("auth", limit=10, window_seconds=15 * 60)
# Token refresh needs a refresh token (not guessable) and the admin UI calls it automatically,
# so it gets its own looser bucket and can never lock an admin out because of failed logins.
refresh_rate_limit = rate_limit("refresh", limit=60, window_seconds=15 * 60)
order_create_rate_limit = rate_limit("order-create", limit=10, window_seconds=60 * 60)
order_lookup_rate_limit = rate_limit("order-lookup", limit=20, window_seconds=10 * 60)
