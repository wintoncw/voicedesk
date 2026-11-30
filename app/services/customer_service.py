"""Customer service for lookup and management."""

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomerNotFoundError
from app.core.logging import get_logger
from app.models import Customer

logger = get_logger(__name__)


def normalize_phone(phone: str) -> str:
    """Normalize phone number to E.164-ish format.

    Removes all non-digit characters and ensures consistent format.
    """
    digits = re.sub(r"\D", "", phone)

    if len(digits) == 10:
        digits = "1" + digits

    return "+" + digits if not digits.startswith("+") else digits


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
            logger.info("customer_not_found", phone=phone, normalized=normalized)
            raise CustomerNotFoundError(phone)

        logger.info("customer_found", customer_id=customer.id, phone=phone)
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

        logger.info("customer_created", customer_id=customer.id, phone=normalized_phone)

        return customer
