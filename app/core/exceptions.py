"""Structured exceptions for voice agent responses.

These exceptions produce JSON errors that the voice agent can interpret
and speak naturally to the caller.
"""

from typing import Any

from fastapi import HTTPException, status


class VoiceDeskError(HTTPException):
    """Base exception with structured detail for voice agents."""

    def __init__(
        self,
        status_code: int,
        error: str,
        message: str,
        spoken: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Initialize with structured error detail.

        Args:
            status_code: HTTP status code
            error: Machine-readable error code (e.g., "slot_unavailable")
            message: Human-readable message for logs/debugging
            spoken: Text the agent should speak to the caller (optional)
            details: Additional structured data (optional)
        """
        detail: dict[str, Any] = {
            "error": error,
            "message": message,
        }
        if spoken:
            detail["spoken"] = spoken
        if details:
            detail["details"] = details

        super().__init__(status_code=status_code, detail=detail)


class SlotUnavailableError(VoiceDeskError):
    """The requested time slot is not available."""

    def __init__(self, slot_time: str, reason: str = "already booked") -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            error="slot_unavailable",
            message=f"Time slot {slot_time} is {reason}",
            spoken=f"I'm sorry, that time slot is {reason}. Would you like me to suggest some available times?",
            details={"requested_time": slot_time, "reason": reason},
        )


class BookingNotFoundError(VoiceDeskError):
    """The requested booking does not exist."""

    def __init__(self, booking_id: str) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error="booking_not_found",
            message=f"Booking {booking_id} not found",
            spoken="I couldn't find that appointment. Could you confirm the booking details?",
            details={"booking_id": booking_id},
        )


class CustomerNotFoundError(VoiceDeskError):
    """Customer not found by phone number."""

    def __init__(self, phone: str) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error="customer_not_found",
            message=f"No customer found with phone {phone}",
            spoken="I don't have your information on file. Would you like to register as a new customer?",
            details={"phone": phone},
        )


class InvalidTimeSlotError(VoiceDeskError):
    """The requested time slot is invalid."""

    def __init__(self, reason: str) -> None:
        super().__init__(
            status_code=status.HTTP_400_BAD_REQUEST,
            error="invalid_time_slot",
            message=f"Invalid time slot: {reason}",
            spoken=f"I can't book that time because {reason}. Would you like a different time?",
            details={"reason": reason},
        )


class StaffUnavailableError(VoiceDeskError):
    """The requested staff member is not available."""

    def __init__(self, staff_name: str, reason: str = "not working at that time") -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            error="staff_unavailable",
            message=f"Staff member {staff_name} is {reason}",
            spoken=f"I'm sorry, {staff_name} is {reason}. Would you like to see another provider, or choose a different time?",
            details={"staff_name": staff_name, "reason": reason},
        )


class ServiceNotFoundError(VoiceDeskError):
    """The requested service does not exist."""

    def __init__(self, service: str) -> None:
        super().__init__(
            status_code=status.HTTP_404_NOT_FOUND,
            error="service_not_found",
            message=f"Service '{service}' not found",
            spoken="I'm not familiar with that service. Would you like me to list our available services?",
            details={"service": service},
        )


class IdempotencyConflictError(VoiceDeskError):
    """A request with this idempotency key was already processed."""

    def __init__(self, idempotency_key: str) -> None:
        super().__init__(
            status_code=status.HTTP_409_CONFLICT,
            error="idempotency_conflict",
            message=f"Request with key {idempotency_key} already processed",
            spoken="It looks like this booking was already made. Let me confirm the details for you.",
            details={"idempotency_key": idempotency_key},
        )


class HandoffRequestedError(VoiceDeskError):
    """Customer requested transfer to human agent."""

    def __init__(self, reason: str | None = None) -> None:
        super().__init__(
            status_code=status.HTTP_202_ACCEPTED,
            error="handoff_requested",
            message="Customer requested human handoff",
            spoken="I'll transfer you to one of our staff members now. Please hold.",
            details={"reason": reason} if reason else None,
        )
