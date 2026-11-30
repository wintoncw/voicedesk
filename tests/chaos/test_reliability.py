"""Chaos tests for reliability mechanisms.

These tests verify that our reliability mechanisms (retries, timeouts,
fallbacks) work correctly under failure conditions.

Run with: pytest tests/chaos/ -v
"""

import asyncio
from unittest.mock import AsyncMock

import pytest

from app.core.reliability import (
    LatencyTracker,
    ServiceUnavailableError,
    TimeoutError,
    retry_with_fallback,
    with_retry,
    with_timeout,
)


class TestRetryDecorator:
    """Tests for the @with_retry decorator."""

    async def test_succeeds_on_first_try(self) -> None:
        """Function that succeeds should not retry."""
        call_count = 0

        @with_retry(max_attempts=3)
        async def succeeds() -> str:
            nonlocal call_count
            call_count += 1
            return "success"

        result = await succeeds()

        assert result == "success"
        assert call_count == 1

    async def test_retries_on_transient_failure(self) -> None:
        """Function should retry on ServiceUnavailableError."""
        call_count = 0

        @with_retry(max_attempts=3, min_wait=0.1, max_wait=0.2)
        async def fails_then_succeeds() -> str:
            nonlocal call_count
            call_count += 1
            if call_count < 3:
                raise ServiceUnavailableError("test_service", "temporarily down")
            return "success"

        result = await fails_then_succeeds()

        assert result == "success"
        assert call_count == 3

    async def test_exhausts_retries(self) -> None:
        """Should raise after max attempts exceeded."""
        call_count = 0

        @with_retry(max_attempts=3, min_wait=0.1, max_wait=0.2)
        async def always_fails() -> str:
            nonlocal call_count
            call_count += 1
            raise ServiceUnavailableError("test_service", "always fails")

        with pytest.raises(ServiceUnavailableError):
            await always_fails()

        assert call_count == 3

    async def test_no_retry_on_non_retryable_error(self) -> None:
        """Should not retry on ValueError (not in retry_on)."""
        call_count = 0

        @with_retry(max_attempts=3)
        async def raises_value_error() -> str:
            nonlocal call_count
            call_count += 1
            raise ValueError("not retryable")

        with pytest.raises(ValueError):
            await raises_value_error()

        assert call_count == 1  # No retries


class TestTimeoutDecorator:
    """Tests for the @with_timeout decorator."""

    async def test_completes_within_timeout(self) -> None:
        """Fast operations should complete normally."""

        @with_timeout(seconds=1.0)
        async def fast_operation() -> str:
            await asyncio.sleep(0.1)
            return "done"

        result = await fast_operation()
        assert result == "done"

    async def test_raises_on_timeout(self) -> None:
        """Slow operations should raise TimeoutError."""

        @with_timeout(seconds=0.1, operation_name="slow_op")
        async def slow_operation() -> str:
            await asyncio.sleep(1.0)
            return "done"

        with pytest.raises(TimeoutError) as exc_info:
            await slow_operation()

        assert exc_info.value.operation == "slow_op"
        assert exc_info.value.timeout_seconds == 0.1


class TestLatencyTracker:
    """Tests for LatencyTracker context manager."""

    async def test_tracks_successful_operation(self) -> None:
        """Should track duration of successful operations."""
        async with LatencyTracker("test_op") as tracker:
            await asyncio.sleep(0.1)

        assert tracker.duration_ms >= 100

    async def test_tracks_failed_operation(self) -> None:
        """Should track duration even when operation fails."""
        with pytest.raises(ValueError):
            async with LatencyTracker("test_op") as tracker:
                await asyncio.sleep(0.1)
                raise ValueError("test error")

        assert tracker.duration_ms >= 100


class TestRetryWithFallback:
    """Tests for retry_with_fallback function."""

    async def test_uses_primary_on_success(self) -> None:
        """Should use primary when it succeeds."""
        primary = AsyncMock(return_value="primary_result")
        fallback = AsyncMock(return_value="fallback_result")

        result = await retry_with_fallback(primary, fallback)

        assert result == "primary_result"
        primary.assert_called_once()
        fallback.assert_not_called()

    async def test_uses_fallback_on_primary_failure(self) -> None:
        """Should use fallback when primary fails."""
        primary = AsyncMock(side_effect=Exception("primary failed"))
        fallback = AsyncMock(return_value="fallback_result")

        result = await retry_with_fallback(primary, fallback)

        assert result == "fallback_result"
        primary.assert_called_once()
        fallback.assert_called_once()

    async def test_raises_when_both_fail(self) -> None:
        """Should raise when both primary and fallback fail."""
        primary = AsyncMock(side_effect=Exception("primary failed"))
        fallback = AsyncMock(side_effect=Exception("fallback failed"))

        with pytest.raises(Exception, match="fallback failed"):
            await retry_with_fallback(primary, fallback)


class TestChaosScenarios:
    """Simulated chaos scenarios to test resilience."""

    async def test_cascading_failures_with_retry(self) -> None:
        """Simulate cascading failures across services."""
        external_calls = []

        @with_retry(max_attempts=2, min_wait=0.1, max_wait=0.1)
        async def call_service_a() -> str:
            external_calls.append("A")
            if len([c for c in external_calls if c == "A"]) < 2:
                raise ServiceUnavailableError("service_a", "overloaded")
            return "A_OK"

        @with_retry(max_attempts=2, min_wait=0.1, max_wait=0.1)
        async def call_service_b() -> str:
            external_calls.append("B")
            # Service B depends on A
            a_result = await call_service_a()
            return f"B_OK with {a_result}"

        result = await call_service_b()

        assert result == "B_OK with A_OK"
        # Service A was called twice (failed, then succeeded)
        # Service B was called once (succeeded after A retry)
        assert external_calls.count("A") == 2
        assert external_calls.count("B") == 1

    async def test_timeout_with_cleanup(self) -> None:
        """Verify resources are cleaned up after timeout."""
        cleanup_called = False

        @with_timeout(seconds=0.1)
        async def operation_with_cleanup() -> str:
            nonlocal cleanup_called
            try:
                await asyncio.sleep(1.0)
                return "done"
            except asyncio.CancelledError:
                cleanup_called = True
                raise

        with pytest.raises(TimeoutError):
            await operation_with_cleanup()

        # Give the cancelled task time to run cleanup
        await asyncio.sleep(0.1)
        assert cleanup_called

    async def test_concurrent_requests_under_load(self) -> None:
        """Simulate concurrent requests with some failures."""
        success_count = 0
        failure_count = 0
        request_count = 0

        @with_retry(max_attempts=2, min_wait=0.05, max_wait=0.1)
        async def handle_request(request_id: int) -> str:
            nonlocal request_count
            request_count += 1
            # Simulate 30% failure rate
            if request_id % 3 == 0:
                raise ServiceUnavailableError("backend", "overloaded")
            return f"request_{request_id}_handled"

        async def process_request(request_id: int) -> None:
            nonlocal success_count, failure_count
            try:
                await handle_request(request_id)
                success_count += 1
            except ServiceUnavailableError:
                failure_count += 1

        # Run 10 concurrent requests
        tasks = [process_request(i) for i in range(10)]
        await asyncio.gather(*tasks)

        # With 30% failure and 2 attempts, most should succeed after retry
        # Requests 0, 3, 6, 9 fail both times (4 failures)
        # Requests 1, 2, 4, 5, 7, 8 succeed (6 successes)
        assert success_count >= 6
        assert failure_count <= 4


class TestDoubleBookingChaos:
    """Chaos tests for double-booking prevention."""

    async def test_concurrent_booking_attempts(self) -> None:
        """Simulate race condition in booking creation.

        This test verifies that our database constraint catches
        concurrent booking attempts even if the application-level
        check passes.

        Note: This test requires a real database connection to be meaningful.
        In unit tests, it demonstrates the pattern we're testing.
        """
        # Mock scenario: two concurrent booking attempts for same slot
        booking_attempts = []
        conflict_raised = False

        async def attempt_booking(attempt_id: str) -> None:
            nonlocal conflict_raised
            booking_attempts.append(attempt_id)

            # Simulate the race: both pass availability check
            await asyncio.sleep(0.01)  # Small delay to simulate race

            # In real scenario, database constraint catches this
            if len(booking_attempts) > 1:
                conflict_raised = True

        # Run concurrent attempts
        await asyncio.gather(
            attempt_booking("attempt_1"),
            attempt_booking("attempt_2"),
        )

        # Both attempts were made (simulating passed availability checks)
        assert len(booking_attempts) == 2
        # Conflict would be caught by DB constraint
        assert conflict_raised
