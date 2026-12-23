"""FastAPI application factory and health endpoint."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app.api import get_config, router
from app.schemas import HealthResponse
from app.services.events import BatchEventHub
from app.services.job_manager import JobManager
from app.settings import BackendSettings

logger = logging.getLogger(__name__)


def create_app(settings: BackendSettings | None = None) -> FastAPI:
    """Build an application with isolated settings and in-memory job state."""
    selected_settings = settings or BackendSettings.from_environment()
    selected_log_level = getattr(logging, selected_settings.log_level.upper())
    logging.basicConfig(level=selected_log_level)
    logging.getLogger().setLevel(selected_log_level)
    event_hub = BatchEventHub()
    job_manager = JobManager(selected_settings, event_hub)

    @asynccontextmanager
    async def lifespan(application: FastAPI) -> AsyncIterator[None]:
        yield
        await run_in_threadpool(job_manager.close)

    application = FastAPI(
        title="Concurrent Batch Image Processing API",
        version="0.6.0",
        description=(
            "Upload image batches, configure ordered transformations, and track "
            "processing through the concurrent Pillow engine."
        ),
        lifespan=lifespan,
    )
    application.state.settings = selected_settings
    application.state.job_manager = job_manager
    application.state.event_hub = event_hub
    application.add_middleware(
        CORSMiddleware,
        allow_origins=list(selected_settings.cors_origins),
        allow_credentials=False,
        allow_methods=["GET", "POST", "OPTIONS"],
        allow_headers=["*"],
    )
    application.include_router(router)

    @application.get("/health", response_model=HealthResponse, tags=["health"])
    @application.get("/api/v1/health", response_model=HealthResponse, tags=["health"], include_in_schema=False)
    def health_check(request: Request) -> HealthResponse:
        return HealthResponse(status="ok", engine=get_config(request))

    @application.exception_handler(HTTPException)
    async def http_error_handler(_: Request, exc: HTTPException) -> JSONResponse:
        code = {
            404: "not_found",
            409: "not_ready",
            413: "payload_too_large",
            415: "unsupported_media_type",
            422: "invalid_request",
            429: "capacity_exceeded",
        }.get(exc.status_code, "request_failed")
        message = exc.detail if isinstance(exc.detail, str) else "Request could not be completed."
        return JSONResponse(status_code=exc.status_code, content={"error": {"code": code, "message": message}})

    @application.exception_handler(RequestValidationError)
    async def request_validation_error_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
        del exc
        return JSONResponse(
            status_code=422,
            content={"error": {"code": "invalid_request", "message": "Request fields or multipart data are invalid."}},
        )

    @application.exception_handler(Exception)
    async def unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
        logger.error("Unhandled API exception", exc_info=(type(exc), exc, exc.__traceback__))
        return JSONResponse(
            status_code=500,
            content={"error": {"code": "internal_error", "message": "The server could not complete this request."}},
        )

    return application


app = create_app()
