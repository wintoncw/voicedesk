"""Core application utilities."""

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db, get_db_context
from app.core.exceptions import (
    BookingNotFoundError,
    CustomerNotFoundError,
    HandoffRequestedError,
    IdempotencyConflictError,
    InvalidTimeSlotError,
    ServiceNotFoundError,
    SlotUnavailableError,
    StaffUnavailableError,
    VoiceDeskError,
)
from app.core.logging import get_logger, setup_logging
from app.core.security import ApiKeyDep, verify_api_key, verify_hmac_signature

__all__ = [
    "ApiKeyDep",
    "Base",
    "BookingNotFoundError",
    "CustomerNotFoundError",
    "HandoffRequestedError",
    "IdempotencyConflictError",
    "InvalidTimeSlotError",
    "ServiceNotFoundError",
    "Settings",
    "SlotUnavailableError",
    "StaffUnavailableError",
    "VoiceDeskError",
    "get_db",
    "get_db_context",
    "get_logger",
    "get_settings",
    "setup_logging",
    "verify_api_key",
    "verify_hmac_signature",
]
