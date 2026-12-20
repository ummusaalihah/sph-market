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
    LargeBinary,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class Payment(TimestampMixin, Base):
    __tablename__ = "payments"
    __table_args__ = (
        Index("ix_payments_order_id", "order_id"),
        UniqueConstraint(
            "combined_reference", "order_id", name="uq_combined_payment_order"
        ),
        CheckConstraint(
            "(combined_reference IS NULL AND combined_total IS NULL) OR (combined_reference IS NOT NULL AND combined_total IS NOT NULL AND combined_total > amount AND (combined_reference = reference OR (provider_transaction_id IS NULL AND actual_received_amount IS NULL AND provider_fee IS NULL)))",
            name="ck_combined_checkout",
        ),
        Index("ix_payments_status", "status"),
        CheckConstraint(
            "amount > 0 AND applied_amount >= 0 AND (actual_received_amount IS NULL OR actual_received_amount >= 0)",
            name="ck_payments_amounts",
        ),
        CheckConstraint(
            "applied_amount = 0 OR (status = 'successful' AND verified_at IS NOT NULL AND ((actual_received_amount IS NOT NULL AND applied_amount <= actual_received_amount) OR (combined_reference IS NOT NULL AND combined_reference <> reference AND applied_amount = amount)))",
            name="ck_payments_application",
        ),
        CheckConstraint(
            "status IN ('pending','successful','failed','abandoned')",
            name="ck_payments_status",
        ),
        CheckConstraint("financial_version > 0", name="ck_payments_financial_version"),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"))
    reference: Mapped[str] = mapped_column(String(100), unique=True)
    # Only the anchor row carries the provider receipt, fee and transaction ID.
    combined_reference: Mapped[str | None] = mapped_column(
        String(100), ForeignKey("payments.reference")
    )
    combined_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    combined_key: Mapped[str | None] = mapped_column(String(64), unique=True)

    @property
    def provider_reference(self) -> str:
        return self.combined_reference or self.reference

    provider: Mapped[str] = mapped_column(String(50), server_default=text("'paystack'"))
    provider_transaction_id: Mapped[str | None] = mapped_column(
        String(100), unique=True
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'NGN'"))
    receipt_pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    receipt_sha256: Mapped[str | None] = mapped_column(String(64))
    receipt_snapshot: Mapped[dict | None] = mapped_column(JSONB, deferred=True)
    receipt_next_attempt: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    balance_at_issue: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    provider_fee: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    actual_received_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    actual_received_currency: Mapped[str | None] = mapped_column(String(3))
    applied_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requires_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    reconciliation_reason: Mapped[str | None] = mapped_column(Text)
    financial_version: Mapped[int] = mapped_column(Integer)
    checkout_email: Mapped[str] = mapped_column(String(254))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    payment_channel: Mapped[str | None] = mapped_column(String(50))
    failure_reason: Mapped[str | None] = mapped_column(Text)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reviewed_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    next_reconcile_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    reconcile_lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    reconcile_attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))


class PaymentInitialization(TimestampMixin, Base):
    __tablename__ = "payment_initializations"
    __table_args__ = (
        UniqueConstraint(
            "order_id", "idempotency_key", name="uq_payment_init_order_key"
        ),
        UniqueConstraint("payment_id", name="uq_payment_init_payment"),
        CheckConstraint(
            "state IN ('created','initialized','uncertain')",
            name="ck_payment_init_state",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"))
    payment_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("payments.id")
    )
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), server_default=text("'created'"))
    authorization_url: Mapped[str | None] = mapped_column(Text)


class WebhookInbox(TimestampMixin, Base):
    __tablename__ = "payment_webhook_inbox"
    __table_args__ = (
        Index("ix_payment_webhook_inbox_work", "status", "next_attempt_at"),
        Index("ix_payment_webhook_inbox_reference", "reference"),
        CheckConstraint("attempts >= 0", name="ck_payment_webhook_attempts"),
        CheckConstraint(
            "status IN ('pending','processing','retry','processed','review')",
            name="ck_payment_webhook_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    event_key: Mapped[str] = mapped_column(String(64), unique=True)
    event_type: Mapped[str] = mapped_column(String(100))
    reference: Mapped[str | None] = mapped_column(String(100))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    next_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error_code: Mapped[str | None] = mapped_column(String(50))
    actual_received_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    actual_received_currency: Mapped[str | None] = mapped_column(String(3))
    provider_transaction_id: Mapped[str | None] = mapped_column(String(100))
