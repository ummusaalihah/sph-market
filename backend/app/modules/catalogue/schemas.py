from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CategoryCreate(Input):
    name: str = Field(min_length=1, max_length=100)
    slug: str = Field(pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120)
    description: str | None = None


class CategoryPatch(Input):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    slug: str | None = Field(
        default=None, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$", max_length=120
    )
    description: str | None = None
    is_active: bool | None = None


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
    alt_text: str | None = Field(default=None, max_length=255)
    sort_order: int | None = Field(default=None, ge=0)


class ImageReorder(Input):
    image_ids: list[UUID] = Field(min_length=1)
