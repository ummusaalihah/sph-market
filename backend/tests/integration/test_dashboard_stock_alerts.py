from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from app.modules.catalogue.models import Product, ProductVariant
from app.modules.offers.models import PurchaseOffer
from app.modules.procurement.models import ProcurementBatch
from app.modules.reporting.service import dashboard_overview
from tests.integration.test_refunds_rollovers_m7 import seed_order

pytest_plugins = ("tests.integration.test_procurement_summary_v3",)


@pytest.mark.asyncio
async def test_dashboard_stock_alerts_exclude_preorder_only_variants(summary_session):
    session = summary_session
    owner, _, _ = await seed_order(session, purchase_type="in_stock")
    now = datetime.now(UTC)
    batch = ProcurementBatch(
        reference=f"B-{uuid4().hex[:8]}", name="Future batch", shipping_method="air",
        status="open", closes_at=now + timedelta(days=7), created_by=owner.id,
    )
    product = Product(name="Mixed product", slug=f"mixed-{uuid4().hex[:8]}", is_active=True, created_by=owner.id)
    stock = ProductVariant(product=product, name="Stock", sku=f"ST-{uuid4().hex[:8]}", attributes={"kind": "stock"}, stock_quantity=0)
    preorder = ProductVariant(product=product, name="Preorder", sku=f"PR-{uuid4().hex[:8]}", attributes={"kind": "preorder"}, stock_quantity=0)
    session.add_all([batch, stock, preorder])
    await session.flush()
    session.add_all([
        PurchaseOffer(variant_id=stock.id, purchase_type="in_stock", selling_price=Decimal("100.00"), is_active=True, created_by=owner.id),
        PurchaseOffer(variant_id=preorder.id, purchase_type="preorder", batch_id=batch.id, selling_price=Decimal("100.00"), is_active=True, created_by=owner.id),
    ])
    await session.flush()
    result = await dashboard_overview(session, now - timedelta(days=1), now + timedelta(days=1))
    assert result["out_of_stock_variants"] == 1
