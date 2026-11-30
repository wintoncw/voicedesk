"""Tests for authentication and security."""

from httpx import AsyncClient


class TestApiKeyAuth:
    """Tests for API key authentication."""

    async def test_missing_api_key(self, async_client: AsyncClient) -> None:
        """Test request without API key is rejected."""
        response = await async_client.get("/bookings/availability")

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "authentication_required"

    async def test_invalid_api_key(self, async_client: AsyncClient) -> None:
        """Test request with wrong API key is rejected."""
        response = await async_client.get(
            "/bookings/availability",
            headers={"X-API-Key": "wrong-key"},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "invalid_api_key"

    async def test_valid_api_key(
        self, async_client: AsyncClient, auth_headers: dict[str, str]
    ) -> None:
        """Test request with valid API key succeeds."""
        response = await async_client.get(
            "/bookings/availability",
            headers=auth_headers,
        )

        assert response.status_code == 200

    async def test_case_sensitive_header_name(self, async_client: AsyncClient) -> None:
        """Test that header name is case-insensitive (HTTP standard)."""
        response = await async_client.get(
            "/bookings/availability",
            headers={"x-api-key": "test-secret-key"},
        )

        assert response.status_code == 200


class TestHealthEndpoint:
    """Tests for health check endpoint (no auth required)."""

    async def test_health_check_no_auth(self, async_client: AsyncClient) -> None:
        """Test health check doesn't require auth."""
        response = await async_client.get("/healthz")

        assert response.status_code == 200
        assert "status" in response.json()
