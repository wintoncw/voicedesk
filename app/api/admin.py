"""Admin API endpoints for call monitoring and analytics.

This module provides read-only endpoints for viewing:
- Call logs with outcomes and summaries
- Transcripts for individual calls
- Aggregate statistics

These endpoints are authenticated with the same API key as other endpoints.
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: TC002 - needed at runtime

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import verify_admin_key
from app.models import CallLog, CallOutcome

router = APIRouter(
    prefix="/admin",
    tags=["admin"],
    dependencies=[Depends(verify_admin_key)],
)


class CallSummary(BaseModel):
    """Summary of a single call."""

    id: str
    conversation_id: str | None
    caller_phone: str | None
    customer_name: str | None
    outcome: str
    duration_seconds: int | None
    summary: str | None
    started_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class CallDetail(BaseModel):
    """Detailed view of a single call."""

    id: str
    conversation_id: str | None
    agent_id: str | None
    twilio_call_sid: str | None
    caller_phone: str | None
    customer: dict[str, Any] | None
    outcome: str
    duration_seconds: int | None
    summary: str | None
    transcript: str | None
    tool_calls: list[dict[str, Any]] | None
    agent_metadata: dict[str, Any] | None
    started_at: datetime | None
    ended_at: datetime | None
    created_at: datetime
    updated_at: datetime


class CallStats(BaseModel):
    """Aggregate call statistics."""

    total_calls: int
    calls_by_outcome: dict[str, int]
    average_duration_seconds: float | None
    calls_today: int
    calls_this_week: int
    top_outcomes: list[dict[str, Any]]


class CallListResponse(BaseModel):
    """Paginated list of calls."""

    calls: list[CallSummary]
    total: int
    page: int
    page_size: int
    has_more: bool


@router.get("/calls", response_model=CallListResponse)
async def list_calls(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    outcome: str | None = None,
    caller_phone: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
    db: AsyncSession = Depends(get_db),
) -> CallListResponse:
    """List all calls with pagination and filtering.

    Args:
        page: Page number (1-indexed)
        page_size: Number of items per page (max 100)
        outcome: Filter by outcome
        caller_phone: Filter by caller phone
        start_date: Filter by calls after this date
        end_date: Filter by calls before this date
    """
    # Build query
    query = select(CallLog).order_by(CallLog.created_at.desc())

    # Apply filters
    if outcome:
        query = query.where(CallLog.outcome == outcome)
    if caller_phone:
        query = query.where(CallLog.caller_phone.contains(caller_phone))
    if start_date:
        query = query.where(CallLog.created_at >= start_date)
    if end_date:
        query = query.where(CallLog.created_at <= end_date)

    # Get total count
    count_query = select(func.count()).select_from(query.subquery())
    total = await db.scalar(count_query) or 0

    # Apply pagination
    offset = (page - 1) * page_size
    query = query.offset(offset).limit(page_size)

    # Execute query
    result = await db.execute(query)
    calls = result.scalars().all()

    # Get customer names
    call_summaries = []
    for call in calls:
        customer_name = None
        if call.customer:
            customer_name = call.customer.name

        call_summaries.append(
            CallSummary(
                id=call.id,
                conversation_id=call.elevenlabs_conversation_id,
                caller_phone=call.caller_phone,
                customer_name=customer_name,
                outcome=call.outcome,
                duration_seconds=call.duration_seconds,
                summary=call.summary,
                started_at=call.started_at,
                created_at=call.created_at,
            )
        )

    return CallListResponse(
        calls=call_summaries,
        total=total,
        page=page,
        page_size=page_size,
        has_more=(offset + len(calls)) < total,
    )


@router.get("/calls/{call_id}", response_model=CallDetail)
async def get_call(
    call_id: str,
    db: AsyncSession = Depends(get_db),
) -> CallDetail:
    """Get detailed information about a specific call.

    Args:
        call_id: Call UUID
    """
    query = select(CallLog).where(CallLog.id == call_id)
    result = await db.execute(query)
    call = result.scalars().first()

    if not call:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Call not found")

    customer_data = None
    if call.customer:
        customer_data = {
            "id": call.customer.id,
            "name": call.customer.name,
            "phone": call.customer.phone,
            "email": call.customer.email,
        }

    return CallDetail(
        id=call.id,
        conversation_id=call.elevenlabs_conversation_id,
        agent_id=call.elevenlabs_agent_id,
        twilio_call_sid=call.twilio_call_sid,
        caller_phone=call.caller_phone,
        customer=customer_data,
        outcome=call.outcome,
        duration_seconds=call.duration_seconds,
        summary=call.summary,
        transcript=call.transcript,
        tool_calls=call.tool_calls,
        agent_metadata=call.agent_metadata,
        started_at=call.started_at,
        ended_at=call.ended_at,
        created_at=call.created_at,
        updated_at=call.updated_at,
    )


@router.get("/calls/{call_id}/transcript")
async def get_call_transcript(
    call_id: str,
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Get just the transcript for a specific call.

    Returns the raw transcript text and any structured tool calls.
    """
    query = select(CallLog).where(CallLog.id == call_id)
    result = await db.execute(query)
    call = result.scalars().first()

    if not call:
        from fastapi import HTTPException

        raise HTTPException(status_code=404, detail="Call not found")

    return {
        "call_id": call_id,
        "conversation_id": call.elevenlabs_conversation_id,
        "transcript": call.transcript,
        "tool_calls": call.tool_calls or [],
        "summary": call.summary,
    }


@router.get("/stats", response_model=CallStats)
async def get_call_stats(
    db: AsyncSession = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> CallStats:
    """Get aggregate call statistics."""
    tz = ZoneInfo(settings.business_timezone)
    now = datetime.now(tz)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=today_start.weekday())

    # Total calls
    total_query = select(func.count()).select_from(CallLog)
    total_calls = await db.scalar(total_query) or 0

    # Calls by outcome
    outcome_query = (
        select(CallLog.outcome, func.count())
        .group_by(CallLog.outcome)
        .order_by(func.count().desc())
    )
    outcome_result = await db.execute(outcome_query)
    calls_by_outcome = dict(outcome_result.all())

    # Average duration
    duration_query = select(func.avg(CallLog.duration_seconds)).where(
        CallLog.duration_seconds.isnot(None)
    )
    avg_duration = await db.scalar(duration_query)

    # Calls today
    today_query = select(func.count()).select_from(CallLog).where(CallLog.created_at >= today_start)
    calls_today = await db.scalar(today_query) or 0

    # Calls this week
    week_query = select(func.count()).select_from(CallLog).where(CallLog.created_at >= week_start)
    calls_this_week = await db.scalar(week_query) or 0

    # Top outcomes
    top_outcomes = [
        {"outcome": outcome, "count": count} for outcome, count in calls_by_outcome.items()
    ][:5]

    return CallStats(
        total_calls=total_calls,
        calls_by_outcome={str(k): v for k, v in calls_by_outcome.items()},
        average_duration_seconds=float(avg_duration) if avg_duration else None,
        calls_today=calls_today,
        calls_this_week=calls_this_week,
        top_outcomes=top_outcomes,
    )


@router.get("/outcomes")
async def list_outcomes() -> dict[str, list[str]]:
    """List all possible call outcomes.

    Useful for populating filter dropdowns.
    """
    return {"outcomes": [o.value for o in CallOutcome]}


@router.get("/health")
async def admin_health() -> dict[str, str]:
    """Admin health check endpoint.

    Returns OK if admin endpoints are accessible.
    """
    return {"status": "ok", "component": "admin"}
