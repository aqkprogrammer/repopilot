"""FastAPI application factory and entrypoint."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import structlog
import uvicorn
from fastapi import APIRouter, Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text

from repopilot import __version__
from repopilot.api import routes_repositories, routes_tasks
from repopilot.api.deps import ContainerDep, require_api_key
from repopilot.api.schemas import CapabilitiesOut
from repopilot.config import Settings, get_settings
from repopilot.container import Container, build_container
from repopilot.errors import AppError
from repopilot.logs import configure_logging, get_logger

log = get_logger(__name__)


def create_app(settings: Settings | None = None, container: Container | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.container = container or build_container(settings)
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        await app.state.container.runner.resume_unfinished()
        log.info(
            "startup",
            environment=settings.environment,
            llm=settings.llm_provider.value,
            sandbox=settings.sandbox_mode.value,
        )
        try:
            yield
        finally:
            log.info("shutdown_started")
            await app.state.container.aclose()
            log.info("shutdown_complete")

    app = FastAPI(
        title="RepoPilot API",
        version=__version__,
        description="Autonomous AI software engineer with human approval gates.",
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=request_id)
        started = time.perf_counter()
        try:
            response = await call_next(request)
        finally:
            structlog.contextvars.clear_contextvars()
        response.headers["x-request-id"] = request_id
        if request.url.path not in ("/health", "/health/ready"):
            log.info(
                "request",
                method=request.method,
                path=request.url.path,
                status=response.status_code,
                duration_ms=int((time.perf_counter() - started) * 1000),
            )
        return response

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": {"code": exc.code, "message": exc.message, "details": exc.details}},
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_failed",
                    "message": "Invalid request",
                    "details": {
                        "errors": [
                            {k: v for k, v in e.items() if k in ("loc", "msg", "type")}
                            for e in exc.errors()
                        ]
                    },
                }
            },
        )

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", error=str(exc))
        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "code": "internal_error",
                    "message": "Internal server error",
                    "details": {},
                }
            },
        )

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        return {"status": "ok", "version": __version__}

    @app.get("/health/ready", tags=["health"])
    async def ready(container: ContainerDep) -> JSONResponse:
        try:
            async with container.db.engine.connect() as connection:
                await connection.execute(text("SELECT 1"))
        except Exception as exc:
            return JSONResponse(
                status_code=503, content={"status": "unavailable", "database": str(exc)[:200]}
            )
        return JSONResponse({"status": "ready", "database": "ok"})

    api = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])

    @api.get("/capabilities", response_model=CapabilitiesOut, tags=["meta"])
    async def capabilities(container: ContainerDep) -> CapabilitiesOut:
        s = container.settings
        return CapabilitiesOut(
            llm_provider=container.llm.name if container.llm else "none",
            llm_model=container.llm.model if container.llm else None,
            embedding_model=container.embeddings.model if container.embeddings else None,
            sandbox=container.sandbox.name if container.sandbox else "disabled",
            github_token=s.github_token is not None,
            plan_approval_required=s.require_plan_approval,
            max_review_iterations=s.max_review_iterations,
        )

    api.include_router(routes_repositories.router)
    api.include_router(routes_tasks.router)
    app.include_router(api)
    return app


def run() -> None:
    settings = get_settings()
    uvicorn.run(
        "repopilot.main:create_app",
        factory=True,
        host="0.0.0.0",  # noqa: S104
        port=8000,
        timeout_graceful_shutdown=20,
        log_config=None,
        reload=settings.environment == "development",
    )
