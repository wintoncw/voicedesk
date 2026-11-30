"""Tests for booking API endpoints."""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from httpx import AsyncClient

from app.models import Customer, Service, Staff

tz = ZoneInfo("America/Los_Angeles")


class TestAvailabilityEndpoint:
    """Tests for GET /bookings/availability."""

    async def test_get_availability(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test getting availability."""
        response = await async_client.get(
            "/bookings/availability",
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert "slots" in data
        assert "days_checked" in data

    async def test_get_availability_with_params(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test availability with filter params."""
        response = await async_client.get(
            "/bookings/availability",
            params={"days": 3},
            headers=auth_headers,
        )

        assert response.status_code == 200
        assert response.json()["days_checked"] == 3


class TestCreateBookingEndpoint:
    """Tests for POST /bookings."""

    async def test_create_booking(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test creating a booking."""
        response = await async_client.post(
            "/bookings",
            json={
                "customer_id": sample_customer.id,
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": future_datetime.isoformat(),
            },
            headers=auth_headers,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["customer_id"] == sample_customer.id
        assert data["status"] == "confirmed"

    async def test_create_booking_with_idempotency(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test idempotent booking creation."""
        headers = {**auth_headers, "Idempotency-Key": "test-idemp-key"}

        response1 = await async_client.post(
            "/bookings",
            json={
                "customer_id": sample_customer.id,
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": future_datetime.isoformat(),
            },
            headers=headers,
        )

        response2 = await async_client.post(
            "/bookings",
            json={
                "customer_id": sample_customer.id,
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": (future_datetime + timedelta(hours=1)).isoformat(),
            },
            headers=headers,
        )

        assert response1.status_code == 201
        assert response2.status_code == 201
        assert response1.json()["id"] == response2.json()["id"]


class TestRescheduleBookingEndpoint:
    """Tests for PATCH /bookings/{id}."""

    async def test_reschedule_booking(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test rescheduling a booking."""
        # Create booking
        create_response = await async_client.post(
            "/bookings",
            json={
                "customer_id": sample_customer.id,
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": future_datetime.isoformat(),
            },
            headers=auth_headers,
        )
        booking_id = create_response.json()["id"]

        # Reschedule (ownership via caller phone)
        new_time = future_datetime + timedelta(days=1)
        response = await async_client.patch(
            f"/bookings/{booking_id}",
            json={"new_starts_at": new_time.isoformat()},
            headers={**auth_headers, "X-Caller-Phone": sample_customer.phone},
        )

        assert response.status_code == 200
        assert response.json()["starts_at"].startswith(new_time.date().isoformat())


class TestCancelBookingEndpoint:
    """Tests for DELETE /bookings/{id}."""

    async def test_cancel_booking(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Test cancelling a booking."""
        # Create booking
        create_response = await async_client.post(
            "/bookings",
            json={
                "customer_id": sample_customer.id,
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": future_datetime.isoformat(),
            },
            headers=auth_headers,
        )
        booking_id = create_response.json()["id"]

        # Cancel (ownership via caller phone)
        response = await async_client.delete(
            f"/bookings/{booking_id}",
            params={"reason": "Changed plans"},
            headers={**auth_headers, "X-Caller-Phone": sample_customer.phone},
        )

        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"


class TestInvalidUUID:
    """Tests for invalid UUID handling."""

    async def test_get_booking_invalid_uuid(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test that invalid UUID returns 422, not 500."""
        response = await async_client.get(
            "/bookings/not-a-valid-uuid",
            headers=auth_headers,
        )

        assert response.status_code == 422
        data = response.json()
        assert data["detail"]["error"] == "invalid_uuid"
        assert "spoken" in data["detail"]

    async def test_reschedule_invalid_uuid(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        future_datetime: datetime,
    ) -> None:
        """Test that invalid UUID on reschedule returns 422."""
        response = await async_client.patch(
            "/bookings/invalid-uuid-here",
            json={"new_starts_at": future_datetime.isoformat()},
            headers={**auth_headers, "X-Caller-Phone": "+14155551234"},
        )

        assert response.status_code == 422
        assert response.json()["detail"]["error"] == "invalid_uuid"

    async def test_cancel_invalid_uuid(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test that invalid UUID on cancel returns 422."""
        response = await async_client.delete(
            "/bookings/xyz123",
            headers={**auth_headers, "X-Caller-Phone": "+14155551234"},
        )

        assert response.status_code == 422
        assert response.json()["detail"]["error"] == "invalid_uuid"

    async def test_create_booking_invalid_body_uuid(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_service: Service,
        sample_staff: Staff,
        future_datetime: datetime,
    ) -> None:
        """Bad customer_id UUID in body returns 422, not 500."""
        response = await async_client.post(
            "/bookings",
            json={
                "customer_id": "not-a-uuid",
                "service_id": sample_service.id,
                "staff_id": sample_staff.id,
                "starts_at": future_datetime.isoformat(),
            },
            headers=auth_headers,
        )
        assert response.status_code == 422
        assert response.json()["error"] == "validation_error"
