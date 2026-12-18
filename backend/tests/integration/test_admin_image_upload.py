from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO
from uuid import UUID, uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from PIL import Image
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.catalogue.image_storage import MAX_IMAGE_BYTES, validate_image
from app.modules.catalogue.models import ProductVariant
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.offers.models import PurchaseOffer

pytest_plugins = ("tests.integration.m2_fixtures",)


class FakeImageStore:
    def __init__(self):
        self.uploaded = []
        self.deleted = []

    def public_url(self, key):
        return f"https://images.example.test/{key}"

    async def put(self, key, data, content_type):
        self.uploaded.append((key, data, content_type))

    async def delete(self, key):
        self.deleted.append(key)


@pytest.mark.asyncio
async def test_draft_product_image_upload_and_removal(m2_session):
    reader = User(
        id=uuid4(),
        full_name="Catalogue owner",
        username="image-owner",
        email="image-owner@example.test",
        password_hash="unused",
        role=Role(
            name="image-owner",
            permissions=[
                Permission(code="products.create"),
                Permission(code="products.read"),
                Permission(code="products.publish"),
                Permission(code="variants.manage"),
                Permission(code="product_images.manage"),
            ],
        ),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(reader)
    await m2_session.flush()
    reader_id = reader.id
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )
    store = FakeImageStore()
    app.state.image_store = store

    async def db_override():
        yield m2_session

    async def user_override():
        return await m2_session.scalar(
            select(User)
            .options(selectinload(User.role).selectinload(Role.permissions))
            .where(User.id == reader_id)
        )

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        product = await client.post(
            "/api/v1/admin/products", json={"name": "Camera", "slug": "camera"}
        )
        assert product.status_code == 201, product.text
        product_id = product.json()["id"]
        variant = await client.post(
            f"/api/v1/admin/products/{product_id}/variants",
            json={
                "name": "Blue",
                "sku": "CAMERA-BLUE",
                "attributes": {"color": "blue"},
            },
        )
        assert variant.status_code == 201, variant.text
        variant_id = variant.json()["id"]
        image_data = BytesIO()
        Image.new("RGB", (1, 1), "blue").save(image_data, "PNG")
        png = image_data.getvalue()
        uploaded = await client.post(
            f"/api/v1/admin/products/{product_id}/images/upload",
            files={"file": ("ignored-name.png", png, "image/png")},
            data={
                "alt_text": "Camera front",
                "sort_order": "2",
                "variant_id": variant_id,
            },
        )
        assert uploaded.status_code == 201, uploaded.text
        image = uploaded.json()
        assert image["image_url"].startswith("https://images.example.test/products/")
        assert image["storage_key"].endswith(".png")
        assert image["variant_id"] == variant_id
        assert image["sort_order"] == 2
        assert store.uploaded == [(image["storage_key"], png, "image/png")]
        draft = await client.get(f"/api/v1/admin/products/{product_id}")
        assert draft.status_code == 200
        assert draft.json()["is_active"] is False
        assert [row["id"] for row in draft.json()["images"]] == [image["id"]]
        assert [row["id"] for row in draft.json()["variants"]] == [variant_id]
        stock_variant = await m2_session.get(ProductVariant, UUID(variant_id))
        stock_variant.stock_quantity = 1
        m2_session.add(
            PurchaseOffer(
                variant_id=stock_variant.id,
                purchase_type="in_stock",
                selling_price=Decimal("100.00"),
                shipping_fee=Decimal(0),
                is_active=True,
                created_by=reader_id,
            )
        )
        await m2_session.flush()
        published = await client.patch(
            f"/api/v1/admin/products/{product_id}/status", json={"is_active": True}
        )
        assert published.status_code == 200, published.text
        public = await client.get("/api/v1/products/camera")
        assert public.status_code == 200, public.text
        assert [row["variant_id"] for row in public.json()["images"]] == [variant_id]

        bad_type = await client.post(
            f"/api/v1/admin/products/{product_id}/images/upload",
            files={"file": ("script.svg", b"<svg></svg>", "image/svg+xml")},
        )
        assert bad_type.status_code == 422
        oversized = await client.post(
            f"/api/v1/admin/products/{product_id}/images/upload",
            files={"file": ("huge.png", png + b"x" * MAX_IMAGE_BYTES, "image/png")},
        )
        assert oversized.status_code == 413
        assert len(store.uploaded) == 1

        deleted = await client.delete(f"/api/v1/admin/images/{image['id']}")
        assert deleted.status_code == 204, deleted.text
        assert store.deleted == [image["storage_key"]]
        app.state.image_store = None
        unconfigured = await client.post(
            f"/api/v1/admin/products/{product_id}/images/upload",
            files={"file": ("photo.png", png, "image/png")},
        )
        assert unconfigured.status_code == 503


def test_image_type_validation_rejects_spoofed_content():
    with pytest.raises(ValueError):
        validate_image(b"<script>alert(1)</script>", "image/png")
