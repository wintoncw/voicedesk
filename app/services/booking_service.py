"""Booking service with availability checking and idempotency support."""

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import and_, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    BookingNotFoundError,
    CustomerNotFoundError,
    IdempotencyConflictError,
    InvalidTimeSlotError,
    ServiceNotFoundError,
    SlotUnavailableError,
    StaffUnavailableError,
)
from app.core.logging import get_logger
from app.models import Booking, BookingStatus, Customer, Service, Staff

logger = get_logger(__name__)

# PostgreSQL error codes for booking conflicts
EXCLUSION_VIOLATION = "23P01"  # Exclusion constraint violation
DEADLOCK_DETECTED = "40P01"  # Deadlock during concurrent operations


def _get_pg_error_code(exc: DBAPIError | IntegrityError) -> str | None:
    """Extract PostgreSQL error code from an exception."""
    if exc.orig is not None and hasattr(exc.orig, "sqlstate"):
        return str(exc.orig.sqlstate)
    return None


def _is_exclusion_violation(exc: DBAPIError | IntegrityError) -> bool:
    """Check if exception is an exclusion constraint violation."""
    return _get_pg_error_code(exc) == EXCLUSION_VIOLATION


def _is_deadlock_or_exclusion(exc: DBAPIError) -> bool:
    """Check if exception is a deadlock or exclusion violation."""
    code = _get_pg_error_code(exc)
    return code in (DEADLOCK_DETECTED, EXCLUSION_VIOLATION)


class BookingService:
    """Service for managing bookings with conflict detection."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.settings = get_settings()
        self.tz = ZoneInfo(self.settings.business_timezone)

    async def get_availability(
        self,
        service_id: str | None = None,
        staff_id: str | None = None,
        date: datetime | None = None,
        days: int = 7,
    ) -> list[dict[str, Any]]:
        """Get available time slots for booking.

        Args:
            service_id: Filter by service (optional)
            staff_id: Filter by staff member (optional)
            date: Start date (defaults to today)
            days: Number of days to check (max 14)

        Returns:
            List of available slots with staff and service info
        """
        days = min(days, self.settings.booking_window_days)
        start_date = date or datetime.now(self.tz).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        end_date = start_date + timedelta(days=days)

        # Get active staff
        staff_query = select(Staff).where(Staff.is_active.is_(True))
        if staff_id:
            staff_query = staff_query.where(Staff.id == staff_id)
        staff_result = await self.db.execute(staff_query)
        staff_members = list(staff_result.scalars().all())

        if not staff_members:
            return []

        # Get service duration
        service_duration = self.settings.slot_duration_minutes
        if service_id:
            service = await self.db.get(Service, service_id)
            if service:
                service_duration = service.duration_minutes

        # Get existing bookings in the date range
        bookings_query = select(Booking).where(
            and_(
                Booking.staff_id.in_([s.id for s in staff_members]),
                Booking.starts_at >= start_date,
                Booking.ends_at <= end_date,
                Booking.status != BookingStatus.CANCELLED,
            )
        )
        bookings_result = await self.db.execute(bookings_query)
        existing_bookings = list(bookings_result.scalars().all())

        # Build booking intervals by staff for overlap checking
        # We store (starts_at, ends_at) tuples for proper interval overlap detection
        staff_bookings: dict[str, list[tuple[datetime, datetime]]] = {
            s.id: [] for s in staff_members
        }
        for booking in existing_bookings:
            staff_bookings[booking.staff_id].append((booking.starts_at, booking.ends_at))

        def slot_overlaps(staff_id: str, slot_start: datetime, slot_end: datetime) -> bool:
            """Check if a slot overlaps with any existing booking for this staff."""
            for booked_start, booked_end in staff_bookings[staff_id]:
                # Overlap occurs if: slot_start < booked_end AND slot_end > booked_start
                if slot_start < booked_end and slot_end > booked_start:
                    return True
            return False

        # Generate available slots
        available: list[dict[str, Any]] = []
        current_date = start_date

        while current_date < end_date:
            day_name = current_date.strftime("%A").lower()

            for staff in staff_members:
                working_hours = staff.working_hours or {}
                day_hours = working_hours.get(day_name, [])

                for period in day_hours:
                    start_time = datetime.strptime(period["start"], "%H:%M").time()
                    end_time = datetime.strptime(period["end"], "%H:%M").time()

                    slot = current_date.replace(
                        hour=start_time.hour,
                        minute=start_time.minute,
                        tzinfo=self.tz,
                    )
                    period_end = current_date.replace(
                        hour=end_time.hour,
                        minute=end_time.minute,
                        tzinfo=self.tz,
                    )

                    while slot + timedelta(minutes=service_duration) <= period_end:
                        slot_end = slot + timedelta(minutes=service_duration)
                        # Check both: slot is in future AND doesn't overlap any existing booking
                        if slot > datetime.now(self.tz) and not slot_overlaps(
                            staff.id, slot, slot_end
                        ):
                            available.append(
                                {
                                    "staff_id": staff.id,
                                    "staff_name": staff.name,
                                    "starts_at": slot.isoformat(),
                                    "ends_at": slot_end.isoformat(),
                                    "duration_minutes": service_duration,
                                }
                            )
                        slot += timedelta(minutes=self.settings.slot_duration_minutes)

            current_date += timedelta(days=1)

        return sorted(available, key=lambda x: (x["starts_at"], x["staff_name"]))

    async def check_slot_available(
        self,
        staff_id: str,
        starts_at: datetime,
        ends_at: datetime,
        exclude_booking_id: str | None = None,
    ) -> bool:
        """Check if a time slot is available for a staff member."""
        query = select(Booking).where(
            and_(
                Booking.staff_id == staff_id,
                Booking.status != BookingStatus.CANCELLED,
                or_(
                    and_(Booking.starts_at <= starts_at, Booking.ends_at > starts_at),
                    and_(Booking.starts_at < ends_at, Booking.ends_at >= ends_at),
                    and_(Booking.starts_at >= starts_at, Booking.ends_at <= ends_at),
                ),
            )
        )

        if exclude_booking_id:
            query = query.where(Booking.id != exclude_booking_id)

        result = await self.db.execute(query)
        conflicting = result.scalars().first()
        return conflicting is None

    async def create_booking(
        self,
        customer_id: str,
        service_id: str,
        staff_id: str,
        starts_at: datetime,
        notes: str | None = None,
        idempotency_key: str | None = None,
    ) -> Booking:
        """Create a new booking with conflict detection.

        Args:
            customer_id: Customer UUID
            service_id: Service UUID
            staff_id: Staff member UUID
            starts_at: Appointment start time (timezone-aware)
            notes: Optional booking notes
            idempotency_key: Optional key for idempotent creation

        Returns:
            Created booking

        Raises:
            IdempotencyConflictError: If idempotency key was already used
            SlotUnavailableError: If the time slot is not available
            CustomerNotFoundError: If customer doesn't exist
            ServiceNotFoundError: If service doesn't exist
            StaffUnavailableError: If staff member doesn't exist or is inactive
        """
        # Check idempotency key first
        if idempotency_key:
            existing = await self.db.execute(
                select(Booking).where(Booking.idempotency_key == idempotency_key)
            )
            existing_booking = existing.scalars().first()
            if existing_booking:
                await self.db.refresh(
                    existing_booking, attribute_names=["customer", "service", "staff"]
                )
                logger.info(
                    "idempotent_booking_returned",
                    idempotency_key=idempotency_key,
                    booking_id=existing_booking.id,
                )
                return existing_booking

        # Validate customer
        customer = await self.db.get(Customer, customer_id)
        if not customer:
            raise CustomerNotFoundError(customer_id)

        # Validate service and get duration
        service = await self.db.get(Service, service_id)
        if not service or not service.is_active:
            raise ServiceNotFoundError(service_id)

        # Lock the staff row to serialize concurrent booking attempts
        # This prevents race conditions where multiple requests pass the availability check
        staff_query = select(Staff).where(Staff.id == staff_id).with_for_update()
        staff_result = await self.db.execute(staff_query)
        staff = staff_result.scalar_one_or_none()
        if not staff or not staff.is_active:
            raise StaffUnavailableError(staff_id, "not available")

        # Calculate end time
        ends_at = starts_at + timedelta(minutes=service.duration_minutes)

        # Validate time slot
        if starts_at < datetime.now(self.tz):
            raise InvalidTimeSlotError("cannot book in the past")

        # Check availability (this is a soft check; the DB constraint is the final guard)
        if not await self.check_slot_available(staff_id, starts_at, ends_at):
            raise SlotUnavailableError(starts_at.isoformat(), "already booked")

        # Create booking
        booking = Booking(
            customer_id=customer_id,
            service_id=service_id,
            staff_id=staff_id,
            starts_at=starts_at,
            ends_at=ends_at,
            status=BookingStatus.CONFIRMED,
            notes=notes,
            idempotency_key=idempotency_key,
        )

        self.db.add(booking)

        try:
            await self.db.flush()
            # Eagerly load relationships so response serialization works
            # outside the identity map (avoids MissingGreenlet under uvicorn)
            await self.db.refresh(booking, attribute_names=["customer", "service", "staff"])
        except IntegrityError as e:
            await self.db.rollback()
            error_msg = str(e.orig) if e.orig else str(e)
            if "idempotency_key" in error_msg:
                raise IdempotencyConflictError(idempotency_key or "unknown") from None
            if "bookings_no_overlap" in error_msg or _is_exclusion_violation(e):
                raise SlotUnavailableError(
                    starts_at.isoformat(), "conflicts with another booking"
                ) from None
            raise
        except DBAPIError as e:
            await self.db.rollback()
            if _is_deadlock_or_exclusion(e):
                raise SlotUnavailableError(
                    starts_at.isoformat(), "conflicts with another booking"
                ) from None
            raise

        logger.info(
            "booking_created",
            booking_id=booking.id,
            customer_id=customer_id,
            staff_id=staff_id,
            starts_at=starts_at.isoformat(),
        )

        return booking

    async def reschedule_booking(
        self,
        booking_id: str,
        new_starts_at: datetime,
        new_staff_id: str | None = None,
    ) -> Booking:
        """Reschedule an existing booking.

        Args:
            booking_id: Booking UUID
            new_starts_at: New start time
            new_staff_id: Optional new staff member

        Returns:
            Updated booking

        Raises:
            BookingNotFoundError: If booking doesn't exist
            SlotUnavailableError: If new slot is not available
        """
        booking = await self.db.get(Booking, booking_id)
        if not booking:
            raise BookingNotFoundError(booking_id)

        if booking.status == BookingStatus.CANCELLED:
            raise InvalidTimeSlotError("cannot reschedule cancelled booking")

        staff_id = new_staff_id or booking.staff_id
        staff = await self.db.get(Staff, staff_id)
        if not staff or not staff.is_active:
            raise StaffUnavailableError(staff_id, "not available")

        # Get service duration
        service = await self.db.get(Service, booking.service_id)
        if not service:
            raise ServiceNotFoundError(booking.service_id)

        new_ends_at = new_starts_at + timedelta(minutes=service.duration_minutes)

        # Validate new time
        if new_starts_at < datetime.now(self.tz):
            raise InvalidTimeSlotError("cannot reschedule to the past")

        # Check availability (excluding current booking)
        if not await self.check_slot_available(
            staff_id, new_starts_at, new_ends_at, exclude_booking_id=booking_id
        ):
            raise SlotUnavailableError(new_starts_at.isoformat(), "already booked")

        old_starts_at = booking.starts_at
        booking.starts_at = new_starts_at
        booking.ends_at = new_ends_at
        booking.staff_id = staff_id

        try:
            await self.db.flush()
            await self.db.refresh(booking, attribute_names=["customer", "service", "staff"])
        except IntegrityError as e:
            await self.db.rollback()
            error_msg = str(e.orig) if e.orig else str(e)
            if "bookings_no_overlap" in error_msg or _is_exclusion_violation(e):
                raise SlotUnavailableError(
                    new_starts_at.isoformat(), "conflicts with another booking"
                ) from None
            raise
        except DBAPIError as e:
            await self.db.rollback()
            if _is_deadlock_or_exclusion(e):
                raise SlotUnavailableError(
                    new_starts_at.isoformat(), "conflicts with another booking"
                ) from None
            raise

        logger.info(
            "booking_rescheduled",
            booking_id=booking_id,
            old_starts_at=old_starts_at.isoformat(),
            new_starts_at=new_starts_at.isoformat(),
        )

        return booking

    async def cancel_booking(self, booking_id: str, reason: str | None = None) -> Booking:
        """Cancel a booking.

        Args:
            booking_id: Booking UUID
            reason: Optional cancellation reason

        Returns:
            Cancelled booking

        Raises:
            BookingNotFoundError: If booking doesn't exist
        """
        booking = await self.db.get(Booking, booking_id)
        if not booking:
            raise BookingNotFoundError(booking_id)

        if booking.status == BookingStatus.CANCELLED:
            await self.db.refresh(booking, attribute_names=["customer", "service", "staff"])
            return booking

        booking.status = BookingStatus.CANCELLED
        if reason:
            booking.notes = f"{booking.notes or ''}\nCancelled: {reason}".strip()

        await self.db.flush()
        await self.db.refresh(booking, attribute_names=["customer", "service", "staff"])

        logger.info("booking_cancelled", booking_id=booking_id, reason=reason)

        return booking

    async def get_booking(self, booking_id: str) -> Booking:
        """Get a booking by ID."""
        booking = await self.db.get(Booking, booking_id)
        if not booking:
            raise BookingNotFoundError(booking_id)
        await self.db.refresh(booking, attribute_names=["customer", "service", "staff"])
        return booking

    async def get_customer_bookings(
        self,
        customer_id: str,
        upcoming_only: bool = True,
    ) -> list[Booking]:
        """Get bookings for a customer."""
        query = select(Booking).where(Booking.customer_id == customer_id)

        if upcoming_only:
            query = query.where(
                and_(
                    Booking.starts_at >= datetime.now(self.tz),
                    Booking.status.not_in([BookingStatus.CANCELLED, BookingStatus.COMPLETED]),
                )
            )

        query = query.order_by(Booking.starts_at)
        result = await self.db.execute(query)
        bookings = list(result.scalars().all())
        for booking in bookings:
            await self.db.refresh(booking, attribute_names=["service", "staff"])
        return bookings
