"""Security utilities for API authentication."""

import hashlib
import hmac
import secrets
import time
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings

# ElevenLabs webhook signature tolerance (30 minutes in seconds)
ELEVENLABS_TIMESTAMP_TOLERANCE_SECONDS = 30 * 60


def verify_api_key(
    x_api_key: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    """Verify the API key from request headers.

    Uses constant-time comparison to prevent timing attacks.
    """
    if x_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "authentication_required",
                "message": "Missing X-API-Key header",
            },
        )

    if not secrets.compare_digest(x_api_key, settings.api_secret_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_api_key",
                "message": "Invalid API key",
            },
        )

    return x_api_key


def compute_hmac_signature(payload: bytes, secret: str) -> str:
    """Compute HMAC-SHA256 signature for a payload."""
    return hmac.new(
        secret.encode("utf-8"),
        payload,
        hashlib.sha256,
    ).hexdigest()


def verify_hmac_signature(payload: bytes, signature: str, secret: str) -> bool:
    """Verify HMAC-SHA256 signature using constant-time comparison."""
    expected = compute_hmac_signature(payload, secret)
    return secrets.compare_digest(signature, expected)


def compute_elevenlabs_signature(timestamp: str, body: str, secret: str) -> str:
    """Compute ElevenLabs webhook signature.

    ElevenLabs signs webhooks with HMAC-SHA256 over "{timestamp}.{body}".

    Args:
        timestamp: Unix timestamp as string
        body: Raw request body as string
        secret: Webhook signing secret

    Returns:
        Signature in format "v0=<hex_digest>"
    """
    message = f"{timestamp}.{body}"
    digest = hmac.new(
        secret.encode("utf-8"),
        message.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return f"v0={digest}"


def verify_elevenlabs_signature(
    body: str,
    sig_header: str,
    secret: str,
    tolerance_seconds: int = ELEVENLABS_TIMESTAMP_TOLERANCE_SECONDS,
) -> tuple[bool, str]:
    """Verify ElevenLabs webhook signature with timestamp validation.

    ElevenLabs signature format: "t=<unix_timestamp>,v0=<hmac_sha256_hex>"
    The HMAC is computed over "{timestamp}.{body}".

    Args:
        body: Raw request body as string
        sig_header: The elevenlabs-signature header value
        secret: Webhook signing secret
        tolerance_seconds: Maximum age of timestamp (default 30 minutes)

    Returns:
        Tuple of (is_valid, error_message). error_message is empty if valid.
    """
    if not sig_header:
        return False, "Missing signature header"

    if not secret:
        return False, "Webhook secret not configured"

    # Parse signature header: "t=<timestamp>,v0=<signature>"
    parts = {}
    for part in sig_header.split(","):
        if "=" in part:
            key, value = part.split("=", 1)
            parts[key] = value

    timestamp = parts.get("t")
    signature = parts.get("v0")

    if not timestamp:
        return False, "Missing timestamp in signature header"

    if not signature:
        return False, "No signature found with expected scheme v0"

    # Validate timestamp is not too old (replay protection)
    try:
        ts_int = int(timestamp)
    except ValueError:
        return False, "Invalid timestamp format"

    current_time = int(time.time())
    if ts_int < current_time - tolerance_seconds:
        return False, "Timestamp outside tolerance zone (possible replay attack)"

    # Validate HMAC signature
    expected_signature = compute_elevenlabs_signature(timestamp, body, secret)
    full_signature = f"v0={signature}"

    if not secrets.compare_digest(full_signature, expected_signature):
        return False, "Signature does not match"

    return True, ""


def verify_admin_key(
    x_api_key: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> str:
    """Verify the admin API key from request headers.

    Uses a separate ADMIN_API_KEY if configured, otherwise falls back
    to the main API_SECRET_KEY. This allows restricting admin access
    to a different key than what's stored in the agent's tool headers.
    """
    if x_api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "authentication_required",
                "message": "Missing X-API-Key header",
            },
        )

    # Use admin key if configured, otherwise fall back to main key
    expected_key = settings.admin_api_key or settings.api_secret_key

    if not secrets.compare_digest(x_api_key, expected_key):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": "invalid_api_key",
                "message": "Invalid API key",
            },
        )

    return x_api_key


ApiKeyDep = Annotated[str, Depends(verify_api_key)]
AdminKeyDep = Annotated[str, Depends(verify_admin_key)]
