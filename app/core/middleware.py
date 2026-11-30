"""FastAPI middleware for observability and reliability.

Middleware:
    - LatencyLoggingMiddleware: Logs request latency and slow endpoints
    - RequestIdMiddleware: Adds unique request IDs for tracing
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable  # noqa: TC003 - needed at runtime
from typing import Any

from fastapi import Request, Response  # noqa: TC002 - needed at runtime
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging import get_logger

logger = get_logger(__name__)


class LatencyLoggingMiddleware(BaseHTTPMiddleware):
    """Middleware to log request latency.

    Logs all requests with their duration. Warnings are emitted for slow requests.
    """

    def __init__(
        self,
        app: Any,
        slow_request_threshold_ms: float = 1000.0,
        exclude_paths: list[str] | None = None,
    ):
        super().__init__(app)
        self.slow_request_threshold_ms = slow_request_threshold_ms
        self.exclude_paths = exclude_paths or ["/healthz", "/docs", "/openapi.json"]

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Any],
    ) -> Response:
        # Skip logging for excluded paths
        if request.url.path in self.exclude_paths:
            result: Response = await call_next(request)
            return result

        start_time = time.perf_counter()
        response: Response | None = None
        error: Exception | None = None

        try:
            response = await call_next(request)
            return response
        except Exception as e:
            error = e
            raise
        finally:
            duration_ms = (time.perf_counter() - start_time) * 1000
            status_code = response.status_code if response else 500

            log_data = {
                "method": request.method,
                "path": request.url.path,
                "status_code": status_code,
                "duration_ms": round(duration_ms, 2),
                "client_ip": request.client.host if request.client else None,
            }

            # Add request ID if present
            request_id = getattr(request.state, "request_id", None)
            if request_id:
                log_data["request_id"] = request_id

            if error:
                log_data["error"] = str(error)
                logger.error("request_failed", **log_data)
            elif duration_ms > self.slow_request_threshold_ms:
                logger.warning("slow_request", **log_data)
            else:
                logger.info("request_completed", **log_data)


class RequestIdMiddleware(BaseHTTPMiddleware):
    """Middleware to add unique request IDs for tracing.

    Adds a unique ID to each request that can be used for log correlation.
    The ID is also returned in the X-Request-ID response header.
    """

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Any],
    ) -> Response:
        # Use incoming request ID if present, otherwise generate one
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id

        response: Response = await call_next(request)
        response.headers["X-Request-ID"] = request_id

        return response


def add_reliability_middleware(app: Any) -> None:
    """Add all reliability middleware to a FastAPI app.

    Args:
        app: FastAPI application instance
    """
    # Note: Order matters - later middleware wraps earlier
    # RequestId should be first (innermost) to ensure ID is available to other middleware
    app.add_middleware(LatencyLoggingMiddleware, slow_request_threshold_ms=1000.0)
    app.add_middleware(RequestIdMiddleware)
