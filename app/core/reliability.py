"""Reliability utilities: retries, timeouts, and circuit breakers.

This module provides decorators and utilities for making external service
calls more reliable through:
- Automatic retries with exponential backoff
- Configurable timeouts
- Latency tracking and logging

Usage:
    from app.core.reliability import with_retry, with_timeout

    @with_retry(max_attempts=3)
    async def call_external_api():
        ...

    @with_timeout(seconds=10)
    async def slow_operation():
        ...
"""

from __future__ import annotations

import asyncio
import builtins
from collections.abc import Awaitable, Callable  # noqa: TC003 - needed at runtime
from functools import wraps
from typing import ParamSpec, TypeVar

from tenacity import (
    AsyncRetrying,
    RetryError,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.logging import get_logger

logger = get_logger(__name__)

P = ParamSpec("P")
T = TypeVar("T")  # Keep for with_retry/with_timeout compatibility


class ServiceUnavailableError(Exception):
    """External service is temporarily unavailable."""

    def __init__(self, service_name: str, message: str = "Service unavailable"):
        self.service_name = service_name
        self.message = message
        super().__init__(f"{service_name}: {message}")


class TimeoutError(Exception):
    """Operation timed out."""

    def __init__(self, operation: str, timeout_seconds: float):
        self.operation = operation
        self.timeout_seconds = timeout_seconds
        super().__init__(f"{operation} timed out after {timeout_seconds}s")


def with_retry(
    max_attempts: int = 3,
    min_wait: float = 1.0,
    max_wait: float = 10.0,
    retry_on: tuple[type[Exception], ...] = (
        ServiceUnavailableError,
        ConnectionError,
        TimeoutError,
    ),
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """Decorator to retry async functions with exponential backoff.

    Args:
        max_attempts: Maximum number of attempts (default 3)
        min_wait: Minimum wait time between retries in seconds
        max_wait: Maximum wait time between retries in seconds
        retry_on: Tuple of exception types to retry on

    Returns:
        Decorated function that retries on failure
    """

    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            attempt = 0
            try:
                async for attempt_obj in AsyncRetrying(
                    stop=stop_after_attempt(max_attempts),
                    wait=wait_exponential(multiplier=1, min=min_wait, max=max_wait),
                    retry=retry_if_exception_type(retry_on),
                    reraise=True,
                ):
                    with attempt_obj:
                        attempt = attempt_obj.retry_state.attempt_number
                        if attempt > 1:
                            logger.info(
                                "retry_attempt",
                                function=func.__name__,
                                attempt=attempt,
                                max_attempts=max_attempts,
                            )
                        return await func(*args, **kwargs)
            except RetryError as e:
                last_exception = e.last_attempt.exception()
                logger.error(
                    "retry_exhausted",
                    function=func.__name__,
                    attempts=attempt,
                    error=str(last_exception),
                )
                if last_exception is not None:
                    raise last_exception from e
                raise RuntimeError("All retry attempts failed with no exception") from e

            # This should never be reached, but satisfies type checker
            raise RuntimeError("Retry logic failed unexpectedly")

        return wrapper

    return decorator


def with_timeout(
    seconds: float,
    operation_name: str | None = None,
) -> Callable[[Callable[P, Awaitable[T]]], Callable[P, Awaitable[T]]]:
    """Decorator to add timeout to async functions.

    Args:
        seconds: Timeout in seconds
        operation_name: Optional name for error messages (defaults to function name)

    Returns:
        Decorated function with timeout
    """

    def decorator(func: Callable[P, Awaitable[T]]) -> Callable[P, Awaitable[T]]:
        @wraps(func)
        async def wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
            op_name = operation_name or func.__name__
            try:
                return await asyncio.wait_for(func(*args, **kwargs), timeout=seconds)
            except builtins.TimeoutError:
                logger.warning(
                    "operation_timeout",
                    operation=op_name,
                    timeout_seconds=seconds,
                )
                raise TimeoutError(op_name, seconds) from None

        return wrapper

    return decorator


class LatencyTracker:
    """Context manager for tracking operation latency."""

    def __init__(self, operation: str, warn_threshold_ms: float = 1000.0):
        self.operation = operation
        self.warn_threshold_ms = warn_threshold_ms
        self.start_time: float = 0
        self.duration_ms: float = 0

    async def __aenter__(self) -> LatencyTracker:
        import time

        self.start_time = time.perf_counter()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: object,
    ) -> None:
        import time

        self.duration_ms = (time.perf_counter() - self.start_time) * 1000

        log_data = {
            "operation": self.operation,
            "duration_ms": round(self.duration_ms, 2),
        }

        if exc_type:
            log_data["error"] = str(exc_val)
            logger.warning("operation_failed", **log_data)
        elif self.duration_ms > self.warn_threshold_ms:
            logger.warning("operation_slow", **log_data)
        else:
            logger.debug("operation_completed", **log_data)


async def retry_with_fallback[R](
    primary: Callable[[], Awaitable[R]],
    fallback: Callable[[], Awaitable[R]],
    primary_name: str = "primary",
    fallback_name: str = "fallback",
) -> R:
    """Execute primary function, falling back on failure.

    Args:
        primary: Primary async function to try
        fallback: Fallback async function if primary fails
        primary_name: Name for logging
        fallback_name: Name for logging

    Returns:
        Result from either primary or fallback

    Raises:
        Exception: If both primary and fallback fail
    """
    try:
        return await primary()
    except Exception as primary_error:
        logger.warning(
            "primary_failed_using_fallback",
            primary=primary_name,
            fallback=fallback_name,
            error=str(primary_error),
        )
        try:
            return await fallback()
        except Exception as fallback_error:
            logger.error(
                "fallback_also_failed",
                primary=primary_name,
                fallback=fallback_name,
                primary_error=str(primary_error),
                fallback_error=str(fallback_error),
            )
            raise
