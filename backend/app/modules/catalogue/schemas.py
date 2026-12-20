from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryFields(Input):
    image_url: str | None = Field(None, pattern=r"^https://[^\s]+$", max_length=2048)
    parent_id: UUID | None = None
    featured: bool = False
    sort_order: int = Field(0, ge=0, le=1000000)
    seo_title: str | None = Field(None, max_length=150)
    seo_description: str | None = Field(None, max_length=320)

    @field_validator("image_url")
    @classmethod
    def public_image(cls, value):
        if value:
            parsed = urlsplit(value)
            if (
                not parsed.hostname
                or parsed.username
                or parsed.password
                or parsed.query
                or parsed.fragment
                or "\\" in value
            ):
                raise ValueError(
                    "Use a public HTTPS image without credentials or query parameters"
                )
        return value


class CategoryCreate(CategoryFields):
    is_active: bool = True
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)
    description: str | None = None


class CategoryPatch(CategoryFields):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    slug: str | None = Field(
        default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120
    )
    description: str | None = None
    is_active: bool | None = None

    @field_validator("name", "slug", "is_active")
    @classmethod
    def required_if_present(cls, value):
        if value is None:
            raise ValueError("This field cannot be empty")
        return value


class ProductCreate(Input):
    name: str = Field(min_length=1, max_length=200)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=250)
    category_id: UUID | None = None
    description: str | None = None


class ProductPatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    slug: str | None = Field(
        default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=250
    )
    category_id: UUID | None = None
    description: str | None = None


class ProductStatus(Input):
    is_active: bool


class VariantCreate(Input):
    sku: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    attributes: dict[str, str] = Field(default_factory=dict)

    @field_validator("attributes")
    @classmethod
    def normalize_attributes(cls, value: dict[str, str]) -> dict[str, str]:
        normalized = {
            key.strip().lower(): item.strip().lower() for key, item in value.items()
        }
        if (
            not all(normalized)
            or not all(normalized.values())
            or len(normalized) != len(value)
        ):
            raise ValueError("Attributes must have distinct nonempty names and values")
        return normalized


class VariantPatch(Input):
    sku: str | None = Field(default=None, min_length=1, max_length=100)
    name: str | None = Field(default=None, min_length=1, max_length=200)
    attributes: dict[str, str] | None = None
    is_active: bool | None = None

    @field_validator("attributes")
    @classmethod
    def normalize_attributes(
        cls, value: dict[str, str] | None
    ) -> dict[str, str] | None:
        if value is None:
            raise ValueError("Attributes cannot be null")
        return VariantCreate.normalize_attributes(value)


class ImageCreate(Input):
    image_url: str = Field(min_length=1)
    storage_key: str = Field(min_length=1)
    variant_id: UUID | None = None
    alt_text: str | None = Field(default=None, max_length=255)
    sort_order: int = Field(default=0, ge=0)


class ImagePatch(Input):
    variant_id: UUID | None = None
    alt_text: str | None = Field(default=None, max_length=255)
    sort_order: int | None = Field(default=None, ge=0)


class ImageReorder(Input):
    image_ids: list[UUID] = Field(min_length=1)
