"""Integration tests using real per-request DB sessions.

These catch bugs that unit tests miss when fixtures share one session
(e.g. MissingGreenlet on relationship access after flush).
"""

from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.main import app
from app.models import Service, Staff


@pytest_asyncio.fixture
async def real_session_client(
    async_engine: Any,
    settings: Settings,
) -> AsyncGenerator[tuple[AsyncClient, async_sessionmaker[AsyncSession]], None]:
    """Client where each request gets its own DB session (like uvicorn)."""
    session_maker = async_sessionmaker(
        async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async def override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with session_maker() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    def override_get_settings() -> Settings:
        return settings

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as client:
        yield client, session_maker

    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def seeded_service_staff(
    real_session_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
) -> dict[str, str]:
    """Seed service and staff in a committed session, return their IDs."""
    _, session_maker = real_session_client
    async with session_maker() as session:
        service = Service(
            name="Integration Consultation",
            description="Integration test service",
            duration_minutes=30,
            price=100.00,
            is_active=True,
        )
        staff = Staff(
            name="Dr. Integration",
            email="dr.integration@example.com",
            is_active=True,
            working_hours={
                "monday": [{"start": "09:00", "end": "17:00"}],
                "tuesday": [{"start": "09:00", "end": "17:00"}],
                "wednesday": [{"start": "09:00", "end": "17:00"}],
                "thursday": [{"start": "09:00", "end": "17:00"}],
                "friday": [{"start": "09:00", "end": "17:00"}],
                "saturday": [{"start": "09:00", "end": "17:00"}],
                "sunday": [{"start": "09:00", "end": "17:00"}],
            },
        )
        session.add(service)
        session.add(staff)
        await session.commit()
        return {"service_id": service.id, "staff_id": staff.id}


class TestNewCallerBookingFlow:
    """New caller → create_customer → create_booking with real sessions."""

    async def test_new_customer_first_booking(
        self,
        real_session_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
        seeded_service_staff: dict[str, str],
        auth_headers: dict[str, str],
    ) -> None:
        """First booking for a brand-new customer must return 201 (not 500).

        This reproduces N2: MissingGreenlet when relationships aren't loaded
        after flush under a fresh per-request session.
        """
        client, _ = real_session_client
        tz = ZoneInfo("America/Los_Angeles")
        starts_at = (datetime.now(tz) + timedelta(days=2)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )

        # Step 1: create a new customer (no prior bookings)
        create_resp = await client.post(
            "/customers",
            json={
                "name": "Brand New Caller",
                "phone": "+14155559876",
                "email": "newcaller@example.com",
            },
            headers=auth_headers,
        )
        assert create_resp.status_code == 201, create_resp.text
        customer_id = create_resp.json()["customer_id"]

        # Step 2: create their first booking — this is the N2 path
        booking_resp = await client.post(
            "/bookings",
            json={
                "customer_id": customer_id,
                "service_id": seeded_service_staff["service_id"],
                "staff_id": seeded_service_staff["staff_id"],
                "starts_at": starts_at.isoformat(),
            },
            headers=auth_headers,
        )

        assert booking_resp.status_code == 201, booking_resp.text
        data = booking_resp.json()
        assert data["customer_id"] == customer_id
        assert data["status"] == "confirmed"
        assert data["customer_name"] == "Brand New Caller"
        assert data["service_name"] == "Integration Consultation"
        assert data["staff_name"] == "Dr. Integration"

    async def test_body_invalid_uuid_returns_422(
        self,
        real_session_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
        seeded_service_staff: dict[str, str],
        auth_headers: dict[str, str],
    ) -> None:
        """Bad UUID in booking body must be 422, not 500."""
        client, _ = real_session_client
        tz = ZoneInfo("America/Los_Angeles")
        starts_at = (datetime.now(tz) + timedelta(days=2)).replace(
            hour=11, minute=0, second=0, microsecond=0
        )

        response = await client.post(
            "/bookings",
            json={
                "customer_id": "not-a-uuid",
                "service_id": seeded_service_staff["service_id"],
                "staff_id": seeded_service_staff["staff_id"],
                "starts_at": starts_at.isoformat(),
            },
            headers=auth_headers,
        )

        assert response.status_code == 422


class TestBookingOwnership:
    """Ownership checks on cancel and reschedule."""

    async def test_cancel_requires_matching_caller_phone(
        self,
        real_session_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
        seeded_service_staff: dict[str, str],
        auth_headers: dict[str, str],
    ) -> None:
        """Cancel without matching X-Caller-Phone is forbidden."""
        client, _ = real_session_client
        tz = ZoneInfo("America/Los_Angeles")
        starts_at = (datetime.now(tz) + timedelta(days=3)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )

        create_resp = await client.post(
            "/customers",
            json={"name": "Owner", "phone": "+14155551111"},
            headers=auth_headers,
        )
        customer_id = create_resp.json()["customer_id"]

        booking_resp = await client.post(
            "/bookings",
            json={
                "customer_id": customer_id,
                "service_id": seeded_service_staff["service_id"],
                "staff_id": seeded_service_staff["staff_id"],
                "starts_at": starts_at.isoformat(),
            },
            headers=auth_headers,
        )
        assert booking_resp.status_code == 201, booking_resp.text
        booking_id = booking_resp.json()["id"]

        # Wrong phone → 403
        wrong = await client.delete(
            f"/bookings/{booking_id}",
            headers={**auth_headers, "X-Caller-Phone": "+14155559999"},
        )
        assert wrong.status_code == 403

        # Matching phone → 200
        ok = await client.delete(
            f"/bookings/{booking_id}",
            headers={**auth_headers, "X-Caller-Phone": "+14155551111"},
        )
        assert ok.status_code == 200
        assert ok.json()["status"] == "cancelled"

    async def test_reschedule_requires_matching_caller_phone(
        self,
        real_session_client: tuple[AsyncClient, async_sessionmaker[AsyncSession]],
        seeded_service_staff: dict[str, str],
        auth_headers: dict[str, str],
    ) -> None:
        """Reschedule without matching X-Caller-Phone is forbidden."""
        client, _ = real_session_client
        tz = ZoneInfo("America/Los_Angeles")
        starts_at = (datetime.now(tz) + timedelta(days=4)).replace(
            hour=10, minute=0, second=0, microsecond=0
        )
        new_time = starts_at + timedelta(hours=2)

        create_resp = await client.post(
            "/customers",
            json={"name": "Reschedule Owner", "phone": "+14155552222"},
            headers=auth_headers,
        )
        customer_id = create_resp.json()["customer_id"]

        booking_resp = await client.post(
            "/bookings",
            json={
                "customer_id": customer_id,
                "service_id": seeded_service_staff["service_id"],
                "staff_id": seeded_service_staff["staff_id"],
                "starts_at": starts_at.isoformat(),
            },
            headers=auth_headers,
        )
        assert booking_resp.status_code == 201, booking_resp.text
        booking_id = booking_resp.json()["id"]

        denied = await client.patch(
            f"/bookings/{booking_id}",
            json={"new_starts_at": new_time.isoformat()},
            headers={**auth_headers, "X-Caller-Phone": "+14155550000"},
        )
        assert denied.status_code == 403

        allowed = await client.patch(
            f"/bookings/{booking_id}",
            json={"new_starts_at": new_time.isoformat()},
            headers={**auth_headers, "X-Caller-Phone": "+14155552222"},
        )
        assert allowed.status_code == 200
