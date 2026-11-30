"""Tests for webhook signature verification."""

import json

from httpx import AsyncClient

from app.core.security import compute_hmac_signature, verify_hmac_signature


class TestHmacSignature:
    """Tests for HMAC signature utilities."""

    def test_compute_signature(self) -> None:
        """Test computing HMAC signature."""
        payload = b'{"test": "data"}'
        secret = "test-secret"

        signature = compute_hmac_signature(payload, secret)

        # Verify it's a valid hex string
        assert len(signature) == 64
        int(signature, 16)  # Should not raise

    def test_verify_valid_signature(self) -> None:
        """Test verifying a valid signature."""
        payload = b'{"test": "data"}'
        secret = "test-secret"

        signature = compute_hmac_signature(payload, secret)
        assert verify_hmac_signature(payload, signature, secret)

    def test_verify_invalid_signature(self) -> None:
        """Test rejecting an invalid signature."""
        payload = b'{"test": "data"}'
        secret = "test-secret"

        assert not verify_hmac_signature(payload, "invalid-signature", secret)

    def test_verify_wrong_payload(self) -> None:
        """Test rejecting signature for different payload."""
        payload1 = b'{"test": "data1"}'
        payload2 = b'{"test": "data2"}'
        secret = "test-secret"

        signature = compute_hmac_signature(payload1, secret)
        assert not verify_hmac_signature(payload2, signature, secret)

    def test_verify_wrong_secret(self) -> None:
        """Test rejecting signature with wrong secret."""
        payload = b'{"test": "data"}'

        signature = compute_hmac_signature(payload, "secret1")
        assert not verify_hmac_signature(payload, signature, "secret2")


class TestWebhookEndpoint:
    """Tests for the webhook endpoint."""

    async def test_missing_signature(self, async_client: AsyncClient) -> None:
        """Test webhook without signature is rejected."""
        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            json={"conversation_id": "test-123"},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "missing_signature"

    async def test_invalid_signature(self, async_client: AsyncClient) -> None:
        """Test webhook with invalid signature is rejected."""
        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            json={"conversation_id": "test-123"},
            headers={"elevenlabs-signature": "invalid-signature"},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "invalid_signature"

    async def test_valid_signature(self, async_client: AsyncClient) -> None:
        """Test webhook with valid signature is accepted."""
        # Send proper ElevenLabs post-call webhook format
        # Format: {"type": "<event_type>", "data": {...}}
        payload = {
            "type": "post_call_transcription",
            "data": {
                "conversation_id": "test-valid-sig-123",
                "metadata": {},
                "transcript": [],
            },
        }
        payload_bytes = json.dumps(payload).encode()
        signature = compute_hmac_signature(payload_bytes, "test-webhook-secret")

        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=payload_bytes,
            headers={
                "elevenlabs-signature": signature,
                "Content-Type": "application/json",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] in ["processed", "already_processed"]

    async def test_idempotent_webhook_processing(self, async_client: AsyncClient) -> None:
        """Test that same webhook is processed only once."""
        # Send proper ElevenLabs post-call webhook format
        # Format: {"type": "<event_type>", "data": {...}}
        payload = {
            "type": "post_call_transcription",
            "data": {
                "conversation_id": "idempotent-test-456",
                "metadata": {},
                "transcript": [],
            },
        }
        payload_bytes = json.dumps(payload).encode()
        signature = compute_hmac_signature(payload_bytes, "test-webhook-secret")
        headers = {
            "elevenlabs-signature": signature,
            "Content-Type": "application/json",
        }

        # First request
        response1 = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=payload_bytes,
            headers=headers,
        )
        assert response1.status_code == 200
        assert response1.json()["status"] == "processed"

        # Second request with same conversation_id
        response2 = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=payload_bytes,
            headers=headers,
        )
        assert response2.status_code == 200
        assert response2.json()["status"] == "already_processed"
