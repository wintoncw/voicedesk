"""Tests for customer API endpoints."""

from httpx import AsyncClient

from app.models import Customer


class TestCreateCustomer:
    """Tests for POST /customers."""

    async def test_create_customer(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test creating a new customer."""
        response = await async_client.post(
            "/customers",
            json={
                "name": "New Customer",
                "phone": "+19876543210",
                "email": "new@example.com",
            },
            headers=auth_headers,
        )

        assert response.status_code == 201
        data = response.json()
        assert data["name"] == "New Customer"
        assert data["phone"] == "+19876543210"

    async def test_create_duplicate_phone_returns_409(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
    ) -> None:
        """Test that duplicate phone number returns 409 Conflict."""
        # Try to create a customer with the same phone as sample_customer
        response = await async_client.post(
            "/customers",
            json={
                "name": "Another Person",
                "phone": sample_customer.phone,
            },
            headers=auth_headers,
        )

        assert response.status_code == 409
        data = response.json()
        # HTTPException from endpoint returns detail wrapper
        assert data["detail"]["error"] == "duplicate_phone"
        assert "spoken" in data["detail"]


class TestLookupCustomer:
    """Tests for GET /customers/lookup."""

    async def test_lookup_existing_customer(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
        sample_customer: Customer,
    ) -> None:
        """Test looking up an existing customer."""
        response = await async_client.get(
            "/customers/lookup",
            params={"phone": sample_customer.phone},
            headers=auth_headers,
        )

        assert response.status_code == 200
        data = response.json()
        assert data["customer_id"] == sample_customer.id
        assert data["name"] == sample_customer.name

    async def test_lookup_nonexistent_customer(
        self,
        async_client: AsyncClient,
        auth_headers: dict[str, str],
    ) -> None:
        """Test looking up a non-existent customer."""
        response = await async_client.get(
            "/customers/lookup",
            params={"phone": "+19999999999"},
            headers=auth_headers,
        )

        assert response.status_code == 404
        data = response.json()
        # VoiceDeskError returns content directly, not wrapped in "detail"
        assert "spoken" in data
