from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class OrderRollover(TimestampMixin, Base):
    __tablename__ = "order_rollovers"
    __table_args__ = (
        Index("ix_order_rollovers_source_status", "source_order_id", "status"),
        Index("ix_order_rollovers_destination", "destination_order_id"),
        Index("ix_order_rollovers_campaign", "destination_campaign_id"),
        Index(
            "uq_order_rollovers_completed_source",
            "source_order_id",
            unique=True,
            postgresql_where=text("status = 'completed'"),
        ),
        CheckConstraint(
            "previous_total_amount >= 0 AND offered_total_amount > 0 AND credit_amount >= 0",
            name="ck_order_rollovers_amounts",
        ),
        CheckConstraint(
            "status IN ('pending','accepted','completed','declined','expired','cancelled')",
            name="ck_order_rollovers_status",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    source_order_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id")
    )
    destination_order_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("orders.id")
    )
    destination_campaign_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("moq_campaigns.id")
    )
    previous_total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    previous_terms_snapshot: Mapped[dict] = mapped_column(JSONB)
    offered_total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    offered_terms_snapshot: Mapped[dict] = mapped_column(JSONB)
    credit_amount: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    payment_allocations: Mapped[list] = mapped_column(
        JSONB, server_default=text("'[]'::jsonb")
    )
    proposal_fingerprint: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'pending'"))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
