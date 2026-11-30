"""Customer service for lookup and management."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomerNotFoundError
from app.core.logging import get_logger
from app.core.masking import mask_phone
from app.models import Customer

logger = get_logger(__name__)


def normalize_phone(phone: str) -> str:
    """Normalize phone number to E.164 format.

    Accepts various input formats and normalizes to E.164 (+<country><number>).
    For ambiguous 10-digit numbers, assumes US (+1).

    Examples:
        "415-555-1234" -> "+14155551234" (US assumed)
        "+44 20 7946 0958" -> "+442079460958" (UK)
        "86 138 0013 8000" -> "+8613800138000" (China)
        "1-415-555-1234" -> "+14155551234" (US explicit)
    """
    # Remove all non-digit characters except leading +
    if phone.startswith("+"):
        digits = "+" + re.sub(r"\D", "", phone[1:])
    else:
        digits = re.sub(r"\D", "", phone)

    # If already starts with +, return as-is (already E.164)
    if digits.startswith("+"):
        return digits

    # Handle country codes embedded in the number
    # US/Canada: 1 + 10 digits
    if len(digits) == 11 and digits.startswith("1"):
        return "+" + digits

    # UK: 44 + 10 digits
    if len(digits) == 12 and digits.startswith("44"):
        return "+" + digits

    # China: 86 + 11 digits
    if len(digits) == 13 and digits.startswith("86"):
        return "+" + digits

    # 10-digit number: assume US
    if len(digits) == 10:
        return "+1" + digits

    # For other formats, just add + prefix
    return "+" + digits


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

        # Try matching without country code if not found
        if not customer and normalized.startswith("+1"):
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
