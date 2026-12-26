from __future__ import annotations

import logging
import time
import uuid
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.cache import TTLCache
from app.config import Settings, get_settings
from app.logging_config import configure_logging
from app.routers.api import router as api_router
from app.services.data_service import PharmaShieldDataService

logger = logging.getLogger(__name__)


def create_app(settings: Optional[Settings] = None, data_service: Optional[PharmaShieldDataService] = None) -> FastAPI:
    cfg = settings or get_settings()
    configure_logging(
        level=cfg.log_level,
        extra_secrets=[cfg.databricks_token] if cfg.databricks_token else [],
    )

    app = FastAPI(
        title="PharmaShield AI API",
        version=cfg.app_version,
        description=(
            "Read-only Pharmaceutical Supply Chain Intelligence & MLOps API connected to "
            "Azure Databricks Unity Catalog (`pharmashield`). Provides explicitly labelled "
            "offline synthetic demo mode when Databricks credentials are not configured."
        ),
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    cache = TTLCache(ttl_seconds=cfg.cache_ttl_seconds)
    app.state.settings = cfg
    app.state.data_service = data_service or PharmaShieldDataService(settings=cfg, cache=cache)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "OPTIONS"],
        allow_headers=["Content-Type", "Accept"],
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):
        request_id = str(uuid.uuid4())[:8]
        started = time.perf_counter()
        try:
            response = await call_next(request)
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            response.headers["X-Request-ID"] = request_id
            response.headers["X-PharmaShield-Mode"] = app.state.data_service.mode
            logger.info(
                "request completed",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                    "data_mode": app.state.data_service.mode,
                },
            )
            return response
        except Exception:
            duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
            logger.exception(
                "unhandled request exception",
                extra={
                    "request_id": request_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": 500,
                    "duration_ms": duration_ms,
                    "data_mode": app.state.data_service.mode,
                },
            )
            return JSONResponse(
                status_code=500,
                content={
                    "error": "Internal server error",
                    "request_id": request_id,
                    "detail": "An unexpected error occurred while processing the request.",
                },
            )

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content={
                "error": "Validation error",
                "detail": "One or more request parameters are invalid.",
                "fields": [
                    {"loc": [str(x) for x in err.get("loc", [])], "msg": err.get("msg", "Invalid value")}
                    for err in exc.errors()
                ],
            },
        )

    @app.get("/", include_in_schema=False)
    def root():
        return {
            "service": "PharmaShield AI API",
            "version": cfg.app_version,
            "mode": app.state.data_service.mode,
            "docs": "/docs",
            "health": "/api/health",
        }

    app.include_router(api_router)
    logger.info("PharmaShield AI backend initialized: %s", cfg.safe_summary())
    return app


app = create_app()
