from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.mixins import TimestampMixin


class ProcurementBatch(TimestampMixin, Base):
    __tablename__ = "procurement_batches"
    __table_args__ = (
        CheckConstraint(
            "shipping_method IN ('air', 'sea')", name="ck_batches_shipping_method"
        ),
        CheckConstraint(
            "status IN ('draft', 'open', 'closed', 'procured', 'in_transit', 'arrived', 'cancelled')",
            name="ck_batches_status",
        ),
        CheckConstraint("version > 0", name="ck_batches_version"),
        CheckConstraint(
            "opens_at IS NULL OR closes_at > opens_at", name="ck_batches_deadline"
        ),
    )
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    reference: Mapped[str] = mapped_column(String(50), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    shipping_method: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"))
    opens_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closes_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    estimated_arrival_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    procured_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    shipped_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    internal_note: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    campaigns: Mapped[list[MoqCampaign]] = relationship(
        back_populates="batch", lazy="raise"
    )


class MoqCampaign(TimestampMixin, Base):
    __tablename__ = "moq_campaigns"
    __table_args__ = (
        Index("ix_moq_campaigns_batch_id", "batch_id"),
        Index("ix_moq_campaigns_status", "status"),
        CheckConstraint("min_quantity > 0", name="ck_moq_min_quantity"),
        CheckConstraint("version > 0", name="ck_moq_version"),
        CheckConstraint("qualification_mode IN ('pooled','single_buyer')", name="ck_moq_qualification_mode"),
        CheckConstraint(
            "finalized_quantity IS NULL OR finalized_quantity >= 0",
            name="ck_moq_finalized_quantity",
        ),
        CheckConstraint(
            "status IN ('draft', 'open', 'successful', 'unsuccessful', 'cancelled')",
            name="ck_moq_status",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("procurement_batches.id")
    )
    name: Mapped[str] = mapped_column(String(150))
    description: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[str | None] = mapped_column(Text)
    min_quantity: Mapped[int] = mapped_column(Integer)
    qualification_mode: Mapped[str] = mapped_column(String(20), server_default=text("'pooled'"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'draft'"))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finalized_quantity: Mapped[int | None] = mapped_column(Integer)
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    batch: Mapped[ProcurementBatch] = relationship(
        back_populates="campaigns", lazy="raise"
    )


class ProcurementLine(TimestampMixin, Base):
    """Frozen supplier quantity for one offer in a finalized batch."""

    __tablename__ = "procurement_lines"
    __table_args__ = (
        UniqueConstraint("batch_id", "offer_id", name="uq_procurement_line_batch_offer"),
        Index("ix_procurement_lines_variant", "variant_id"),
        CheckConstraint("quantity > 0", name="ck_procurement_line_quantity"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("procurement_batches.id"))
    campaign_id: Mapped[UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("moq_campaigns.id"))
    offer_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_offers.id"))
    variant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_variants.id"))
    quantity: Mapped[int] = mapped_column(Integer)


class ProcurementReceipt(TimestampMixin, Base):
    """Cumulative supplier receipt; customer goods never enter available stock."""

    __tablename__ = "procurement_receipts"
    __table_args__ = (
        UniqueConstraint("batch_id", "variant_id", name="uq_procurement_receipt_batch_variant"),
        CheckConstraint("required_quantity > 0 AND received_quantity >= 0 AND received_quantity <= required_quantity", name="ck_procurement_receipt_quantities"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    batch_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("procurement_batches.id"))
    variant_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("product_variants.id"))
    required_quantity: Mapped[int] = mapped_column(Integer)
    received_quantity: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    requires_review: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
