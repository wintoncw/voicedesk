"""ElevenLabs post-call webhook endpoint.

This module handles incoming webhooks from ElevenLabs after a call ends.
The webhook payload contains the transcript, tool calls, and call metadata.

HMAC signature verification ensures only authentic webhooks are processed.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.security import verify_hmac_signature
from app.models import CallLog, CallOutcome

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = get_logger(__name__)


async def verify_elevenlabs_signature(
    request: Request,
    x_elevenlabs_signature: Annotated[str | None, Header()] = None,
    settings: Settings = Depends(get_settings),
) -> bytes:
    """Verify the ElevenLabs webhook signature.

    TODO: Check the ElevenLabs SDK for official signature verification helpers.
    The SDK may provide a utility like `elevenlabs.webhooks.verify_signature()`
    or the signature format may be documented in their API reference.

    Current implementation uses standard HMAC-SHA256 verification.
    Update when the official verification method is confirmed.
    """
    if not settings.elevenlabs_webhook_secret:
        logger.warning("elevenlabs_webhook_secret_not_configured")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "webhook_not_configured", "message": "Webhook secret not set"},
        )

    if not x_elevenlabs_signature:
        logger.warning("missing_webhook_signature")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "missing_signature", "message": "Missing X-ElevenLabs-Signature"},
        )

    body = await request.body()

    # TODO: Verify exact signature format from ElevenLabs docs
    # May need to handle timestamp prefix like "t=...,v1=..." (Stripe-style)
    # or just the raw HMAC hex digest
    if not verify_hmac_signature(body, x_elevenlabs_signature, settings.elevenlabs_webhook_secret):
        logger.warning("invalid_webhook_signature")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_signature", "message": "Invalid webhook signature"},
        )

    return body


def _extract_outcome(payload: dict[str, Any]) -> CallOutcome:
    """Extract call outcome from webhook payload.

    TODO: Map actual ElevenLabs payload structure to our outcomes.
    """
    # Placeholder logic - update based on actual payload schema
    tool_calls = payload.get("tool_calls", [])

    for call in tool_calls:
        tool_name = call.get("name", "")
        if "book" in tool_name.lower():
            return CallOutcome.BOOKING_MADE
        if "reschedule" in tool_name.lower():
            return CallOutcome.BOOKING_RESCHEDULED
        if "cancel" in tool_name.lower():
            return CallOutcome.BOOKING_CANCELLED
        if "handoff" in tool_name.lower():
            return CallOutcome.HANDOFF_REQUESTED

    return CallOutcome.INQUIRY_ANSWERED


@router.post("/elevenlabs/post-call")
async def handle_post_call_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    body: bytes = Depends(verify_elevenlabs_signature),
) -> dict[str, str]:
    """Handle ElevenLabs post-call webhook.

    This endpoint receives call data after a conversation ends:
    - Full transcript
    - Tool calls made during the conversation
    - Call duration and metadata
    - Any errors that occurred

    The data is stored in call_logs for analytics and debugging.

    TODO: Update payload parsing based on actual ElevenLabs webhook schema.
    See: https://elevenlabs.io/docs/conversational-ai/guides/webhooks
    """
    import json

    try:
        payload = json.loads(body)
    except json.JSONDecodeError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_json", "message": "Could not parse webhook body"},
        ) from e

    # TODO: Extract fields based on actual ElevenLabs payload schema
    # These field names are placeholders - verify against docs
    conversation_id = payload.get("conversation_id") or payload.get("call_id")

    # Idempotent storage - check if already processed
    if conversation_id:
        from sqlalchemy import select

        existing = await db.execute(
            select(CallLog).where(CallLog.elevenlabs_conversation_id == conversation_id)
        )
        if existing.scalars().first():
            logger.info("webhook_already_processed", conversation_id=conversation_id)
            return {"status": "already_processed"}

    call_log = CallLog(
        elevenlabs_conversation_id=conversation_id,
        caller_phone=payload.get("caller_phone") or payload.get("from_number"),
        transcript=payload.get("transcript"),
        summary=payload.get("summary"),
        tool_calls=payload.get("tool_calls"),
        agent_metadata=payload.get("metadata"),
        outcome=_extract_outcome(payload),
        raw_webhook_payload=payload,
    )

    # TODO: Extract timing info
    # call_log.started_at = ...
    # call_log.ended_at = ...
    # call_log.duration_seconds = ...

    # TODO: Link to customer if phone matches
    # customer_service = CustomerService(db)
    # try:
    #     customer = await customer_service.lookup_by_phone(call_log.caller_phone)
    #     call_log.customer_id = customer.id
    # except CustomerNotFoundError:
    #     pass

    db.add(call_log)
    await db.flush()

    logger.info(
        "post_call_webhook_processed",
        call_log_id=call_log.id,
        conversation_id=conversation_id,
        outcome=call_log.outcome,
    )

    return {"status": "processed", "call_log_id": call_log.id}
