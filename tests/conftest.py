"""Pytest configuration and fixtures."""

import asyncio
from collections.abc import AsyncGenerator, Generator
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import Settings, get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Customer, Service, Staff


def get_test_settings() -> Settings:
    """Get settings configured for testing."""
    return Settings(
        postgres_host="localhost",
        postgres_port=5432,
        postgres_user="voicedesk",
        postgres_password="voicedesk",
        postgres_db="voicedesk_test",
        api_secret_key="test-secret-key",
        elevenlabs_webhook_secret="test-webhook-secret",
        app_env="development",
        debug=True,
    )


@pytest.fixture(scope="session")
def event_loop() -> Generator[asyncio.AbstractEventLoop, None, None]:
    """Create event loop for async tests."""
    loop = asyncio.new_event_loop()
    yield loop
    loop.close()


@pytest.fixture
def settings() -> Settings:
    """Test settings fixture."""
    return get_test_settings()


@pytest.fixture
async def async_engine(settings: Settings) -> AsyncGenerator[Any, None]:
    """Create async database engine for tests."""
    engine = create_async_engine(
        settings.database_url,
        echo=False,
        poolclass=StaticPool,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest.fixture
async def db_session(async_engine: Any) -> AsyncGenerator[AsyncSession, None]:
    """Create database session for tests."""
    async_session_maker = sessionmaker(
        async_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    async with async_session_maker() as session, session.begin():
        yield session
        await session.rollback()


@pytest.fixture
def override_get_db(db_session: AsyncSession) -> Any:
    """Override the get_db dependency."""

    async def _override() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    return _override


@pytest.fixture
def override_get_settings(settings: Settings) -> Any:
    """Override the get_settings dependency."""

    def _override() -> Settings:
        return settings

    return _override


@pytest.fixture
def client(
    override_get_db: Any,
    override_get_settings: Any,
) -> Generator[TestClient, None, None]:
    """Create test client with overridden dependencies."""
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


@pytest.fixture
async def async_client(
    override_get_db: Any,
    override_get_settings: Any,
) -> AsyncGenerator[AsyncClient, None]:
    """Create async test client."""
    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_settings] = override_get_settings

    async with AsyncClient(
        transport=ASGITransport(app=app),  # type: ignore[arg-type]
        base_url="http://test",
    ) as ac:
        yield ac

    app.dependency_overrides.clear()


@pytest.fixture
def api_key() -> str:
    """Test API key."""
    return "test-secret-key"


@pytest.fixture
def auth_headers(api_key: str) -> dict[str, str]:
    """Headers with API key authentication."""
    return {"X-API-Key": api_key}


@pytest.fixture
async def sample_customer(db_session: AsyncSession) -> Customer:
    """Create a sample customer."""
    customer = Customer(
        phone="+14155551234",
        name="Test Customer",
        email="test@example.com",
        preferred_language="en",
    )
    db_session.add(customer)
    await db_session.flush()
    return customer


@pytest.fixture
async def sample_service(db_session: AsyncSession) -> Service:
    """Create a sample service."""
    service = Service(
        name="Test Consultation",
        description="A test service",
        duration_minutes=30,
        price=100.00,
        is_active=True,
    )
    db_session.add(service)
    await db_session.flush()
    return service


@pytest.fixture
async def sample_staff(db_session: AsyncSession) -> Staff:
    """Create a sample staff member."""
    ZoneInfo("America/Los_Angeles")
    staff = Staff(
        name="Dr. Test",
        email="dr.test@example.com",
        is_active=True,
        working_hours={
            "monday": [{"start": "09:00", "end": "17:00"}],
            "tuesday": [{"start": "09:00", "end": "17:00"}],
            "wednesday": [{"start": "09:00", "end": "17:00"}],
            "thursday": [{"start": "09:00", "end": "17:00"}],
            "friday": [{"start": "09:00", "end": "17:00"}],
        },
    )
    db_session.add(staff)
    await db_session.flush()
    return staff


@pytest.fixture
def future_datetime() -> datetime:
    """Get a datetime in the future (tomorrow 10am)."""
    tz = ZoneInfo("America/Los_Angeles")
    tomorrow = datetime.now(tz) + timedelta(days=1)
    return tomorrow.replace(hour=10, minute=0, second=0, microsecond=0)
