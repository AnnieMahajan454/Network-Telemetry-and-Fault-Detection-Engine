"""FastAPI application factory and ASGI entrypoint (`uvicorn app.main:app`)."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from prometheus_fastapi_instrumentator import Instrumentator

from app.core.config import get_settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import configure_logging
from app.db.session import init_db
from app.middleware.rate_limit import install_rate_limiting, limiter
from app.middleware.request_logging import RequestLoggingMiddleware
from app.routers import auth, devices, health, incidents, monitoring, ws


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    init_db()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Telemetry collection, fault detection, alerting and incident management for network devices.",
        lifespan=lifespan,
    )
    register_exception_handlers(app)
    install_rate_limiting(app, limiter)
    app.add_middleware(RequestLoggingMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    for module_router in (
        auth.router,
        devices.router,
        monitoring.router,
        incidents.alerts_router,
        incidents.router,
        ws.router,
    ):
        app.include_router(module_router, prefix=settings.api_prefix)

    @app.get("/", include_in_schema=False)
    def root() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    Instrumentator().instrument(app).expose(app, include_in_schema=False)
    return app


app = create_app()
