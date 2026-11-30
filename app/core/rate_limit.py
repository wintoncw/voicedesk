"""Rate limiting middleware and utilities.

This module provides simple in-memory rate limiting for the API.
For production use with multiple instances, consider using Redis.

Usage:
    from app.core.rate_limit import RateLimiter, rate_limit

    # Global rate limiter
    limiter = RateLimiter(max_requests=100, window_seconds=60)

    @app.get("/api/endpoint")
    @rate_limit(limiter)
    async def endpoint():
        ...

    # Or as middleware
    app.add_middleware(RateLimitMiddleware, max_requests=100, window_seconds=60)
"""

from __future__ import annotations

import time
from collections.abc import Awaitable, Callable  # noqa: TC003 - needed at runtime
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, ParamSpec, TypeVar

from fastapi import HTTPException, Request, Response, status
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.logging import get_logger

logger = get_logger(__name__)

P = ParamSpec("P")
T = TypeVar("T")


@dataclass
class RateLimitState:
    """State for a single rate limit window."""

    requests: int = 0
    window_start: float = field(default_factory=time.time)


@dataclass
class RateLimiter:
    """Simple in-memory rate limiter using sliding window.

    For production multi-instance deployments, consider using Redis
    or another distributed rate limiting solution.

    Attributes:
        max_requests: Maximum requests allowed in the window
        window_seconds: Size of the sliding window in seconds
    """

    max_requests: int = 100
    window_seconds: int = 60
    _state: dict[str, RateLimitState] = field(default_factory=dict)

    def _get_key(self, identifier: str) -> str:
        """Generate a rate limit key."""
        return identifier

    def _cleanup_expired(self) -> None:
        """Remove expired entries to prevent memory leaks."""
        now = time.time()
        expired = [
            key
            for key, state in self._state.items()
            if now - state.window_start > self.window_seconds * 2
        ]
        for key in expired:
            del self._state[key]

    def is_allowed(self, identifier: str) -> tuple[bool, int, int]:
        """Check if a request is allowed.

        Args:
            identifier: Unique identifier (IP, API key, etc.)

        Returns:
            Tuple of (allowed, remaining_requests, retry_after_seconds)
        """
        now = time.time()
        key = self._get_key(identifier)

        # Periodic cleanup
        if len(self._state) > 10000:
            self._cleanup_expired()

        # Get or create state
        if key not in self._state:
            self._state[key] = RateLimitState(requests=0, window_start=now)

        state = self._state[key]

        # Check if window has expired
        if now - state.window_start > self.window_seconds:
            state.requests = 0
            state.window_start = now

        # Check rate limit
        if state.requests >= self.max_requests:
            retry_after = int(self.window_seconds - (now - state.window_start))
            return False, 0, max(1, retry_after)

        # Allow request
        state.requests += 1
        remaining = self.max_requests - state.requests

        return True, remaining, 0

    def reset(self, identifier: str) -> None:
        """Reset rate limit for an identifier."""
        key = self._get_key(identifier)
        if key in self._state:
            del self._state[key]


# Default rate limiters for different use cases
default_limiter = RateLimiter(max_requests=100, window_seconds=60)
webhook_limiter = RateLimiter(max_requests=50, window_seconds=60)
admin_limiter = RateLimiter(max_requests=200, window_seconds=60)


def rate_limit(
    limiter: RateLimiter = default_limiter,
    key_func: Callable[[Request], str] | None = None,
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """Decorator to apply rate limiting to an endpoint.

    Args:
        limiter: RateLimiter instance to use
        key_func: Function to extract rate limit key from request
                  Defaults to client IP address

    Example:
        @rate_limit(limiter=api_limiter)
        async def my_endpoint(request: Request):
            ...
    """

    def _get_identifier(request: Request) -> str:
        if key_func:
            return key_func(request)
        # Default to client IP
        client = request.client
        return client.host if client else "unknown"

    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            # Find request in args/kwargs
            request: Request | None = None
            for arg in args:
                if isinstance(arg, Request):
                    request = arg
                    break
            if not request:
                req = kwargs.get("request")
                if isinstance(req, Request):
                    request = req

            if not request:
                # Can't rate limit without request
                return await func(*args, **kwargs)

            identifier = _get_identifier(request)
            allowed, _remaining, retry_after = limiter.is_allowed(identifier)

            if not allowed:
                logger.warning(
                    "rate_limit_exceeded",
                    identifier=identifier,
                    retry_after=retry_after,
                )
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail={
                        "error": "rate_limit_exceeded",
                        "message": "Too many requests. Please try again later.",
                        "spoken": "I'm receiving too many requests right now. Please wait a moment and try again.",
                        "retry_after": retry_after,
                    },
                    headers={"Retry-After": str(retry_after)},
                )

            return await func(*args, **kwargs)

        return wrapper

    return decorator


class RateLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to apply rate limiting to all requests.

    Applies a global rate limit per client IP address.
    Webhook endpoints and health checks are excluded.
    """

    def __init__(
        self,
        app: Any,
        max_requests: int = 100,
        window_seconds: int = 60,
        exclude_paths: list[str] | None = None,
    ):
        super().__init__(app)
        self.limiter = RateLimiter(max_requests=max_requests, window_seconds=window_seconds)
        self.exclude_paths = exclude_paths or ["/healthz", "/docs", "/openapi.json"]

    async def dispatch(
        self,
        request: Request,
        call_next: Callable[[Request], Any],
    ) -> Response:
        # Skip rate limiting for excluded paths
        if request.url.path in self.exclude_paths:
            result: Response = await call_next(request)
            return result

        # Get client identifier
        client = request.client
        identifier = client.host if client else "unknown"

        # Check rate limit
        allowed, remaining, retry_after = self.limiter.is_allowed(identifier)

        if not allowed:
            logger.warning(
                "rate_limit_exceeded",
                identifier=identifier,
                path=request.url.path,
                retry_after=retry_after,
            )
            return Response(
                content='{"error": "rate_limit_exceeded", "message": "Too many requests"}',
                status_code=429,
                media_type="application/json",
                headers={
                    "Retry-After": str(retry_after),
                    "X-RateLimit-Limit": str(self.limiter.max_requests),
                    "X-RateLimit-Remaining": "0",
                },
            )

        # Process request and add rate limit headers
        response: Response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(self.limiter.max_requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)

        return response
