import re

from pydantic import BaseModel, ConfigDict, field_validator


def normalize_phone(value: str) -> str:
    compact = re.sub(r"[\s().-]", "", value)
    if compact.startswith("0"):
        if not re.fullmatch(r"0[789][01]\d{8}", compact):
            raise ValueError("Invalid Nigerian phone number")
        compact = "+234" + compact[1:]
    elif compact.startswith("234"):
        compact = "+" + compact
    if not re.fullmatch(r"\+[1-9]\d{7,14}", compact):
        raise ValueError("Phone number must be in E.164 format")
    return compact


class CustomerContact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    full_name: str
    phone_number: str
    email: str
    whatsapp_consent: bool = False

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str) -> str:
        value = " ".join(value.split())
        if not 2 <= len(value) <= 150:
            raise ValueError("Full name must contain 2 to 150 characters")
        return value

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        return normalize_phone(value)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        value = value.strip().lower()
        if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
            raise ValueError("Invalid email address")
        return value


class CustomerPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str | None = None
    phone_number: str | None = None
    email: str | None = None
    whatsapp_consent: bool | None = None

    @field_validator("full_name")
    @classmethod
    def normalize_name(cls, value: str | None) -> str | None:
        return CustomerContact.normalize_name(value) if value is not None else None

    @field_validator("phone_number")
    @classmethod
    def validate_phone(cls, value: str | None) -> str | None:
        return normalize_phone(value) if value is not None else None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str | None) -> str | None:
        return CustomerContact.normalize_email(value) if value is not None else None
