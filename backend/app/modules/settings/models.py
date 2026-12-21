from datetime import datetime
from decimal import Decimal
from uuid import UUID

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Uuid,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class BusinessSettings(Base):
    __tablename__ = "business_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_business_settings_singleton"),
        CheckConstraint(
            "price_update_mode IN ('automatic', 'approval')",
            name="ck_business_settings_price_mode",
        ),
        CheckConstraint(
            "default_markup_percentage >= 0 AND exchange_rate_buffer_percentage >= 0",
            name="ck_business_settings_nonnegative",
        ),
        CheckConstraint(
            "rate_refresh_interval_minutes > 0 AND rate_max_age_minutes > 0 AND quote_validity_minutes > 0",
            name="ck_business_settings_intervals",
        ),
        CheckConstraint(
            "standard_refund_percentage BETWEEN 0 AND 100",
            name="ck_business_settings_refund",
        ),
        CheckConstraint(
            "preorder_deposit_percentage BETWEEN 50 AND 100",
            name="ck_business_settings_deposit",
        ),
    )
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    messaging: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    whatsapp_number: Mapped[str] = mapped_column(
        String(16), server_default="+2347047910399"
    )
    whatsapp_bot_number: Mapped[str] = mapped_column(
        String(16), server_default="+2347047910399"
    )
    support_email: Mapped[str] = mapped_column(
        String(254), server_default="support@sphmarket.com"
    )
    price_update_mode: Mapped[str] = mapped_column(String(20))
    default_markup_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    exchange_rate_buffer_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    rate_refresh_interval_minutes: Mapped[int] = mapped_column(Integer)
    rate_max_age_minutes: Mapped[int] = mapped_column(Integer)
    standard_refund_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    preorder_deposit_percentage: Mapped[Decimal] = mapped_column(Numeric(7, 2))
    quote_validity_minutes: Mapped[int] = mapped_column(Integer)
    updated_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id"), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
