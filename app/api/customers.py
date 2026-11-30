"""Customer API endpoints."""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import CustomerLookupResponse
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.security import ApiKeyDep
from app.services.customer_service import CustomerService

router = APIRouter(prefix="/customers", tags=["customers"])
logger = get_logger(__name__)


@router.get("/lookup", response_model=CustomerLookupResponse)
async def lookup_customer(
    _api_key: ApiKeyDep,
    phone: str = Query(..., description="Phone number to look up"),
    db: AsyncSession = Depends(get_db),
) -> CustomerLookupResponse:
    """Look up a customer by phone number.

    The voice agent calls this at the start of a call to identify
    the caller and retrieve their booking history.

    Returns customer info and upcoming bookings.
    If not found, returns a 404 with spoken text guiding registration.
    """
    service = CustomerService(db)
    customer = await service.lookup_by_phone(phone)
    summary = await service.get_customer_summary(customer)

    logger.info(
        "customer_lookup_success",
        phone=phone,
        customer_id=customer.id,
    )

    return CustomerLookupResponse(**summary)
