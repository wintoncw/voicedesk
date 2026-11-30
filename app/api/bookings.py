"""Booking API endpoints."""

import uuid
from datetime import datetime
from typing import Annotated, Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Header, HTTPException, Path, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import (
    AvailabilityResponse,
    AvailabilitySlot,
    BookingCreate,
    BookingReschedule,
    BookingResponse,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.security import ApiKeyDep
from app.services.booking_service import BookingService

router = APIRouter(prefix="/bookings", tags=["bookings"])
logger = get_logger(__name__)


def validate_uuid(value: str, field_name: str = "id") -> str:
    """Validate that a string is a valid UUID.

    Args:
        value: The string to validate
        field_name: Name of the field for error message

    Returns:
        The validated UUID string

    Raises:
        HTTPException: 422 if invalid UUID format
    """
    try:
        uuid.UUID(value)
        return value
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail={
                "error": "invalid_uuid",
                "message": f"Invalid UUID format for {field_name}",
                "spoken": f"I couldn't find that {field_name}. Could you please confirm the details?",
            },
        ) from None


def _booking_to_response(booking: Any) -> BookingResponse:
    """Convert a Booking model to response schema."""
    return BookingResponse(
        id=booking.id,
        customer_id=booking.customer_id,
        service_id=booking.service_id,
        staff_id=booking.staff_id,
        starts_at=booking.starts_at,
        ends_at=booking.ends_at,
        status=booking.status.value if hasattr(booking.status, "value") else booking.status,
        notes=booking.notes,
        created_at=booking.created_at,
        customer_name=booking.customer.name if booking.customer else None,
        service_name=booking.service.name if booking.service else None,
        staff_name=booking.staff.name if booking.staff else None,
    )


@router.get("/availability", response_model=AvailabilityResponse)
async def get_availability(
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    service_id: str | None = Query(None, description="Filter by service"),
    staff_id: str | None = Query(None, description="Filter by staff member"),
    date: datetime | None = Query(None, description="Start date (defaults to today)"),
    days: int = Query(7, ge=1, le=14, description="Number of days to check"),
) -> AvailabilityResponse:
    """Get available time slots.

    Returns available booking slots for the specified criteria.
    The voice agent uses this to offer times to callers.
    """
    service = BookingService(db)
    slots = await service.get_availability(
        service_id=service_id,
        staff_id=staff_id,
        date=date,
        days=days,
    )

    return AvailabilityResponse(
        slots=[
            AvailabilitySlot(
                staff_id=s["staff_id"],
                staff_name=s["staff_name"],
                starts_at=datetime.fromisoformat(s["starts_at"]),
                ends_at=datetime.fromisoformat(s["ends_at"]),
                duration_minutes=s["duration_minutes"],
            )
            for s in slots
        ],
        service_id=service_id,
        days_checked=days,
    )


def _derive_idempotency_key(conversation_id: str, staff_id: str, starts_at: datetime) -> str:
    """Derive idempotency key from conversation context.

    This ensures the same booking request in the same conversation
    for the same slot produces the same idempotency key.
    """
    import hashlib

    # Create a deterministic key from the booking context
    key_data = f"{conversation_id}:{staff_id}:{starts_at.isoformat()}"
    return hashlib.sha256(key_data.encode()).hexdigest()[:32]


@router.post("", response_model=BookingResponse, status_code=201)
async def create_booking(
    request: BookingCreate,
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
    conversation_id: Annotated[str | None, Header(alias="X-Conversation-ID")] = None,
) -> BookingResponse:
    """Create a new booking.

    Supports idempotent creation via:
    - Explicit Idempotency-Key header
    - Server-derived key from X-Conversation-ID + staff_id + starts_at

    If a booking with the same key already exists, returns that booking.

    Returns structured errors with spoken text for the voice agent.
    """
    tz = ZoneInfo(settings.business_timezone)

    # Ensure timezone awareness
    starts_at = request.starts_at
    if starts_at.tzinfo is None:
        starts_at = starts_at.replace(tzinfo=tz)

    # Derive idempotency key from conversation context if not provided
    effective_key = idempotency_key
    if not effective_key and conversation_id:
        effective_key = _derive_idempotency_key(conversation_id, request.staff_id, starts_at)
        logger.debug(
            "derived_idempotency_key",
            conversation_id=conversation_id,
            idempotency_key=effective_key,
        )

    service = BookingService(db)
    booking = await service.create_booking(
        customer_id=request.customer_id,
        service_id=request.service_id,
        staff_id=request.staff_id,
        starts_at=starts_at,
        notes=request.notes,
        idempotency_key=effective_key,
    )

    logger.info(
        "booking_created_via_api",
        booking_id=booking.id,
        idempotency_key=effective_key,
    )

    return _booking_to_response(booking)


@router.get("/{booking_id}", response_model=BookingResponse)
async def get_booking(
    booking_id: Annotated[str, Path(description="Booking UUID")],
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
) -> BookingResponse:
    """Get a booking by ID."""
    validate_uuid(booking_id, "booking")
    service = BookingService(db)
    booking = await service.get_booking(booking_id)
    return _booking_to_response(booking)


@router.patch("/{booking_id}", response_model=BookingResponse)
async def reschedule_booking(
    booking_id: Annotated[str, Path(description="Booking UUID")],
    request: BookingReschedule,
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> BookingResponse:
    """Reschedule an existing booking.

    Changes the appointment time and optionally the staff member.
    """
    validate_uuid(booking_id, "booking")
    tz = ZoneInfo(settings.business_timezone)

    new_starts_at = request.new_starts_at
    if new_starts_at.tzinfo is None:
        new_starts_at = new_starts_at.replace(tzinfo=tz)

    service = BookingService(db)
    booking = await service.reschedule_booking(
        booking_id=booking_id,
        new_starts_at=new_starts_at,
        new_staff_id=request.new_staff_id,
    )

    logger.info("booking_rescheduled_via_api", booking_id=booking_id)

    return _booking_to_response(booking)


@router.delete("/{booking_id}", response_model=BookingResponse)
async def cancel_booking(
    booking_id: Annotated[str, Path(description="Booking UUID")],
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
    reason: str | None = Query(None, description="Cancellation reason"),
) -> BookingResponse:
    """Cancel a booking.

    Marks the booking as cancelled. The slot becomes available again.
    """
    validate_uuid(booking_id, "booking")
    service = BookingService(db)
    booking = await service.cancel_booking(booking_id, reason=reason)

    logger.info("booking_cancelled_via_api", booking_id=booking_id, reason=reason)

    return _booking_to_response(booking)
