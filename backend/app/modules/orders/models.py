from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class CheckoutRequest(TimestampMixin, Base):
    __tablename__ = "checkout_requests"
    __table_args__ = (
        UniqueConstraint(
            "scope", "idempotency_key", name="uq_checkout_request_scope_key"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    scope: Mapped[str] = mapped_column(String(20))
    idempotency_key: Mapped[str] = mapped_column(String(100))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSONB)


class Order(TimestampMixin, Base):
    __tablename__ = "orders"
    guest_digest: Mapped[str | None] = mapped_column(String(64), index=True)
    accepted_documents: Mapped[dict | None] = mapped_column(JSONB, deferred=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    messaging_allowed: Mapped[bool | None]
    __table_args__ = (
        UniqueConstraint("reference", name="uq_orders_reference"),
        UniqueConstraint(
            "idempotency_scope", "idempotency_key", name="uq_orders_idempotency"
        ),
        Index("ix_orders_customer_id", "customer_id"),
        Index("ix_orders_batch_id", "batch_id"),
        Index("ix_orders_moq_campaign_id", "moq_campaign_id"),
        Index("ix_orders_status_created_at", "status", "created_at"),
        CheckConstraint(
            "subtotal >= 0 AND shipping_total >= 0 AND total_amount = subtotal + shipping_total",
            name="ck_orders_totals",
        ),
        CheckConstraint(
            "required_deposit_percentage BETWEEN 0 AND 100 AND refund_percentage BETWEEN 0 AND 100",
            name="ck_orders_percentages",
        ),
        CheckConstraint(
            "version > 0 AND financial_version > 0", name="ck_orders_versions"
        ),
        CheckConstraint(
            "(purchase_type = 'in_stock' AND batch_id IS NULL AND moq_campaign_id IS NULL) OR (purchase_type = 'preorder' AND batch_id IS NOT NULL AND moq_campaign_id IS NULL) OR (purchase_type = 'moq' AND batch_id IS NOT NULL AND moq_campaign_id IS NOT NULL)",
            name="ck_orders_associations",
        ),
        CheckConstraint(
            "status IN ('pending','confirmed','procured','in_transit','ready','completed','cancelled','expired','awaiting_moq_resolution','rolled_over')",
            name="ck_orders_status",
        ),
        CheckConstraint(
            "source IN ('web','whatsapp','manual')", name="ck_orders_source"
        ),
        CheckConstraint(
            "fulfilment_method IN ('pickup','delivery')", name="ck_orders_fulfilment"
        ),
        CheckConstraint("currency = 'NGN'", name="ck_orders_currency"),
        CheckConstraint(
            "cancellation_initiator IS NULL OR cancellation_initiator IN ('customer','business')",
            name="ck_orders_cancellation_initiator",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    reference: Mapped[str] = mapped_column(String(32), nullable=False)
    customer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("customers.id")
    )
    batch_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("procurement_batches.id")
    )
    moq_campaign_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("moq_campaigns.id")
    )
    purchase_type: Mapped[str] = mapped_column(String(20))
    source: Mapped[str] = mapped_column(String(20))
    status: Mapped[str] = mapped_column(String(30), server_default=text("'pending'"))
    fulfilment_method: Mapped[str] = mapped_column(String(20))
    currency: Mapped[str] = mapped_column(String(3), server_default=text("'NGN'"))
    subtotal: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    shipping_total: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    total_amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    required_deposit_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    refund_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    refund_terms_snapshot: Mapped[str | None] = mapped_column(Text)
    customer_name: Mapped[str] = mapped_column(String(150))
    customer_phone: Mapped[str] = mapped_column(String(16))
    customer_email: Mapped[str] = mapped_column(String(254))
    customer_note: Mapped[str | None] = mapped_column(Text)
    internal_note: Mapped[str | None] = mapped_column(Text)
    idempotency_key: Mapped[str] = mapped_column(String(100))
    idempotency_scope: Mapped[str] = mapped_column(String(150))
    request_fingerprint: Mapped[str] = mapped_column(String(64))
    quote_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expired_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    procurement_qualified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancellation_reason: Mapped[str | None] = mapped_column(Text)
    cancellation_initiator: Mapped[str | None] = mapped_column(String(20))
    created_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    version: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    financial_version: Mapped[int] = mapped_column(Integer, server_default=text("1"))


class OrderItem(TimestampMixin, Base):
    __tablename__ = "order_items"
    __table_args__ = (
        UniqueConstraint("order_id", "offer_id", name="uq_order_items_offer"),
        Index("ix_order_items_order_id", "order_id"),
        Index("ix_order_items_variant_id", "variant_id"),
        Index("ix_order_items_offer_id", "offer_id"),
        CheckConstraint("quantity > 0", name="ck_order_items_quantity"),
        CheckConstraint(
            "unit_price >= 0 AND unit_shipping_fee >= 0 AND (estimated_unit_cost IS NULL OR estimated_unit_cost >= 0)",
            name="ck_order_items_money",
        ),
        CheckConstraint(
            "reservation_status IN ('not_required','reserved','committed','released')",
            name="ck_order_items_reservation",
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    order_id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("orders.id"))
    variant_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("product_variants.id")
    )
    offer_id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("purchase_offers.id")
    )
    product_name: Mapped[str] = mapped_column(String(200))
    variant_name: Mapped[str] = mapped_column(String(200))
    variant_attributes: Mapped[dict] = mapped_column(JSONB)
    sku: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(Integer)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    unit_shipping_fee: Mapped[Decimal] = mapped_column(
        Numeric(14, 2), server_default=text("0")
    )
    exchange_rate_id: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("exchange_rates.id")
    )
    estimated_unit_cost: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    reservation_status: Mapped[str] = mapped_column(
        String(20), server_default=text("'not_required'")
    )


class PublicRateLimit(Base):
    __tablename__ = "public_rate_limits"
    __table_args__ = (
        CheckConstraint("request_count > 0", name="ck_public_rate_limit_count"),
        Index("ix_public_rate_limits_expires_at", "expires_at"),
    )

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    request_count: Mapped[int] = mapped_column(Integer)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
