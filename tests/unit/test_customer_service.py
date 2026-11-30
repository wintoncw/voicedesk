"""Tests for customer service and lookup."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import CustomerNotFoundError
from app.models import Customer
from app.services.customer_service import CustomerService, normalize_phone


class TestPhoneNormalization:
    """Tests for phone number normalization."""

    def test_normalize_10_digit(self) -> None:
        """Test normalizing 10-digit US number."""
        assert normalize_phone("4155551234") == "+14155551234"

    def test_normalize_with_country_code(self) -> None:
        """Test normalizing 11-digit US number (1 + 10 digits)."""
        # 11 digits starting with 1 is a US number with country code
        assert normalize_phone("14155551234") == "+14155551234"

    def test_normalize_with_plus(self) -> None:
        """Test normalizing number with plus sign."""
        assert normalize_phone("+14155551234") == "+14155551234"

    def test_normalize_with_formatting(self) -> None:
        """Test normalizing formatted number."""
        assert normalize_phone("(415) 555-1234") == "+14155551234"
        assert normalize_phone("415-555-1234") == "+14155551234"
        assert normalize_phone("415.555.1234") == "+14155551234"

    def test_normalize_uk_number(self) -> None:
        """Test normalizing UK phone number."""
        assert normalize_phone("+44 20 7946 0958") == "+442079460958"

    def test_normalize_china_number(self) -> None:
        """Test normalizing China phone number."""
        assert normalize_phone("+86 138 0013 8000") == "+8613800138000"

    def test_normalize_e164_passthrough(self) -> None:
        """Test that E.164 format passes through unchanged."""
        assert normalize_phone("+14155551234") == "+14155551234"
        assert normalize_phone("+442079460958") == "+442079460958"

    def test_normalize_local_with_hk_region(self) -> None:
        """Local HK number with DEFAULT_PHONE_REGION=HK becomes +852…."""
        assert normalize_phone("9123 4567", default_region="HK") == "+85291234567"

    def test_normalize_local_with_gb_region(self) -> None:
        """Local UK mobile with region GB becomes +44…."""
        assert normalize_phone("07700 900123", default_region="GB") == "+447700900123"


class TestCustomerLookup:
    """Tests for customer lookup."""

    async def test_lookup_by_phone(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
    ) -> None:
        """Test looking up customer by phone."""
        service = CustomerService(db_session)

        customer = await service.lookup_by_phone(sample_customer.phone)

        assert customer.id == sample_customer.id
        assert customer.name == sample_customer.name

    async def test_lookup_normalized_phone(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
    ) -> None:
        """Test lookup with unnormalized phone number."""
        service = CustomerService(db_session)

        # sample_customer.phone is +14155551234
        customer = await service.lookup_by_phone("(415) 555-1234")

        assert customer.id == sample_customer.id

    async def test_lookup_not_found(
        self,
        db_session: AsyncSession,
    ) -> None:
        """Test lookup for non-existent customer."""
        service = CustomerService(db_session)

        with pytest.raises(CustomerNotFoundError) as exc:
            await service.lookup_by_phone("+19999999999")

        assert "spoken" in exc.value.detail


class TestCustomerSummary:
    """Tests for customer summary generation."""

    async def test_get_customer_summary(
        self,
        db_session: AsyncSession,
        sample_customer: Customer,
    ) -> None:
        """Test getting customer summary."""
        service = CustomerService(db_session)

        summary = await service.get_customer_summary(sample_customer)

        assert summary["customer_id"] == sample_customer.id
        assert summary["name"] == sample_customer.name
        assert summary["phone"] == sample_customer.phone
        assert "upcoming_bookings" in summary
