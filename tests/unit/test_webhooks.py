"""Tests for webhook signature verification.

Tests the ElevenLabs webhook signature format:
- Header: elevenlabs-signature: t=<unix_timestamp>,v0=<hmac_sha256_hex>
- HMAC is computed over: "{timestamp}.{body}"
- Timestamp must be within 30 minutes (replay protection)
"""

import json
import time

import pytest
from httpx import AsyncClient

from app.core.security import (
    compute_elevenlabs_signature,
    compute_hmac_signature,
    verify_elevenlabs_signature,
    verify_hmac_signature,
)


def make_elevenlabs_signature(body: str, secret: str, timestamp: int | None = None) -> str:
    """Create a valid ElevenLabs webhook signature header.

    Args:
        body: The request body as a string
        secret: The webhook signing secret
        timestamp: Unix timestamp (defaults to current time)

    Returns:
        Signature header value in format "t=<timestamp>,v0=<hmac>"
    """
    if timestamp is None:
        timestamp = int(time.time())
    sig = compute_elevenlabs_signature(str(timestamp), body, secret)
    return f"t={timestamp},{sig}"


class TestHmacSignature:
    """Tests for basic HMAC signature utilities."""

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


class TestElevenLabsSignature:
    """Tests for ElevenLabs-specific signature verification."""

    def test_compute_elevenlabs_signature(self) -> None:
        """Test computing ElevenLabs format signature."""
        body = '{"test": "data"}'
        secret = "test-secret"
        timestamp = "1234567890"

        sig = compute_elevenlabs_signature(timestamp, body, secret)

        assert sig.startswith("v0=")
        assert len(sig) == 3 + 64  # "v0=" + 64 hex chars

    def test_verify_valid_elevenlabs_signature(self) -> None:
        """Test verifying a valid ElevenLabs signature."""
        body = '{"test": "data"}'
        secret = "test-secret"
        timestamp = str(int(time.time()))

        sig = compute_elevenlabs_signature(timestamp, body, secret)
        sig_header = f"t={timestamp},{sig}"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert is_valid, f"Should be valid: {error}"
        assert error == ""

    def test_reject_missing_timestamp(self) -> None:
        """Test rejecting signature without timestamp."""
        body = '{"test": "data"}'
        secret = "test-secret"
        sig_header = "v0=abc123"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert not is_valid
        assert "timestamp" in error.lower()

    def test_reject_missing_signature(self) -> None:
        """Test rejecting header without v0 signature."""
        body = '{"test": "data"}'
        secret = "test-secret"
        sig_header = f"t={int(time.time())}"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert not is_valid
        assert "v0" in error.lower()

    def test_reject_old_timestamp(self) -> None:
        """Test rejecting signature with timestamp older than 30 minutes (replay protection)."""
        body = '{"test": "data"}'
        secret = "test-secret"
        # Timestamp from 31 minutes ago
        old_timestamp = int(time.time()) - (31 * 60)

        sig = compute_elevenlabs_signature(str(old_timestamp), body, secret)
        sig_header = f"t={old_timestamp},{sig}"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert not is_valid
        assert "tolerance" in error.lower() or "replay" in error.lower()

    def test_accept_recent_timestamp(self) -> None:
        """Test accepting signature with timestamp within tolerance."""
        body = '{"test": "data"}'
        secret = "test-secret"
        # Timestamp from 29 minutes ago (within 30 min tolerance)
        recent_timestamp = int(time.time()) - (29 * 60)

        sig = compute_elevenlabs_signature(str(recent_timestamp), body, secret)
        sig_header = f"t={recent_timestamp},{sig}"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert is_valid, f"Should accept recent timestamp: {error}"

    def test_reject_wrong_signature(self) -> None:
        """Test rejecting signature that doesn't match body."""
        body = '{"test": "data"}'
        secret = "test-secret"
        timestamp = str(int(time.time()))

        # Sign a different body
        sig = compute_elevenlabs_signature(timestamp, '{"different": "body"}', secret)
        sig_header = f"t={timestamp},{sig}"

        is_valid, error = verify_elevenlabs_signature(body, sig_header, secret)
        assert not is_valid
        assert "match" in error.lower()

    def test_reject_wrong_secret(self) -> None:
        """Test rejecting signature made with different secret."""
        body = '{"test": "data"}'
        timestamp = str(int(time.time()))

        sig = compute_elevenlabs_signature(timestamp, body, "secret1")
        sig_header = f"t={timestamp},{sig}"

        is_valid, _error = verify_elevenlabs_signature(body, sig_header, "secret2")
        assert not is_valid


class TestWebhookEndpoint:
    """Tests for the webhook endpoint using real ElevenLabs signature format."""

    async def test_missing_signature(self, async_client: AsyncClient) -> None:
        """Test webhook without signature is rejected."""
        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            json={"type": "post_call_transcription", "data": {"conversation_id": "test-123"}},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "missing_signature"

    async def test_invalid_signature_format(self, async_client: AsyncClient) -> None:
        """Test webhook with malformed signature is rejected."""
        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            json={"type": "post_call_transcription", "data": {"conversation_id": "test-123"}},
            headers={"elevenlabs-signature": "invalid-not-elevenlabs-format"},
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "invalid_signature"

    async def test_invalid_signature_wrong_secret(self, async_client: AsyncClient) -> None:
        """Test webhook signed with wrong secret is rejected."""
        payload = {
            "type": "post_call_transcription",
            "data": {"conversation_id": "test-123", "metadata": {}, "transcript": []},
        }
        body = json.dumps(payload)
        # Sign with wrong secret
        sig_header = make_elevenlabs_signature(body, "wrong-secret")

        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers={
                "elevenlabs-signature": sig_header,
                "Content-Type": "application/json",
            },
        )

        assert response.status_code == 401
        assert response.json()["detail"]["error"] == "invalid_signature"

    async def test_reject_replay_attack(self, async_client: AsyncClient) -> None:
        """Test webhook with old timestamp is rejected (replay protection)."""
        payload = {
            "type": "post_call_transcription",
            "data": {"conversation_id": "test-replay", "metadata": {}, "transcript": []},
        }
        body = json.dumps(payload)
        # Use timestamp from 31 minutes ago
        old_timestamp = int(time.time()) - (31 * 60)
        sig_header = make_elevenlabs_signature(body, "test-webhook-secret", old_timestamp)

        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers={
                "elevenlabs-signature": sig_header,
                "Content-Type": "application/json",
            },
        )

        assert response.status_code == 401
        assert (
            "tolerance" in response.json()["detail"]["message"].lower()
            or "replay" in response.json()["detail"]["message"].lower()
        )

    async def test_valid_signature(self, async_client: AsyncClient) -> None:
        """Test webhook with valid ElevenLabs signature is accepted."""
        payload = {
            "type": "post_call_transcription",
            "data": {
                "conversation_id": "test-valid-sig-789",
                "metadata": {},
                "transcript": [],
            },
        }
        body = json.dumps(payload)
        sig_header = make_elevenlabs_signature(body, "test-webhook-secret")

        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers={
                "elevenlabs-signature": sig_header,
                "Content-Type": "application/json",
            },
        )

        assert response.status_code == 200
        assert response.json()["status"] in ["processed", "already_processed"]

    async def test_idempotent_webhook_processing(self, async_client: AsyncClient) -> None:
        """Test that same webhook is processed only once."""
        payload = {
            "type": "post_call_transcription",
            "data": {
                "conversation_id": "idempotent-test-unique-999",
                "metadata": {},
                "transcript": [],
            },
        }
        body = json.dumps(payload)
        sig_header = make_elevenlabs_signature(body, "test-webhook-secret")
        headers = {
            "elevenlabs-signature": sig_header,
            "Content-Type": "application/json",
        }

        # First request
        response1 = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers=headers,
        )
        assert response1.status_code == 200
        assert response1.json()["status"] == "processed"

        # Second request with same conversation_id
        response2 = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers=headers,
        )
        assert response2.status_code == 200
        assert response2.json()["status"] == "already_processed"

    @pytest.mark.parametrize(
        "event_type,expected_status",
        [
            ("post_call_transcription", "processed"),
            ("post_call_audio", "ignored"),
            ("unknown_type", "ignored"),
        ],
    )
    async def test_event_type_routing(
        self,
        async_client: AsyncClient,
        event_type: str,
        expected_status: str,
    ) -> None:
        """Test different event types are routed correctly."""
        # Use unique conversation_id for each test to avoid idempotency conflicts
        payload = {
            "type": event_type,
            "data": {
                "conversation_id": f"routing-test-{event_type}-{int(time.time())}",
                "metadata": {},
                "transcript": [],
            },
        }
        body = json.dumps(payload)
        sig_header = make_elevenlabs_signature(body, "test-webhook-secret")

        response = await async_client.post(
            "/webhooks/elevenlabs/post-call",
            content=body.encode(),
            headers={
                "elevenlabs-signature": sig_header,
                "Content-Type": "application/json",
            },
        )

        assert response.status_code == 200
        # For audio events, they go to a different endpoint, so post-call ignores them
        if event_type == "post_call_transcription":
            assert response.json()["status"] in ["processed", "already_processed"]
        else:
            assert response.json()["status"] == "ignored"


class TestToolResultExtraction:
    """Two calls to the same tool in one turn each keep their own result."""

    def test_two_calls_same_tool_store_distinct_results(self) -> None:
        from app.api.webhooks import _extract_tool_calls

        data = {
            "transcript": [
                {
                    "time_in_call_secs": 10,
                    "tool_calls": [
                        {
                            "tool_name": "check_availability",
                            "tool_id": "workspace-tool-1",
                            "request_id": "req-1",
                            "params_as_json": "{}",
                        },
                        {
                            "tool_name": "check_availability",
                            "tool_id": "workspace-tool-1",
                            "request_id": "req-2",
                            "params_as_json": "{}",
                        },
                    ],
                    "tool_results": [
                        {
                            "tool_id": "workspace-tool-1",
                            "request_id": "req-1",
                            "result_value": "R1",
                        },
                        {
                            "tool_id": "workspace-tool-1",
                            "request_id": "req-2",
                            "result_value": "R2",
                        },
                    ],
                }
            ]
        }

        calls = _extract_tool_calls(data)
        assert len(calls) == 2
        assert calls[0]["result"] == "R1"
        assert calls[1]["result"] == "R2"
