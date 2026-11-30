"""API router aggregating all endpoints."""

from fastapi import APIRouter

from app.api.admin import router as admin_router
from app.api.bookings import router as bookings_router
from app.api.customers import router as customers_router
from app.api.handoff import router as handoff_router
from app.api.health import router as health_router
from app.api.webhooks import router as webhooks_router

api_router = APIRouter()

# Health check (no prefix, no auth)
api_router.include_router(health_router)

# Tool endpoints (require API key auth)
api_router.include_router(bookings_router)
api_router.include_router(customers_router)
api_router.include_router(handoff_router)

# Webhook endpoints (use HMAC verification)
api_router.include_router(webhooks_router)

# Admin endpoints (require API key auth)
api_router.include_router(admin_router)
