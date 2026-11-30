"""Call log model for recording voice agent interactions."""

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.customer import Customer


class CallOutcome(StrEnum):
    """Call outcome classification."""

    BOOKING_MADE = "booking_made"
    BOOKING_RESCHEDULED = "booking_rescheduled"
    BOOKING_CANCELLED = "booking_cancelled"
    INQUIRY_ANSWERED = "inquiry_answered"
    HANDOFF_REQUESTED = "handoff_requested"
    HUNG_UP = "hung_up"
    ERROR = "error"
    UNKNOWN = "unknown"


class CallLog(Base):
    """Log of voice agent calls and their outcomes."""

    __tablename__ = "call_logs"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    # ElevenLabs conversation/call identifiers
    elevenlabs_conversation_id: Mapped[str | None] = mapped_column(
        String(100),
        unique=True,
        index=True,
        nullable=True,
    )
    elevenlabs_agent_id: Mapped[str | None] = mapped_column(
        String(100),
        index=True,
        nullable=True,
    )
    twilio_call_sid: Mapped[str | None] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=True,
    )

    # Caller info
    caller_phone: Mapped[str | None] = mapped_column(String(20), index=True)
    customer_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("customers.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    # Call timing
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_seconds: Mapped[int | None] = mapped_column(Integer)

    # Outcome
    outcome: Mapped[CallOutcome] = mapped_column(
        String(30),
        default=CallOutcome.UNKNOWN,
    )

    # Content
    transcript: Mapped[str | None] = mapped_column(Text, nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Tool calls and agent data
    tool_calls: Mapped[list[dict[str, object]] | None] = mapped_column(JSONB, nullable=True)
    agent_metadata: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    # Raw webhook payload for debugging
    raw_webhook_payload: Mapped[dict[str, object] | None] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    customer: Mapped["Customer | None"] = relationship(
        "Customer",
        back_populates="call_logs",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<CallLog {self.id[:8]} {self.outcome}>"
