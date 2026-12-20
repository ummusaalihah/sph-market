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
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import CreatedAtMixin


class CurrencySettings(Base):
    __tablename__ = "currency_settings"
    __table_args__ = (
        CheckConstraint(
            "update_mode IN ('manual', 'automatic')", name="ck_currency_update_mode"
        ),
    )
    revision: Mapped[int] = mapped_column(Integer, server_default=text("1"))
    next_refresh_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(80))
    failures: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    currency_code: Mapped[str] = mapped_column(String(3), primary_key=True)
    update_mode: Mapped[str] = mapped_column(
        String(10), server_default=text("'manual'")
    )
    updated_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ExchangeRate(CreatedAtMixin, Base):
    __tablename__ = "exchange_rates"
    __table_args__ = (
        CheckConstraint("rate > 0", name="ck_exchange_rate_positive"),
        CheckConstraint(
            "source_type IN ('manual', 'automatic')", name="ck_exchange_source_type"
        ),
        CheckConstraint("quote_currency = 'NGN'", name="ck_exchange_quote_ngn"),
        CheckConstraint(
            "source_type != 'manual' OR created_by IS NOT NULL",
            name="ck_exchange_manual_creator",
        ),
        Index(
            "uq_exchange_active_pair",
            "base_currency",
            "quote_currency",
            unique=True,
            postgresql_where=text("is_active"),
        ),
    )
    id: Mapped[UUID] = mapped_column(
        Uuid(as_uuid=True), primary_key=True, default=uuid4
    )
    base_currency: Mapped[str] = mapped_column(
        String(3), ForeignKey("currency_settings.currency_code")
    )
    quote_currency: Mapped[str] = mapped_column(String(3), server_default=text("'NGN'"))
    rate: Mapped[Decimal] = mapped_column(Numeric(20, 8))
    source: Mapped[str] = mapped_column(String(100))
    source_type: Mapped[str] = mapped_column(String(10))
    is_active: Mapped[bool] = mapped_column(Boolean, server_default=text("true"))
    effective_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[UUID | None] = mapped_column(
        Uuid(as_uuid=True), ForeignKey("users.id")
    )
