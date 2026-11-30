"""Human handoff logging endpoint.

This endpoint logs handoff requests for tracking and notification.
The actual SIP transfer is performed by the agent using SystemTool.transfer_to_number(),
which triggers a SIP REFER to the configured staff number via Zadarma.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import HandoffRequest, HandoffResponse
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.masking import mask_phone
from app.core.security import ApiKeyDep

router = APIRouter(tags=["handoff"])
logger = get_logger(__name__)


@router.post("/handoff", response_model=HandoffResponse)
async def log_handoff_request(
    request: HandoffRequest,
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
) -> HandoffResponse:
    """Log a handoff request for tracking.

    This endpoint is called by the agent BEFORE using transfer_to_number
    to record the reason for the transfer. The actual SIP transfer is
    performed by ElevenLabs via SIP REFER to the Zadarma PBX.

    In a production system, this could also:
    - Send notifications to available staff (Slack, SMS, etc.)
    - Update CRM with call context
    - Track handoff metrics for quality monitoring
    """
    logger.info(
        "handoff_requested",
        reason=request.reason,
        customer_phone=mask_phone(request.customer_phone),
        conversation_id=request.conversation_id,
        urgency=request.urgency,
    )

    # In production, you might:
    # - Send Slack notification to on-call staff
    # - Log to CRM for follow-up
    # - Update call metrics

    return HandoffResponse(
        status="handoff_logged",
        message="Handoff request logged. The agent will now transfer the call.",
        queue_position=None,  # Transfer is immediate via SIP REFER
    )
