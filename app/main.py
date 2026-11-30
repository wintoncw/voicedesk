"""FastAPI application entry point."""

from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.router import api_router
from app.core.config import get_settings
from app.core.database import close_db
from app.core.exceptions import VoiceDeskError
from app.core.logging import get_logger, setup_logging

settings = get_settings()
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """Application lifespan manager."""
    setup_logging()
    logger.info(
        "application_starting",
        app=settings.app_name,
        environment=settings.app_env,
    )
    yield
    logger.info("application_shutting_down")
    await close_db()


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    app = FastAPI(
        title=settings.app_name,
        description="Voice AI receptionist API for ElevenLabs Agents",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/docs" if settings.debug else None,
        redoc_url="/redoc" if settings.debug else None,
    )

    # Add reliability middleware (latency logging, request IDs)
    from app.core.middleware import add_reliability_middleware

    add_reliability_middleware(app)

    # Set up OpenTelemetry if configured
    from app.core.telemetry import setup_telemetry

    setup_telemetry(app)

    app.include_router(api_router)

    @app.exception_handler(VoiceDeskError)
    async def voicedesk_error_handler(
        request: Request,
        exc: VoiceDeskError,
    ) -> JSONResponse:
        """Handle VoiceDesk errors with structured responses."""
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.detail,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request,
        exc: RequestValidationError,
    ) -> JSONResponse:
        """Handle validation errors with voice-friendly messages.

        Sanitizes error details so non-JSON-serializable objects (e.g. ValueError
        in pydantic ctx) never reach the response or logs as input echoes.
        """
        raw_errors = exc.errors()
        first_error = raw_errors[0] if raw_errors else {}
        safe_errors = [
            {
                "loc": list(err.get("loc", ())),
                "msg": str(err.get("msg", "")),
                "type": str(err.get("type", "")),
            }
            for err in raw_errors
        ]

        return JSONResponse(
            status_code=422,
            content={
                "error": "validation_error",
                "message": f"Invalid request: {first_error.get('msg', 'unknown error')}",
                "spoken": "I didn't understand that request. Could you try again?",
                "details": {"errors": safe_errors},
            },
        )

    @app.exception_handler(Exception)
    async def general_error_handler(
        request: Request,
        exc: Exception,
    ) -> JSONResponse:
        """Handle unexpected errors."""
        logger.exception("unhandled_exception", exc_info=exc)

        return JSONResponse(
            status_code=500,
            content={
                "error": "internal_error",
                "message": "An unexpected error occurred",
                "spoken": "I'm having a technical issue. Please try again or ask to speak with someone.",
            },
        )

    return app


app = create_app()


def get_application() -> Any:
    """Get the app instance (for gunicorn/uvicorn)."""
    return app
