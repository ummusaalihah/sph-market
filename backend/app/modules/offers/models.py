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
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class PurchaseOffer(TimestampMixin, Base):
    __tablename__ = "purchase_offers"
    __table_args__ = (
        CheckConstraint(
            "deleted_at IS NULL OR NOT is_active", name="ck_deleted_offer_inactive"
        ),
        Index("ix_purchase_offers_variant_id", "variant_id"),
        Index("ix_purchase_offers_batch_id", "batch_id"),
        Index("ix_purchase_offers_moq_campaign_id", "moq_campaign_id"),
        CheckConstraint(
            "(purchase_type = 'in_stock' AND batch_id IS NULL AND moq_campaign_id IS NULL) OR (purchase_type = 'preorder' AND batch_id IS NOT NULL AND moq_campaign_id IS NULL) OR (purchase_type = 'moq' AND batch_id IS NOT NULL AND moq_campaign_id IS NOT NULL)",
            name="ck_offer_associations",
        ),
        CheckConstraint(
            "pricing_mode IN ('fixed', 'dynamic')", name="ck_offer_pricing_mode"
        ),
        CheckConstraint(
            "selling_price >= 0 AND estimated_expenses >= 0 AND shipping_fee >= 0 AND (supplier_price IS NULL OR supplier_price >= 0) AND (markup_percentage IS NULL OR markup_percentage >= 0) AND (pending_price IS NULL OR pending_price >= 0)",
            name="ck_offer_money_nonnegative",
        ),
        CheckConstraint("min_order_quantity > 0", name="ck_offer_min_quantity"),
        CheckConstraint(
            "purchase_type != 'in_stock' OR shipping_fee = 0",
            name="ck_offer_in_stock_shipping",
        ),
    )
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    variant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("product_variants.id")
    )
    purchase_type: Mapped[str] = mapped_column(String(20))
    batch_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("procurement_batches.id")
    )
    moq_campaign_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("moq_campaigns.id")
    )
    selling_price: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    pricing_mode: Mapped[str] = mapped_column(
        String(10), server_default=text("'fixed'")
    )
    supplier_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    supplier_currency: Mapped[str | None] = mapped_column(String(3))
    estimated_expenses: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    markup_percentage: Mapped[Decimal | None] = mapped_column(Numeric(7, 2))
    shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    exchange_rate_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exchange_rates.id")
    )
    pending_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    pending_exchange_rate_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exchange_rates.id")
    )
    pending_pricing_snapshot: Mapped[dict | None] = mapped_column(JSONB)
    min_order_quantity: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("false"))
    price_updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("now()")
    )
    created_by: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"))
