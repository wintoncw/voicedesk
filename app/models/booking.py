"""Booking model with double-booking prevention."""

from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.customer import Customer
    from app.models.service import Service
    from app.models.staff import Staff


class BookingStatus(StrEnum):
    """Booking status enumeration."""

    PENDING = "pending"
    CONFIRMED = "confirmed"
    CANCELLED = "cancelled"
    COMPLETED = "completed"
    NO_SHOW = "no_show"


class Booking(Base):
    """Appointment booking with overlap prevention.

    The database enforces that no two active bookings for the same staff
    member can overlap in time using an exclusion constraint.
    """

    __tablename__ = "bookings"

    id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    # Idempotency key for safe retries
    idempotency_key: Mapped[str | None] = mapped_column(
        String(64),
        unique=True,
        nullable=True,
        index=True,
    )

    customer_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("customers.id", ondelete="CASCADE"),
        index=True,
    )
    service_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("services.id", ondelete="RESTRICT"),
        index=True,
    )
    staff_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("staff.id", ondelete="RESTRICT"),
        index=True,
    )

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[BookingStatus] = mapped_column(
        String(20),
        default=BookingStatus.CONFIRMED,
    )

    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    call_log_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("call_logs.id", ondelete="SET NULL"),
        nullable=True,
    )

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
    customer: Mapped["Customer"] = relationship(
        "Customer",
        back_populates="bookings",
        lazy="selectin",
    )
    service: Mapped["Service"] = relationship(
        "Service",
        back_populates="bookings",
        lazy="selectin",
    )
    staff: Mapped["Staff"] = relationship(
        "Staff",
        back_populates="bookings",
        lazy="selectin",
    )

    __table_args__ = (
        # Ensure ends_at > starts_at
        CheckConstraint(
            "ends_at > starts_at",
            name="booking_valid_time_range",
        ),
        # Unique constraint on idempotency key when not null
        UniqueConstraint("idempotency_key", name="uq_booking_idempotency_key"),
        # Exclusion constraint: prevent overlapping bookings for the same staff member
        # Uses GiST index on (staff_id, time_range) where status is not cancelled
        ExcludeConstraint(
            ("staff_id", "="),
            (text("tstzrange(starts_at, ends_at)"), "&&"),
            name="bookings_no_overlap",
            where=text("status != 'cancelled'"),
            using="gist",
        ),
        # Index for overlap queries: find bookings for a staff member in a time range
        Index(
            "ix_bookings_staff_time",
            "staff_id",
            "starts_at",
            "ends_at",
            postgresql_where=text("status NOT IN ('cancelled')"),
        ),
        # Index for customer upcoming bookings
        Index(
            "ix_bookings_customer_upcoming",
            "customer_id",
            "starts_at",
            postgresql_where=text("status NOT IN ('cancelled', 'completed', 'no_show')"),
        ),
    )

    def __repr__(self) -> str:
        return f"<Booking {self.id[:8]} {self.starts_at} ({self.status})>"
