"""Tests for authentication and security."""

from fastapi.testclient import TestClient


class TestApiKeyAuth:
    """Tests for API key authentication."""

    def test_missing_api_key(self, client: TestClient) -> None:
        """Test request without API key is rejected."""
        response = client.get("/bookings/availability")

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "authentication_required"

    def test_invalid_api_key(self, client: TestClient) -> None:
        """Test request with wrong API key is rejected."""
        response = client.get(
            "/bookings/availability",
            headers={"X-API-Key": "wrong-key"},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "invalid_api_key"

    def test_valid_api_key(self, client: TestClient, auth_headers: dict[str, str]) -> None:
        """Test request with valid API key succeeds."""
        response = client.get(
            "/bookings/availability",
            headers=auth_headers,
        )

        assert response.status_code == 200

    def test_case_sensitive_header_name(self, client: TestClient) -> None:
        """Test that header name is case-insensitive (HTTP standard)."""
        response = client.get(
            "/bookings/availability",
            headers={"x-api-key": "test-secret-key"},
        )

        assert response.status_code == 200


class TestHealthEndpoint:
    """Tests for health check endpoint (no auth required)."""

    def test_health_check_no_auth(self, client: TestClient) -> None:
        """Test health check doesn't require auth."""
        response = client.get("/healthz")

        assert response.status_code == 200
        assert "status" in response.json()
