"""Customer service for lookup and management."""

from typing import Any

import phonenumbers
from phonenumbers import NumberParseException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import CustomerNotFoundError
from app.core.logging import get_logger
from app.core.masking import mask_phone
from app.models import Customer

logger = get_logger(__name__)


def normalize_phone(phone: str, default_region: str | None = None) -> str:
    """Normalize phone number to E.164 format using phonenumbers.

    Accepts various input formats. Local numbers without a country code
    are interpreted using DEFAULT_PHONE_REGION (or the provided region).

    Examples (DEFAULT_PHONE_REGION=GB):
        "020 7946 0958" -> "+442079460958"
        "07700 900123" -> "+447700900123"
        "+1 415 555 1234" -> "+14155551234"

    Examples (DEFAULT_PHONE_REGION=HK):
        "9123 4567" -> "+85291234567"
    """
    region = default_region or get_settings().default_phone_region

    try:
        parsed = phonenumbers.parse(phone, region)
        if phonenumbers.is_possible_number(parsed):
            return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164)
    except NumberParseException:
        pass

    # Fallback: strip non-digits and add + if missing
    digits = "".join(c for c in phone if c.isdigit() or c == "+")
    if digits.startswith("+"):
        return digits
    return "+" + digits if digits else phone


class CustomerService:
    """Service for customer operations."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def lookup_by_phone(self, phone: str) -> Customer:
        """Look up a customer by phone number.

        Args:
            phone: Phone number (various formats accepted)

        Returns:
            Customer record

        Raises:
            CustomerNotFoundError: If no customer found
        """
        normalized = normalize_phone(phone)

        result = await self.db.execute(select(Customer).where(Customer.phone == normalized))
        customer = result.scalars().first()

        # Try matching without country code if not found (legacy data)
        if not customer and normalized.startswith("+1") and len(normalized) == 12:
            alt_phone = normalized[2:]
            result = await self.db.execute(select(Customer).where(Customer.phone == alt_phone))
            customer = result.scalars().first()

        if not customer:
            logger.info("customer_not_found", phone=mask_phone(normalized))
            raise CustomerNotFoundError(phone)

        logger.info("customer_found", customer_id=customer.id, phone=mask_phone(phone))
        return customer

    async def get_customer_summary(self, customer: Customer) -> dict[str, Any]:
        """Get a summary of customer info suitable for voice agent context."""
        from app.services.booking_service import BookingService

        booking_service = BookingService(self.db)
        upcoming_bookings = await booking_service.get_customer_bookings(
            customer.id, upcoming_only=True
        )

        return {
            "customer_id": customer.id,
            "name": customer.name,
            "phone": customer.phone,
            "email": customer.email,
            "preferred_language": customer.preferred_language,
            "notes": customer.notes,
            "upcoming_bookings": [
                {
                    "booking_id": b.id,
                    "service": b.service.name if b.service else "Unknown",
                    "staff": b.staff.name if b.staff else "Unknown",
                    "starts_at": b.starts_at.isoformat(),
                    "status": b.status,
                }
                for b in upcoming_bookings
            ],
        }

    async def create_customer(
        self,
        phone: str,
        name: str,
        email: str | None = None,
        preferred_language: str = "en",
        notes: str | None = None,
    ) -> Customer:
        """Create a new customer record."""
        normalized_phone = normalize_phone(phone)

        customer = Customer(
            phone=normalized_phone,
            name=name,
            email=email,
            preferred_language=preferred_language,
            notes=notes,
        )

        self.db.add(customer)
        await self.db.flush()

        logger.info("customer_created", customer_id=customer.id, phone=mask_phone(normalized_phone))

        return customer
