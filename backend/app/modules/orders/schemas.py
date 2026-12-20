from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.modules.customers.schemas import CustomerContact


class CheckoutItem(BaseModel):
    model_config = ConfigDict(extra="forbid")
    offer_id: UUID
    quantity: int = Field(gt=0, le=10000)


class QuoteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[CheckoutItem] = Field(min_length=1, max_length=100)
    fulfilment_method: Literal["pickup", "delivery"]


class Acceptance(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    agreed: bool
    terms: str = Field(min_length=64, max_length=64)
    refunds: str = Field(min_length=64, max_length=64)


class OrderRequest(BaseModel):
    acceptance: Acceptance | None = None
    model_config = ConfigDict(extra="forbid")
    quote_token: str = Field(min_length=20, max_length=100000)
    selected_groups: list[str] = Field(min_length=1, max_length=100)
    customer: CustomerContact
    idempotency_key: str = Field(
        min_length=8, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$"
    )
    customer_note: str | None = Field(default=None, max_length=2000)
