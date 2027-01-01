from __future__ import annotations

import logging
import base64
import binascii
import secrets
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse

from app.cache import TTLCache
from app.config import Settings, get_settings
from app.logging_config import configure_logging
from app.routers.api import router as api_router
from app.routers.assistant import router as assistant_router
from app.services.assistant import AssistantService
from app.routers.disease import router as disease_router
from app.services.disease_demand import DiseaseDemandService
from app.services.data_service import PharmaShieldDataService

logger = logging.getLogger(__name__)


def create_app(settings: Optional[Settings] = None, data_service: Optional[PharmaShieldDataService] = None) -> FastAPI:
    cfg = settings or get_settings()
    if cfg.require_auth and (not cfg.web_username or not cfg.web_password):
        raise ValueError("Dashboard authentication requires PHARMASHIELD_WEB_USERNAME and PHARMASHIELD_WEB_PASSWORD")
    static_directory = Path(cfg.static_directory).resolve() if cfg.static_directory else None
    if static_directory and not (static_directory / "index.html").is_file():
        raise ValueError("PHARMASHIELD_STATIC_DIR must contain the built frontend index.html")
    configure_logging(
        level=cfg.log_level,
        extra_secrets=[cfg.databricks_token, cfg.openai_api_key],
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
    app.state.assistant = AssistantService(cfg, app.state.data_service)
    app.state.assistant_requests = deque(maxlen=12)
    app.state.assistant_active = 0
    app.state.disease_demand = DiseaseDemandService(app.state.data_service)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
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

    @app.middleware("http")
    async def dashboard_authentication(request: Request, call_next):
        if cfg.require_auth and request.url.path != "/healthz":
            username, password = "", ""
            scheme, _, encoded = request.headers.get("Authorization", "").partition(" ")
            if scheme.lower() == "basic":
                try:
                    username, _, password = base64.b64decode(encoded, validate=True).decode("utf-8").partition(":")
                except (binascii.Error, UnicodeError, ValueError):
                    pass
            username_valid = secrets.compare_digest(username.encode(), cfg.web_username.encode())
            password_valid = secrets.compare_digest(password.encode(), cfg.web_password.encode())
            if not (username_valid and password_valid):
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Sign in to PharmaShield AI"},
                    headers={"WWW-Authenticate": 'Basic realm="PharmaShield AI", charset="UTF-8"', "Cache-Control": "no-store"},
                )
        return await call_next(request)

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
        if static_directory:
            return FileResponse(static_directory / "index.html")
        return {
            "service": "PharmaShield AI API",
            "version": cfg.app_version,
            "mode": app.state.data_service.mode,
            "docs": "/docs",
            "health": "/api/health",
        }

    app.include_router(api_router)
    app.include_router(assistant_router)
    app.include_router(disease_router)
    @app.get("/healthz", include_in_schema=False)
    def deployment_health():
        return {"status": "ok"}

    if static_directory:
        @app.get("/{path:path}", include_in_schema=False)
        def frontend(path: str):
            if path == "api" or path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            candidate = (static_directory / path).resolve()
            if not candidate.is_relative_to(static_directory):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            if candidate.is_file():
                return FileResponse(candidate)
            if path.startswith("assets/") or candidate.suffix:
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            return FileResponse(static_directory / "index.html")
    logger.info("PharmaShield AI backend initialized: %s", cfg.safe_summary())
    return app


app = create_app()
