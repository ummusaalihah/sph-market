from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class SettingsPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    whatsapp_number: str | None = Field(default=None, pattern=r"^\+?[1-9][0-9]{7,14}$")
    whatsapp_bot_number: str | None = Field(
        default=None, pattern=r"^(\+?[1-9][0-9]{7,14})?$"
    )
    support_email: str | None = Field(
        default=None,
        max_length=254,
        pattern=r"^[a-zA-Z0-9_+-]+(\.[a-zA-Z0-9_+-]+)*@([a-zA-Z0-9]([a-zA-Z0-9-]*[a-zA-Z0-9])?\.)+[a-zA-Z]{2,}$",
    )
    price_update_mode: str | None = Field(
        default=None, pattern="^(automatic|approval)$"
    )
    default_markup_percentage: Decimal | None = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )
    exchange_rate_buffer_percentage: Decimal | None = Field(
        default=None, ge=0, max_digits=7, decimal_places=2
    )
    rate_refresh_interval_minutes: int | None = Field(default=None, gt=0)
    rate_max_age_minutes: int | None = Field(default=None, gt=0)
    standard_refund_percentage: Decimal | None = Field(
        default=None, ge=0, le=100, decimal_places=2
    )
    preorder_deposit_percentage: Decimal | None = Field(
        default=None, ge=50, le=100, decimal_places=2
    )
    quote_validity_minutes: int | None = Field(default=None, gt=0)
