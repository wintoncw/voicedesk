"""ElevenLabs post-call webhook endpoint.

This module handles incoming webhooks from ElevenLabs after a call ends.
The webhook payload contains the transcript, tool calls, and call metadata.

HMAC signature verification uses the official ElevenLabs SDK method.

Webhook Types:
    - post_call_transcription: Full conversation data with transcript and analysis
    - post_call_audio: Base64-encoded audio of the conversation
    - call_initiation_failure: Information about failed call initiation

References:
    https://elevenlabs.io/docs/eleven-agents/workflows/post-call-webhooks
"""

import json
from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.exceptions import CustomerNotFoundError
from app.core.logging import get_logger
from app.models import CallLog, CallOutcome
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/webhooks", tags=["webhooks"])
logger = get_logger(__name__)


async def verify_elevenlabs_signature(
    request: Request,
    elevenlabs_signature: Annotated[str | None, Header(alias="elevenlabs-signature")] = None,
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Verify the ElevenLabs webhook signature using the official SDK.

    Uses elevenlabs.webhooks.construct_event() which:
    - Verifies the HMAC signature
    - Validates the timestamp to prevent replay attacks
    - Parses and returns the JSON payload

    Returns:
        Parsed webhook event dict
    """
    if not settings.elevenlabs_webhook_secret:
        logger.warning("elevenlabs_webhook_secret_not_configured")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={"error": "webhook_not_configured", "message": "Webhook secret not set"},
        )

    if not elevenlabs_signature:
        logger.warning("missing_webhook_signature")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "missing_signature", "message": "Missing elevenlabs-signature header"},
        )

    body = await request.body()

    # Use official SDK verification when API key is available
    if settings.elevenlabs_api_key:
        try:
            from elevenlabs import ElevenLabs
            from elevenlabs.core import BadRequestError

            client = ElevenLabs(api_key=settings.elevenlabs_api_key)
            event: dict[str, Any] = client.webhooks.construct_event(
                rawBody=body.decode("utf-8"),
                sig_header=elevenlabs_signature,
                secret=settings.elevenlabs_webhook_secret,
            )
            return event
        except BadRequestError:
            logger.warning("invalid_webhook_signature_sdk")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail={"error": "invalid_signature", "message": "Invalid webhook signature"},
            ) from None
        except ImportError:
            # Fall through to manual verification if SDK not available
            pass

    # Fallback: Manual HMAC verification (for mock mode or SDK issues)
    from app.core.security import verify_hmac_signature

    # ElevenLabs signature format: "t=<timestamp>,v1=<signature>"
    # Parse the signature header
    sig_parts = dict(part.split("=", 1) for part in elevenlabs_signature.split(",") if "=" in part)
    signature = sig_parts.get("v1", elevenlabs_signature)

    if not verify_hmac_signature(body, signature, settings.elevenlabs_webhook_secret):
        logger.warning("invalid_webhook_signature_manual")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"error": "invalid_signature", "message": "Invalid webhook signature"},
        )

    try:
        event = json.loads(body)
        return event
    except json.JSONDecodeError as e:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail={"error": "invalid_json", "message": "Could not parse webhook body"},
        ) from e


def _extract_outcome(data: dict[str, Any]) -> CallOutcome:
    """Extract call outcome from webhook data.

    Analyzes the transcript and analysis to determine the call outcome.
    """
    analysis = data.get("analysis", {})

    # Check analysis.call_successful first
    if analysis.get("call_successful") is False:
        return CallOutcome.HANDOFF_REQUESTED

    # Check transcript for tool calls
    transcript = data.get("transcript", [])
    for turn in transcript:
        tool_calls = turn.get("tool_calls", [])
        for tool_call in tool_calls:
            tool_name = tool_call.get("tool_name", "")
            if "create_booking" in tool_name or "book" in tool_name.lower():
                return CallOutcome.BOOKING_MADE
            if "reschedule" in tool_name.lower():
                return CallOutcome.BOOKING_RESCHEDULED
            if "cancel" in tool_name.lower():
                return CallOutcome.BOOKING_CANCELLED
            if "handoff" in tool_name.lower():
                return CallOutcome.HANDOFF_REQUESTED

    return CallOutcome.INQUIRY_ANSWERED


def _extract_summary(data: dict[str, Any]) -> str | None:
    """Extract conversation summary from analysis."""
    analysis = data.get("analysis", {})
    summary = analysis.get("transcript_summary")
    return str(summary) if summary is not None else None


def _extract_caller_phone(data: dict[str, Any]) -> str | None:
    """Extract caller phone from metadata or dynamic variables."""
    metadata = data.get("metadata", {})

    # Check phone call specific metadata
    phone_call = metadata.get("phone_call", {})
    from_number = phone_call.get("from_number")
    if from_number:
        return str(from_number)

    # Check dynamic variables
    client_data = data.get("conversation_initiation_client_data", {})
    dynamic_vars = client_data.get("dynamic_variables", {})

    # Look for system caller ID variable
    caller_id = dynamic_vars.get("system__caller_id")
    if caller_id:
        return str(caller_id)

    return None


def _parse_timestamp(unix_secs: int | float | None) -> datetime | None:
    """Convert Unix timestamp to datetime."""
    if unix_secs is None:
        return None
    return datetime.fromtimestamp(unix_secs, tz=UTC)


@router.post("/elevenlabs/post-call")
async def handle_post_call_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    event: dict[str, Any] = Depends(verify_elevenlabs_signature),
) -> dict[str, str]:
    """Handle ElevenLabs post-call webhook.

    Processes post_call_transcription events:
    - Stores the full transcript and analysis
    - Links calls to existing customers
    - Extracts call outcomes for analytics

    Returns 200 to acknowledge receipt (required by ElevenLabs).
    """
    event_type = event.get("type")

    # Only process transcription webhooks
    if event_type != "post_call_transcription":
        logger.info("webhook_type_ignored", event_type=event_type)
        return {"status": "ignored", "reason": f"Event type {event_type} not processed"}

    data = event.get("data", {})
    conversation_id = data.get("conversation_id")

    if not conversation_id:
        logger.warning("missing_conversation_id")
        return {"status": "error", "reason": "Missing conversation_id"}

    # Idempotent check - return early if already processed
    from sqlalchemy import select

    existing = await db.execute(
        select(CallLog).where(CallLog.elevenlabs_conversation_id == conversation_id)
    )
    if existing.scalars().first():
        logger.info("webhook_already_processed", conversation_id=conversation_id)
        return {"status": "already_processed"}

    # Extract metadata
    metadata = data.get("metadata", {})
    start_time = _parse_timestamp(metadata.get("start_time_unix_secs"))
    duration_secs = metadata.get("call_duration_secs")
    end_time = None
    if start_time and duration_secs:
        from datetime import timedelta

        end_time = start_time + timedelta(seconds=duration_secs)

    # Extract caller phone and try to link to customer
    caller_phone = _extract_caller_phone(data)
    customer_id = None

    if caller_phone:
        customer_service = CustomerService(db)
        try:
            customer = await customer_service.lookup_by_phone(caller_phone)
            customer_id = customer.id
            logger.info(
                "customer_linked",
                customer_id=customer_id,
                phone=caller_phone,
            )
        except CustomerNotFoundError:
            logger.info("customer_not_found_for_call", phone=caller_phone)

    # Create call log entry
    # Transcript is a list of turns - serialize to JSON for storage
    raw_transcript = data.get("transcript")
    transcript_str: str | None = None
    if raw_transcript:
        transcript_str = json.dumps(raw_transcript)

    call_log = CallLog(
        elevenlabs_conversation_id=conversation_id,
        elevenlabs_agent_id=data.get("agent_id"),
        customer_id=customer_id,
        caller_phone=caller_phone,
        transcript=transcript_str,
        summary=_extract_summary(data),
        tool_calls=_extract_tool_calls(data),
        agent_metadata={
            "agent_name": data.get("agent_name"),
            "branch_id": data.get("branch_id"),
            "version_id": data.get("version_id"),
            "environment": data.get("environment"),
        },
        outcome=_extract_outcome(data),
        started_at=start_time,
        ended_at=end_time,
        duration_seconds=duration_secs,
        raw_webhook_payload=event,
    )

    db.add(call_log)
    await db.flush()

    logger.info(
        "post_call_webhook_processed",
        call_log_id=call_log.id,
        conversation_id=conversation_id,
        outcome=call_log.outcome.value if call_log.outcome else None,
        customer_id=customer_id,
        duration_seconds=duration_secs,
    )

    return {"status": "processed", "call_log_id": call_log.id}


def _extract_tool_calls(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Extract all tool calls from the transcript."""
    tool_calls: list[dict[str, Any]] = []

    transcript = data.get("transcript", [])
    for turn in transcript:
        turn_tool_calls = turn.get("tool_calls", [])
        for tc in turn_tool_calls:
            tool_calls.append(
                {
                    "tool_name": tc.get("tool_name"),
                    "tool_id": tc.get("tool_id"),
                    "parameters": tc.get("parameters"),
                    "result": tc.get("result"),
                    "time_in_call_secs": turn.get("time_in_call_secs"),
                }
            )

    return tool_calls


@router.post("/elevenlabs/audio")
async def handle_audio_webhook(
    request: Request,
    event: dict[str, Any] = Depends(verify_elevenlabs_signature),
) -> dict[str, str]:
    """Handle ElevenLabs post-call audio webhook.

    Audio webhooks contain base64-encoded MP3 of the conversation.
    Currently logged but not stored (storage would require blob storage).
    """
    event_type = event.get("type")

    if event_type != "post_call_audio":
        return {"status": "ignored", "reason": f"Event type {event_type} not processed"}

    data = event.get("data", {})
    conversation_id = data.get("conversation_id")

    # Log receipt but don't store the audio (would need blob storage)
    logger.info(
        "audio_webhook_received",
        conversation_id=conversation_id,
        has_audio=bool(data.get("full_audio")),
    )

    return {"status": "received", "note": "Audio not stored"}


@router.post("/elevenlabs/failure")
async def handle_failure_webhook(
    request: Request,
    db: AsyncSession = Depends(get_db),
    event: dict[str, Any] = Depends(verify_elevenlabs_signature),
) -> dict[str, str]:
    """Handle ElevenLabs call initiation failure webhook.

    Records failed call attempts for debugging and monitoring.
    """
    event_type = event.get("type")

    if event_type != "call_initiation_failure":
        return {"status": "ignored", "reason": f"Event type {event_type} not processed"}

    data = event.get("data", {})

    logger.error(
        "call_initiation_failed",
        agent_id=data.get("agent_id"),
        failure_reason=data.get("failure_reason"),
        metadata=data.get("metadata"),
    )

    return {"status": "logged"}
