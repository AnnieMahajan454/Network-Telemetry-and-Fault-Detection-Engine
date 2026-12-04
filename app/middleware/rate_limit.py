"""Per-client-IP rate limiting (slowapi), applied to every route by middleware."""

from fastapi import FastAPI
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from app.core.config import get_settings


def build_limiter(default_limit: str, enabled: bool = True) -> Limiter:
    return Limiter(key_func=get_remote_address, default_limits=[default_limit], enabled=enabled)


def install_rate_limiting(app: FastAPI, limiter: Limiter) -> None:
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)


_settings = get_settings()
limiter = build_limiter(_settings.rate_limit_default, _settings.rate_limit_enabled)
