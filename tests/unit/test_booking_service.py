"""Tests for booking service business logic."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    BookingNotFoundError,
    CustomerNotFoundError,
    InvalidTimeSlotError,
    ServiceNotFoundError,
    SlotUnavailableError,
)
from app.models import BookingStatus, Customer, Service, Staff
from app.services.booking_service import BookingService

tz = ZoneInfo("America/Los_Angeles")


class TestBookingCreation:
    """Tests for booking creation."""

    async def test_create_booking_success(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test successful booking creation."""
        service = BookingService(db_session)

        booking = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        assert booking.id is not None
        assert booking.customer_id == sample_customer.id
        assert booking.service_id == sample_service.id
        assert booking.staff_id == sample_staff.id
        assert booking.status == BookingStatus.CONFIRMED
        assert booking.starts_at == future_datetime
        assert booking.ends_at == future_datetime + timedelta(
            minutes=sample_service.duration_minutes
        )

    async def test_create_booking_with_notes(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test booking with notes."""
        service = BookingService(db_session)

        booking = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
            notes="Please call before appointment",
        )

        assert booking.notes == "Please call before appointment"

    async def test_create_booking_invalid_customer(
        self,
        db_session: AsyncSession,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test booking with non-existent customer."""
        service = BookingService(db_session)

        with pytest.raises(CustomerNotFoundError):
            await service.create_booking(
                customer_id="00000000-0000-0000-0000-000000000000",
                service_id=sample_service.id,
                staff_id=sample_staff.id,
                starts_at=future_datetime,
            )

    async def test_create_booking_invalid_service(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test booking with non-existent service."""
        service = BookingService(db_session)

        with pytest.raises(ServiceNotFoundError):
            await service.create_booking(
                customer_id=sample_customer.id,
                service_id="00000000-0000-0000-0000-000000000000",
                staff_id=sample_staff.id,
                starts_at=future_datetime,
            )

    async def test_create_booking_in_past(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
    ) -> None:
        """Test booking in the past is rejected."""
        service = BookingService(db_session)
        past_time = datetime.now(tz) - timedelta(hours=1)

        with pytest.raises(InvalidTimeSlotError) as exc:
            await service.create_booking(
                customer_id=sample_customer.id,
                service_id=sample_service.id,
                staff_id=sample_staff.id,
                starts_at=past_time,
            )

        assert "past" in str(exc.value.detail)


class TestIdempotency:
    """Tests for idempotent booking creation."""

    async def test_idempotent_booking_returns_existing(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that same idempotency key returns existing booking."""
        service = BookingService(db_session)
        idempotency_key = "test-key-123"

        # First booking
        booking1 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
            idempotency_key=idempotency_key,
        )

        # Second booking with same key
        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime + timedelta(hours=1),  # Different time
            idempotency_key=idempotency_key,
        )

        assert booking1.id == booking2.id

    async def test_different_idempotency_keys_create_separate_bookings(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that different keys create different bookings."""
        service = BookingService(db_session)

        booking1 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
            idempotency_key="key-1",
        )

        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime + timedelta(hours=2),
            idempotency_key="key-2",
        )

        assert booking1.id != booking2.id


class TestDoubleBookingPrevention:
    """Tests for double-booking prevention."""

    async def test_overlapping_booking_rejected(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that overlapping bookings are rejected."""
        service = BookingService(db_session)

        # First booking at 10:00
        await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        # Second booking at 10:15 (overlaps with 30-min first booking)
        with pytest.raises(SlotUnavailableError):
            await service.create_booking(
                customer_id=sample_customer.id,
                service_id=sample_service.id,
                staff_id=sample_staff.id,
                starts_at=future_datetime + timedelta(minutes=15),
            )

    async def test_adjacent_booking_allowed(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that adjacent (non-overlapping) bookings are allowed."""
        service = BookingService(db_session)

        # First booking at 10:00 (30 min)
        booking1 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        # Second booking at 10:30 (immediately after first)
        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime + timedelta(minutes=30),
        )

        assert booking1.id != booking2.id

    async def test_different_staff_same_time_allowed(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that same time with different staff is allowed."""
        service = BookingService(db_session)

        # Create second staff member
        staff2 = Staff(
            name="Dr. Second",
            email="dr.second@example.com",
            is_active=True,
            working_hours=sample_staff.working_hours,
        )
        db_session.add(staff2)
        await db_session.flush()

        # First booking with staff1
        booking1 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        # Second booking with staff2 at same time
        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=staff2.id,
            starts_at=future_datetime,
        )

        assert booking1.id != booking2.id
        assert booking1.staff_id != booking2.staff_id


class TestRescheduling:
    """Tests for booking rescheduling."""

    async def test_reschedule_booking_success(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test successful rescheduling."""
        service = BookingService(db_session)

        booking = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        new_time = future_datetime + timedelta(days=1)
        rescheduled = await service.reschedule_booking(
            booking_id=booking.id,
            new_starts_at=new_time,
        )

        assert rescheduled.starts_at == new_time
        assert rescheduled.id == booking.id

    async def test_reschedule_to_conflicting_time(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test rescheduling to a conflicting time is rejected."""
        service = BookingService(db_session)

        # Create two bookings
        await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime + timedelta(hours=2),
        )

        # Try to reschedule booking2 to overlap with booking1
        with pytest.raises(SlotUnavailableError):
            await service.reschedule_booking(
                booking_id=booking2.id,
                new_starts_at=future_datetime + timedelta(minutes=15),
            )

    async def test_reschedule_nonexistent_booking(
        self,
        db_session: AsyncSession,
        future_datetime: datetime,
    ) -> None:
        """Test rescheduling non-existent booking."""
        service = BookingService(db_session)

        with pytest.raises(BookingNotFoundError):
            await service.reschedule_booking(
                booking_id="00000000-0000-0000-0000-000000000000",
                new_starts_at=future_datetime,
            )


class TestCancellation:
    """Tests for booking cancellation."""

    async def test_cancel_booking_success(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test successful cancellation."""
        service = BookingService(db_session)

        booking = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        cancelled = await service.cancel_booking(booking.id, reason="Changed plans")

        assert cancelled.status == BookingStatus.CANCELLED
        assert "Changed plans" in (cancelled.notes or "")

    async def test_cancelled_slot_becomes_available(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that cancelled booking frees the slot."""
        service = BookingService(db_session)

        # Create and cancel booking
        booking1 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )
        await service.cancel_booking(booking1.id)

        # Should be able to book same time
        booking2 = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        assert booking2.id != booking1.id
        assert booking2.status == BookingStatus.CONFIRMED

    async def test_cancel_idempotent(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test that cancelling twice is idempotent."""
        service = BookingService(db_session)

        booking = await service.create_booking(
            customer_id=sample_customer.id,
            service_id=sample_service.id,
            staff_id=sample_staff.id,
            starts_at=future_datetime,
        )

        await service.cancel_booking(booking.id)
        await service.cancel_booking(booking.id)  # Should not raise

        result = await service.get_booking(booking.id)
        assert result.status == BookingStatus.CANCELLED
