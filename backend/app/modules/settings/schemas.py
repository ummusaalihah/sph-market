from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.notifications.models import EVENTS


class MessagingPreferences(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    enabled: bool = True
    name: str = Field(default="SPH Market", min_length=1, max_length=80)
    welcome: str = Field(
        default="Browse our products, place a preorder or join a group buy.",
        min_length=1,
        max_length=400,
    )
    handover: str = Field(
        default="We’ve received your message. You can send us more details here while you wait for a reply.",
        min_length=1,
        max_length=400,
    )
    hours: str = Field(default="", max_length=120)
    faq: str = Field(default="", max_length=300)
    paused_events: list[str] = Field(default_factory=list, max_length=len(EVENTS))

    @field_validator("paused_events")
    @classmethod
    def valid_events(cls, events: list[str]) -> list[str]:
        if set(events).difference(EVENTS) or len(set(events)) != len(events):
            raise ValueError("Invalid notification preference")
        return events


class SettingsPatch(BaseModel):
    messaging: MessagingPreferences | None = None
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
