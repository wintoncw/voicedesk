"""Customer API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.schemas import CustomerCreate, CustomerCreateResponse, CustomerLookupResponse
from app.core.database import get_db
from app.core.logging import get_logger
from app.core.masking import mask_phone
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
        phone=mask_phone(phone),
        customer_id=customer.id,
    )

    return CustomerLookupResponse(**summary)


@router.post("", response_model=CustomerCreateResponse, status_code=201)
async def create_customer(
    request: CustomerCreate,
    _api_key: ApiKeyDep,
    db: AsyncSession = Depends(get_db),
) -> CustomerCreateResponse:
    """Create a new customer.

    The voice agent can use this to register new callers
    when they want to book an appointment.

    Returns the created customer information.
    """
    service = CustomerService(db)
    try:
        customer = await service.create_customer(
            name=request.name,
            phone=request.phone,
            email=request.email,
            preferred_language=request.preferred_language,
            notes=request.notes,
        )
        await db.commit()
    except IntegrityError:
        await db.rollback()
        logger.info("customer_duplicate_phone", phone=mask_phone(request.phone))
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": "duplicate_phone",
                "message": "A customer with this phone number already exists",
                "spoken": "It looks like you already have an account with us. "
                "Let me look that up for you.",
            },
        ) from None

    logger.info(
        "customer_created",
        customer_id=customer.id,
        phone=mask_phone(request.phone),
    )

    return CustomerCreateResponse(
        customer_id=customer.id,
        name=customer.name,
        phone=customer.phone,
        email=customer.email,
        preferred_language=customer.preferred_language,
    )
