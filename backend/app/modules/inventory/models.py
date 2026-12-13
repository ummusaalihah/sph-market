from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class IncomingStock(TimestampMixin, Base):
    __tablename__ = "incoming_stock"
    __table_args__ = (
        UniqueConstraint("variant_id", "batch_id", name="uq_incoming_variant_batch"),
        Index("ix_incoming_stock_variant_id", "variant_id"),
        Index("ix_incoming_stock_batch_id", "batch_id"),
        CheckConstraint(
            "expected_quantity > 0 AND received_quantity >= 0 AND received_quantity <= expected_quantity",
            name="ck_incoming_quantities",
        ),
        CheckConstraint(
            "status IN ('expected', 'partially_received', 'received', 'cancelled')",
            name="ck_incoming_status",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    variant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("product_variants.id")
    )
    batch_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("procurement_batches.id")
    )
    expected_quantity: Mapped[int] = mapped_column(Integer)
    received_quantity: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    status: Mapped[str] = mapped_column(String(20), server_default=text("'expected'"))
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
