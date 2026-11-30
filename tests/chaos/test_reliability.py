"""Chaos tests for reliability mechanisms.

These tests verify that our reliability mechanisms (retries, timeouts,
fallbacks) work correctly under failure conditions.

Run with: pytest tests/chaos/ -v
"""

import asyncio
from unittest.mock import AsyncMock

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.reliability import (
    LatencyTracker,
    ServiceUnavailableError,
    TimeoutError,
    retry_with_fallback,
    with_retry,
    with_timeout,
)

logger = get_logger(__name__)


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
    """Chaos tests for double-booking prevention using real database."""

    @pytest.fixture
    async def db_session(self) -> AsyncSession:
        """Create a real database session for chaos testing.

        This test requires a running PostgreSQL database.
        Skip if DATABASE_URL is not configured.
        """
        import os

        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        db_url = os.environ.get("DATABASE_URL")
        if not db_url:
            # Construct from individual vars (like CI does)
            host = os.environ.get("POSTGRES_HOST", "localhost")
            port = os.environ.get("POSTGRES_PORT", "5432")
            user = os.environ.get("POSTGRES_USER", "voicedesk")
            password = os.environ.get("POSTGRES_PASSWORD", "voicedesk")
            dbname = os.environ.get("POSTGRES_DB", "voicedesk_test")
            db_url = f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{dbname}"

        engine = create_async_engine(db_url)
        async_session = sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

        async with async_session() as session:
            yield session

        await engine.dispose()

    @pytest.fixture
    async def test_data(self, db_session: AsyncSession) -> dict[str, str]:
        """Create test data for concurrent booking tests."""
        from datetime import datetime, timedelta
        from uuid import uuid4
        from zoneinfo import ZoneInfo

        from app.models import Customer, Service, Staff

        tz = ZoneInfo("America/Los_Angeles")

        # Create test customer
        customer = Customer(
            id=str(uuid4()),
            name="Test Customer",
            email="test@example.com",
            phone="+15551234567",
        )
        db_session.add(customer)

        # Create test service
        service = Service(
            id=str(uuid4()),
            name="Test Service",
            duration_minutes=30,
            is_active=True,
        )
        db_session.add(service)

        # Create test staff
        staff = Staff(
            id=str(uuid4()),
            name="Test Staff",
            email="staff@example.com",
            is_active=True,
            working_hours={
                "monday": [{"start": "09:00", "end": "17:00"}],
                "tuesday": [{"start": "09:00", "end": "17:00"}],
                "wednesday": [{"start": "09:00", "end": "17:00"}],
                "thursday": [{"start": "09:00", "end": "17:00"}],
                "friday": [{"start": "09:00", "end": "17:00"}],
            },
        )
        db_session.add(staff)

        await db_session.commit()

        # Return IDs and a future start time
        tomorrow = datetime.now(tz).replace(hour=10, minute=0, second=0, microsecond=0)
        tomorrow += timedelta(days=1)

        return {
            "customer_id": customer.id,
            "service_id": service.id,
            "staff_id": staff.id,
            "starts_at": tomorrow.isoformat(),
        }

    async def test_concurrent_booking_attempts(
        self, db_session: AsyncSession, test_data: dict[str, str]
    ) -> None:
        """Test that concurrent booking attempts for the same slot result in
        exactly one success and one clean SlotUnavailableError.

        This test runs two concurrent booking attempts and verifies:
        1. Exactly one booking is created
        2. The other attempt gets a clean 409-equivalent error (SlotUnavailableError)
        3. No 500 errors from deadlocks or uncaught exceptions
        """
        # Get database URL from session
        import os
        from datetime import datetime

        from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
        from sqlalchemy.orm import sessionmaker

        from app.core.exceptions import SlotUnavailableError
        from app.services.booking_service import BookingService

        host = os.environ.get("POSTGRES_HOST", "localhost")
        port = os.environ.get("POSTGRES_PORT", "5432")
        user = os.environ.get("POSTGRES_USER", "voicedesk")
        password = os.environ.get("POSTGRES_PASSWORD", "voicedesk")
        dbname = os.environ.get("POSTGRES_DB", "voicedesk_test")
        db_url = f"postgresql+asyncpg://{user}:{password}@{host}:{port}/{dbname}"

        engine = create_async_engine(db_url)
        async_session_factory = sessionmaker(
            engine, class_=AsyncSession, expire_on_commit=False
        )

        starts_at = datetime.fromisoformat(test_data["starts_at"])
        success_count = 0
        slot_error_count = 0
        other_error_count = 0

        async def attempt_booking(attempt_id: int) -> None:
            nonlocal success_count, slot_error_count, other_error_count

            async with async_session_factory() as session:
                service = BookingService(session)
                try:
                    await service.create_booking(
                        customer_id=test_data["customer_id"],
                        service_id=test_data["service_id"],
                        staff_id=test_data["staff_id"],
                        starts_at=starts_at,
                        notes=f"Concurrent test attempt {attempt_id}",
                    )
                    await session.commit()
                    success_count += 1
                except SlotUnavailableError:
                    slot_error_count += 1
                except Exception as e:
                    # Any other exception is unexpected
                    other_error_count += 1
                    logger.error(
                        "unexpected_error_in_concurrent_booking",
                        attempt=attempt_id,
                        error=str(e),
                        error_type=type(e).__name__,
                    )

        # Run two concurrent booking attempts
        await asyncio.gather(
            attempt_booking(1),
            attempt_booking(2),
        )

        await engine.dispose()

        # Assertions
        assert success_count == 1, f"Expected exactly 1 success, got {success_count}"
        assert slot_error_count == 1, f"Expected exactly 1 slot error, got {slot_error_count}"
        assert other_error_count == 0, f"Expected 0 other errors, got {other_error_count}"

        # Verify only one booking exists
        from sqlalchemy import select

        from app.models import Booking

        result = await db_session.execute(
            select(Booking).where(Booking.staff_id == test_data["staff_id"])
        )
        bookings = list(result.scalars().all())
        assert len(bookings) == 1, f"Expected exactly 1 booking in DB, got {len(bookings)}"
