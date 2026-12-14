from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class Refund(TimestampMixin, Base):
    __tablename__ = "refunds"
    __table_args__ = (
        Index("ix_refunds_order_status", "order_id", "status"),
        CheckConstraint(
            "eligible_amount >= 0 AND refund_amount > 0 AND refund_amount <= eligible_amount",
            name="ck_refunds_amounts",
        ),
        CheckConstraint(
            "refund_percentage BETWEEN 0 AND 100", name="ck_refunds_percentage"
        ),
        CheckConstraint(
            "refund_type IN ('cancellation','moq_failure','duplicate_payment','other')",
            name="ck_refunds_type",
        ),
        CheckConstraint(
            "status IN ('pending','approved','processing','partially_processed','successful','failed','rejected')",
            name="ck_refunds_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"))
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    refund_type: Mapped[str] = mapped_column(String(30))
    eligible_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    refund_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    policy_snapshot: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(30), server_default=text("'pending'"))
    reason: Mapped[str] = mapped_column(Text)
    requested_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    approved_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefundTransaction(TimestampMixin, Base):
    __tablename__ = "refund_transactions"
    __table_args__ = (
        Index("ix_refund_transactions_refund_id", "refund_id"),
        Index("ix_refund_transactions_payment_id", "payment_id"),
        Index("ix_refund_transactions_work", "status", "next_reconcile_at"),
        CheckConstraint("amount > 0", name="ck_refund_transactions_amount"),
        CheckConstraint(
            "status IN ('pending','processing','successful','failed')",
            name="ck_refund_transactions_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    refund_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("refunds.id")
    )
    payment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("payments.id")
    )
    retry_of_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("refund_transactions.id"), unique=True
    )
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    provider_refund_id: Mapped[str | None] = mapped_column(String(100), unique=True)
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    requires_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_reconcile_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reconcile_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
