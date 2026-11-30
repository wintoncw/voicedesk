"""Twilio webhook signature validation.

This module provides optional Twilio webhook signature validation
for users who choose to use Twilio for telephony.

The validation is optional - Twilio is not a required dependency.
When Twilio is not installed or TWILIO_AUTH_TOKEN is not set,
validation is skipped with a warning.

Usage:
    from app.core.twilio_validation import verify_twilio_signature

    @router.post("/twilio/voice")
    async def handle_twilio_webhook(
        request: Request,
        is_valid: bool = Depends(verify_twilio_signature),
    ):
        ...
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import HTTPException, Request, status

from app.core.logging import get_logger

logger = get_logger(__name__)


def is_twilio_configured() -> bool:
    """Check if Twilio validation is configured."""
    return bool(os.environ.get("TWILIO_AUTH_TOKEN"))


async def verify_twilio_signature(request: Request) -> bool:
    """FastAPI dependency to verify Twilio webhook signatures.

    Returns True if signature is valid or validation is skipped.
    Raises HTTPException if signature is invalid.

    Validation is skipped (with warning) if:
    - Twilio SDK is not installed
    - TWILIO_AUTH_TOKEN is not configured
    - In development mode with explicit bypass

    Args:
        request: FastAPI request object

    Returns:
        True if validation passed or was skipped

    Raises:
        HTTPException: 403 if signature validation fails
    """
    # Check for bypass in development
    if os.environ.get("TWILIO_SIGNATURE_BYPASS", "").lower() == "true":
        logger.warning("twilio_signature_bypass_enabled")
        return True

    # Check if Twilio is configured
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN")
    if not auth_token:
        logger.warning("twilio_validation_skipped", reason="TWILIO_AUTH_TOKEN not set")
        return True

    try:
        from twilio.request_validator import RequestValidator  # type: ignore[import-untyped]

        validator = RequestValidator(auth_token)
    except ImportError:
        logger.warning("twilio_validation_skipped", reason="twilio package not installed")
        return True

    # Get signature header
    signature = request.headers.get("X-Twilio-Signature", "")
    if not signature:
        logger.warning("twilio_signature_missing")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "signature_missing",
                "message": "Missing X-Twilio-Signature header",
            },
        )

    # Build the URL that Twilio signed
    # Twilio uses the full URL including protocol
    url = str(request.url)

    # For form data, we need the actual form params
    # For webhooks, Twilio sends application/x-www-form-urlencoded
    content_type = request.headers.get("Content-Type", "")
    params: dict[str, Any] = {}

    if "application/x-www-form-urlencoded" in content_type:
        # Read form data
        form = await request.form()
        params = dict(form)
    elif "application/json" in content_type:
        # For JSON payloads, use the raw body for signature
        body = await request.body()
        params = {"bodySHA256": body.decode("utf-8")} if body else {}

    # Validate signature
    is_valid = validator.validate(url, params, signature)

    if not is_valid:
        logger.warning(
            "twilio_signature_invalid",
            url=url,
            has_signature=bool(signature),
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": "invalid_signature",
                "message": "Invalid Twilio signature",
            },
        )

    logger.debug("twilio_signature_valid", url=url)
    return True


def create_twilio_client() -> Any:
    """Create a Twilio client if credentials are configured.

    Returns:
        Twilio Client instance or None if not configured

    Example:
        client = create_twilio_client()
        if client:
            client.messages.create(...)
    """
    account_sid = os.environ.get("TWILIO_ACCOUNT_SID")
    auth_token = os.environ.get("TWILIO_AUTH_TOKEN")

    if not account_sid or not auth_token:
        logger.debug("twilio_client_not_configured")
        return None

    try:
        from twilio.rest import Client  # type: ignore[import-untyped]

        return Client(account_sid, auth_token)
    except ImportError:
        logger.warning("twilio_import_failed")
        return None


def generate_twiml_response(say_text: str, hangup: bool = True) -> str:
    """Generate a simple TwiML response.

    This is a utility for creating TwiML without requiring
    the full Twilio SDK.

    Args:
        say_text: Text for Twilio to speak
        hangup: Whether to hang up after speaking

    Returns:
        TwiML XML string
    """
    twiml_parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<Response>"]

    if say_text:
        # Escape XML special characters
        escaped_text = (
            say_text.replace("&", "&amp;")
            .replace("<", "&lt;")
            .replace(">", "&gt;")
            .replace('"', "&quot;")
        )
        twiml_parts.append(f'<Say voice="Polly.Joanna">{escaped_text}</Say>')

    if hangup:
        twiml_parts.append("<Hangup/>")

    twiml_parts.append("</Response>")

    return "".join(twiml_parts)
