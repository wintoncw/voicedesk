"""Tests for customer service and lookup."""

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import CustomerNotFoundError
from app.models import Customer
from app.services.customer_service import CustomerService, normalize_phone


@pytest.fixture
def gb_region(monkeypatch: pytest.MonkeyPatch) -> None:
    """Pin DEFAULT_PHONE_REGION to GB so results don't depend on .env or CI."""
    monkeypatch.setattr(get_settings(), "default_phone_region", "GB")


class TestPhoneNormalization:
    """Tests for phone number normalization."""

    def test_normalize_local_uk_number(self) -> None:
        """Local UK number (leading 0) with region GB becomes +44…."""
        assert normalize_phone("02079460958", default_region="GB") == "+442079460958"

    def test_normalize_with_country_code(self) -> None:
        """UK number with country code but no plus sign."""
        assert normalize_phone("442079460958", default_region="GB") == "+442079460958"

    def test_normalize_with_plus(self) -> None:
        """Test normalizing number with plus sign."""
        assert normalize_phone("+14155551234") == "+14155551234"

    def test_normalize_with_formatting(self) -> None:
        """Formatted local UK numbers normalize to the same E.164 value."""
        assert normalize_phone("(020) 7946 0958", default_region="GB") == "+442079460958"
        assert normalize_phone("020-7946-0958", default_region="GB") == "+442079460958"
        assert normalize_phone("020.7946.0958", default_region="GB") == "+442079460958"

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
        gb_region: None,
    ) -> None:
        """Lookup with a local UK number finds the customer stored in E.164."""
        uk_customer = Customer(phone="+442079460958", name="UK Customer", preferred_language="en")
        db_session.add(uk_customer)
        await db_session.flush()
        service = CustomerService(db_session)

        customer = await service.lookup_by_phone("(020) 7946 0958")

        assert customer.id == uk_customer.id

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
