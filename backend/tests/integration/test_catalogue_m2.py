from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_catalogue_draft_lifecycle_and_audit(m2_session):
    db_session = m2_session
    app = create_app(Settings(database_url="", test_database_url="", _env_file=None))
    role = Role(
        name="owner",
        is_system_role=True,
        permissions=[
            Permission(code=code)
            for code in (
                "categories.manage",
                "products.create",
                "products.read",
                "products.update",
                "products.publish",
                "variants.manage",
                "product_images.manage",
                "settings.read",
                "settings.update",
            )
        ],
    )
    user = User(
        id=uuid4(),
        full_name="Owner",
        username="m2owner",
        email="m2@example.com",
        password_hash="unused",
        role=role,
        password_changed_at=__import__("datetime").datetime.now(
            __import__("datetime").UTC
        ),
    )
    db_session.add(user)
    await db_session.flush()

    async def session_override():
        yield db_session

    async def user_override():
        return user

    app.dependency_overrides[get_db] = session_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=True),
        base_url="http://testserver",
    ) as client:
        category = await client.post(
            "/api/v1/admin/categories", json={"name": "Phones", "slug": "phones"}
        )
        assert category.status_code == 201, category.text
        product = await client.post(
            "/api/v1/admin/products",
            json={
                "name": "Phone",
                "slug": "phone",
                "category_id": category.json()["id"],
            },
        )
        assert product.status_code == 201, product.text
        product_id = product.json()["id"]
        assert product.json()["is_active"] is False
        variant = await client.post(
            f"/api/v1/admin/products/{product_id}/variants",
            json={
                "sku": "PHONE-BLK",
                "name": "Black",
                "attributes": {"color": "black"},
            },
        )
        assert variant.status_code == 201, variant.text
        duplicate_variant = await client.post(
            f"/api/v1/admin/products/{product_id}/variants",
            json={
                "sku": "PHONE-OTHER",
                "name": "Same attributes",
                "attributes": {"color": "black"},
            },
        )
        assert duplicate_variant.status_code == 409
        image = await client.post(
            f"/api/v1/admin/products/{product_id}/images",
            json={
                "image_url": "https://example.invalid/phone.jpg",
                "storage_key": "phone.jpg",
                "variant_id": variant.json()["id"],
            },
        )
        assert image.status_code == 201, image.text
        assert (
            await client.patch(
                f"/api/v1/admin/images/{image.json()['id']}", json={"sort_order": 2}
            )
        ).json()["sort_order"] == 2
        assert (
            await client.delete(f"/api/v1/admin/images/{image.json()['id']}")
        ).status_code == 204
        assert (
            await client.get("/api/v1/products?search=Phone&limit=10&offset=0")
        ).json()["total"] == 0
        assert (
            await client.patch(
                f"/api/v1/admin/products/{product_id}/status", json={"is_active": True}
            )
        ).status_code == 409
        updated = await client.patch(
            f"/api/v1/admin/products/{product_id}", json={"name": "New Phone"}
        )
        assert updated.json()["name"] == "New Phone"
        settings_response = await client.patch(
            "/api/v1/admin/settings", json={"quote_validity_minutes": 20}
        )
        assert settings_response.status_code == 200, settings_response.text
        assert settings_response.json()["quote_validity_minutes"] == 20
        assert (
            await client.patch(
                "/api/v1/admin/settings", json={"preorder_deposit_percentage": 49}
            )
        ).status_code == 422
        assert (
            "rate_max_age_minutes"
            not in (await client.get("/api/v1/settings/checkout")).json()
        )
        assert (
            await client.post(
                "/api/v1/admin/products", json={"name": "Duplicate", "slug": "phone"}
            )
        ).status_code == 409
        user.role = Role(name="worker", permissions=[])
        assert (
            await client.patch(
                "/api/v1/admin/settings", json={"quote_validity_minutes": 30}
            )
        ).status_code == 403
        logs = (
            (
                await db_session.execute(
                    select(AuditLog).where(AuditLog.entity_id == product_id)
                )
            )
            .scalars()
            .all()
        )
        assert {entry.action for entry in logs} >= {
            "products.create",
            "products.update",
        }
