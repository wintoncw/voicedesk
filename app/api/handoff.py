"""Human handoff endpoint."""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import HandoffRequest, HandoffResponse
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.security import ApiKeyDep

router = APIRouter(tags=["handoff"])
logger = get_logger(__name__)


@router.post("/handoff", response_model=HandoffResponse)
async def request_handoff(
    request: HandoffRequest,
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
) -> HandoffResponse:
    """Request transfer to a human agent.

    Called when the caller asks to speak to a person or the agent
    determines human assistance is needed.

    In a production system, this would:
    - Queue the call for transfer
    - Notify available staff
    - Return queue position and estimated wait time

    For now, it logs the request and returns acknowledgment.
    """
    logger.info(
        "handoff_requested",
        reason=request.reason,
        customer_phone=request.customer_phone,
        conversation_id=request.conversation_id,
        urgency=request.urgency,
    )

    # TODO: Implement actual handoff logic
    # - Integrate with phone system for warm/cold transfer
    # - Queue management for staff availability
    # - Notification to on-call staff

    return HandoffResponse(
        status="handoff_initiated",
        message="Transferring to a staff member. Please hold.",
        queue_position=1,
    )
