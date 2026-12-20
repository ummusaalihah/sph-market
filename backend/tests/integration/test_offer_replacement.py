from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import ProductVariant
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.offers.service import activation_issue
from app.modules.orders.models import OrderItem
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_delete_replace_and_activate_without_changing_existing_order(m2_session):
    order, item, variant, payment = await pending_stock_order(m2_session)
    original = await m2_session.get(PurchaseOffer, item.offer_id)
    original.pending_price = Decimal(120)
    original.pending_pricing_snapshot = {"fingerprint": "old"}
    owner = await m2_session.scalar(
        select(User).options(selectinload(User.role).selectinload(Role.permissions))
    )
    owner.role.name = "worker"
    owner.role.permissions = [
        Permission(code=code)
        for code in (
            "offers.read",
            "offers.update",
            "offers.create",
            "offers.deactivate",
            "offers.activate",
            "products.read",
            "pricing.update",
            "pricing.approve",
        )
    ]
    await m2_session.commit()
    app = create_app(Settings(_env_file=None, jwt_secret="s" * 40))

    async def db():
        yield m2_session

    async def user():
        return owner

    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = user
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver/api/v1/"
    ) as c:
        path = f"admin/offers/{original.id}"
        body = {
            "variant_id": str(variant.id),
            "purchase_type": "in_stock",
            "min_order_quantity": 2,
        }
        assert (await c.delete(path)).status_code == 403
        owner.role.name = "owner"
        await m2_session.commit()
        assert (await c.post("admin/offers", json=body)).status_code == 409
        deleted = await c.delete(path)
        assert deleted.status_code == 200 and deleted.json()["deleted"]
        assert (await c.get(path)).status_code == 404
        assert (await c.delete(path)).status_code == 404
        assert (
            await c.patch(path + "/status", json={"is_active": True})
        ).status_code == 404
        assert (await c.patch(path, json={"min_order_quantity": 3})).status_code == 404
        price = {"pricing_mode": "fixed", "selling_price": "125.00"}
        assert (await c.patch(path + "/pricing", json=price)).status_code == 404
        assert (await c.get("admin/pricing/pending")).json() == []
        assert (await c.get("admin/offers")).json()["total"] == 0
        readiness = f"admin/products/{variant.product_id}/readiness"
        assert (await c.get(readiness)).json()["offer_count"] == 0
        assert original.deleted_at and not original.is_active
        assert await m2_session.scalar(
            select(AuditLog).where(
                AuditLog.action == "offers.delete",
                AuditLog.entity_id == str(original.id),
            )
        )
        created = await c.post("admin/offers", json=body)
        assert created.status_code == 201 and UUID(created.json()["id"]) != original.id
        new = "admin/offers/" + created.json()["id"]
        assert (await c.post("admin/offers", json=body)).status_code == 409

        async def blocked(reason):
            detail = (await c.get(new)).json()
            response = await c.patch(new + "/status", json={"is_active": True})
            assert response.status_code == 409
            assert (
                reason
                in detail["activation_issue"]
                == response.json()["error"]["message"]
            )

        await blocked("selling price")
        preview = (await c.post(new + "/price-preview", json=price)).json()
        proof = {"expected_fingerprint": preview["fingerprint"]}
        assert (
            await c.patch(new + "/pricing", json={**price, **proof})
        ).status_code == 200
        await blocked("pending price")
        assert (await c.post(new + "/pricing/approve", json=proof)).status_code == 200
        await blocked("minimum of 2")
        variant.stock_quantity = 3
        await m2_session.commit()
        assert (
            await c.patch(new + "/status", json={"is_active": True})
        ).status_code == 200
        offers = (await c.get("admin/offers")).json()
        assert offers["total"] == 1 and offers["items"][0]["activation_issue"] is None
        assert (await c.get(readiness)).json()["eligible_offer_count"] == 1
        await m2_session.refresh(item)
        assert item.offer_id == original.id and item.unit_price == Decimal(100)
        assert (
            await m2_session.scalar(
                select(OrderItem.offer_id).where(OrderItem.order_id == order.id)
            )
            == original.id
        )
        assert payment.order_id == order.id and payment.amount == Decimal(100)
        assert variant.stock_quantity == 3


async def test_activation_identifies_procurement_blockers():
    now = datetime.now(UTC)
    variant = ProductVariant(is_active=False)
    batch = ProcurementBatch(
        id=UUID(int=1), status="draft", closes_at=now + timedelta(days=1)
    )
    campaign = MoqCampaign(batch_id=batch.id, status="draft")
    offer = PurchaseOffer(purchase_type="moq", selling_price=Decimal(150))

    def reason():
        return activation_issue(offer, variant, batch, campaign)

    assert "variant" in reason()
    variant.is_active = True
    assert "Open the procurement batch" in reason()
    batch.status = "open"
    assert "Open the MOQ campaign" in reason()
    campaign.status = "open"
    assert reason() is None
    batch.closes_at = now - timedelta(minutes=1)
    assert "closed" in reason()
