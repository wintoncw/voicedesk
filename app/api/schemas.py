"""Pydantic schemas for API requests and responses."""

import uuid
from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


def _validate_uuid(value: str) -> str:
    """Validate that a string is a UUID; raise ValueError for pydantic → 422."""
    try:
        uuid.UUID(value)
    except ValueError as exc:
        raise ValueError("must be a valid UUID") from exc
    return value


class AvailabilitySlot(BaseModel):
    """An available time slot."""

    staff_id: str
    staff_name: str
    starts_at: datetime
    ends_at: datetime
    duration_minutes: int


class AvailabilityResponse(BaseModel):
    """Response for availability query."""

    slots: list[AvailabilitySlot]
    service_id: str | None = None
    days_checked: int


class BookingCreate(BaseModel):
    """Request to create a booking."""

    customer_id: str
    service_id: str
    staff_id: str
    starts_at: datetime
    notes: str | None = None

    @field_validator("customer_id", "service_id", "staff_id")
    @classmethod
    def validate_uuid_fields(cls, value: str) -> str:
        return _validate_uuid(value)


class BookingReschedule(BaseModel):
    """Request to reschedule a booking."""

    new_starts_at: datetime
    new_staff_id: str | None = None

    @field_validator("new_staff_id")
    @classmethod
    def validate_optional_staff_uuid(cls, value: str | None) -> str | None:
        if value is None:
            return value
        return _validate_uuid(value)


class BookingResponse(BaseModel):
    """Booking response with related info."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    customer_id: str
    service_id: str
    staff_id: str
    starts_at: datetime
    ends_at: datetime
    status: str
    notes: str | None = None
    created_at: datetime

    customer_name: str | None = None
    service_name: str | None = None
    staff_name: str | None = None


class CustomerCreate(BaseModel):
    """Request to create a new customer."""

    name: str = Field(..., min_length=1, max_length=200)
    phone: str = Field(..., description="Phone number in E.164 format (e.g., +442079460001)")
    email: str | None = Field(None, max_length=200)
    preferred_language: str = Field("en", max_length=10)
    notes: str | None = None


class CustomerLookupResponse(BaseModel):
    """Customer lookup response."""

    customer_id: str
    name: str
    phone: str
    email: str | None = None
    preferred_language: str
    notes: str | None = None
    upcoming_bookings: list[dict[str, Any]]


class CustomerCreateResponse(BaseModel):
    """Response after creating a customer."""

    customer_id: str
    name: str
    phone: str
    email: str | None = None
    preferred_language: str
    message: str = "Customer created successfully"


class HandoffRequest(BaseModel):
    """Request to hand off to human agent."""

    reason: str | None = None
    customer_phone: str | None = None
    conversation_id: str | None = None
    urgency: Annotated[str, Field(pattern=r"^(low|normal|high)$")] = "normal"


class HandoffResponse(BaseModel):
    """Response acknowledging handoff request."""

    status: str = "handoff_initiated"
    message: str = "Transferring to a staff member"
    queue_position: int | None = None


class ErrorResponse(BaseModel):
    """Structured error response for voice agents."""

    error: str
    message: str
    spoken: str | None = None
    details: dict[str, Any] | None = None
