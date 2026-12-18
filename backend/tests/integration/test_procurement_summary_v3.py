"""Supplier summary checks in a schema owned by this test only."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4
from zipfile import ZipFile

import pytest
import pytest_asyncio
from sqlalchemy import insert, text
from sqlalchemy.ext.asyncio import AsyncSession

import app.db.models  # noqa: F401
from app.core.exceptions import ConflictError
from app.db.base import Base
from app.modules.catalogue.models import Product, ProductImage, ProductVariant
from app.modules.catalogue.router import (
    admin_products,
    product_readiness,
    reorder_images,
)
from app.modules.catalogue.schemas import ImageReorder
from app.modules.customers.models import Customer
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
from app.modules.procurement.router import batch_items, batch_offers
from app.modules.procurement.router import campaigns as list_campaigns
from app.modules.reporting.router import _supplier_export
from app.modules.reporting.service import (
    cash_refund_series,
    lagos_date_bounds,
    procurement_summary,
)
from app.modules.settings.models import BusinessSettings
from tests.integration.test_refunds_rollovers_m7 import seed_order


@pytest_asyncio.fixture
async def summary_session(db_engine):
    schema = f"codex_summary_{uuid4().hex[:12]}"
    async with db_engine.connect() as connection:
        await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await connection.execute(text(f'SET search_path TO "{schema}"'))
        try:
            await connection.run_sync(Base.metadata.create_all)
            await connection.execute(insert(BusinessSettings).values(id=1, price_update_mode="approval", default_markup_percentage=0, exchange_rate_buffer_percentage=0, rate_refresh_interval_minutes=60, rate_max_age_minutes=120, standard_refund_percentage=90, preorder_deposit_percentage=50, quote_validity_minutes=15))
            await connection.commit()
            async with AsyncSession(bind=connection, expire_on_commit=False) as session:
                yield session
        finally:
            await connection.rollback()
            await connection.execute(text("SET search_path TO public"))
            await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await connection.commit()


@pytest.mark.asyncio
async def test_summary_groups_customers_by_variant_and_preserves_frozen_quantities(summary_session):
    session = summary_session
    now = datetime.now(UTC)
    owner, customer, _ = await seed_order(session, purchase_type="in_stock")
    batch = ProcurementBatch(reference=f"B-{uuid4().hex[:8]}", name="Supplier batch", shipping_method="air", status="open", closes_at=now + timedelta(days=2), created_by=owner.id)
    session.add(batch)
    await session.flush()
    first = Order(reference=uuid4().hex.upper(), customer_id=customer.id, batch_id=batch.id, purchase_type="preorder", source="web", status="confirmed", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("500.00"), shipping_total=Decimal(0), total_amount=Decimal("500.00"), required_deposit_percentage=Decimal(50), refund_percentage=Decimal(90), customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key=uuid4().hex, idempotency_scope="web", request_fingerprint="a" * 64, quote_expires_at=now + timedelta(hours=1))
    session.add(first)
    await session.flush()
    product = Product(name="Canvas bag", slug=f"canvas-{uuid4().hex[:8]}", is_active=True, created_by=owner.id)
    black = ProductVariant(product=product, sku=f"BLACK-{uuid4().hex[:8]}", name="Black", attributes={"color": "black"}, stock_quantity=0)
    brown = ProductVariant(product=product, sku=f"BROWN-{uuid4().hex[:8]}", name="Brown", attributes={"color": "brown"}, stock_quantity=0)
    session.add_all([black, brown])
    await session.flush()
    offer_black = PurchaseOffer(variant_id=black.id, purchase_type="preorder", batch_id=batch.id, selling_price=Decimal("100.00"), is_active=True, created_by=owner.id)
    offer_brown = PurchaseOffer(variant_id=brown.id, purchase_type="preorder", batch_id=batch.id, selling_price=Decimal("100.00"), is_active=True, created_by=owner.id)
    session.add_all([offer_black, offer_brown])
    await session.flush()
    catalogue = await admin_products(search=product.name, limit=20, offset=0, session=session, user=owner)
    assert catalogue["items"][0]["variant_count"] == 2
    assert catalogue["items"][0]["offer_types"] == ["preorder"]
    assert catalogue["items"][0]["price_min"] == "100.00"
    assert (await product_readiness(product.id, session=session, user=owner))["ready"] is True
    second_customer = Customer(full_name="Second buyer", phone_number="+2348031234568", email="second@example.test")
    session.add(second_customer)
    await session.flush()
    second = Order(reference=uuid4().hex.upper(), customer_id=second_customer.id, batch_id=batch.id, purchase_type="preorder", source="web", status="confirmed", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("500.00"), shipping_total=Decimal(0), total_amount=Decimal("500.00"), required_deposit_percentage=Decimal(50), refund_percentage=Decimal(90), customer_name=second_customer.full_name, customer_phone=second_customer.phone_number, customer_email=second_customer.email, idempotency_key=uuid4().hex, idempotency_scope="web", request_fingerprint="b" * 64, quote_expires_at=now + timedelta(hours=1))
    session.add(second)
    await session.flush()
    session.add_all([
        OrderItem(order_id=first.id, variant_id=black.id, offer_id=offer_black.id, product_name=product.name, variant_name=black.name, variant_attributes=black.attributes, sku=black.sku, quantity=2, unit_price=Decimal("100.00"), unit_shipping_fee=Decimal(0)),
        OrderItem(order_id=first.id, variant_id=brown.id, offer_id=offer_brown.id, product_name=product.name, variant_name=brown.name, variant_attributes=brown.attributes, sku=brown.sku, quantity=1, unit_price=Decimal("100.00"), unit_shipping_fee=Decimal(0)),
        OrderItem(order_id=second.id, variant_id=black.id, offer_id=offer_black.id, product_name=product.name, variant_name=black.name, variant_attributes=black.attributes, sku=black.sku, quantity=5, unit_price=Decimal("100.00"), unit_shipping_fee=Decimal(0)),
        Payment(order_id=first.id, reference=f"PAY-{uuid4().hex[:8]}", provider="mock", amount=Decimal("250.00"), currency="NGN", actual_received_amount=Decimal("250.00"), actual_received_currency="NGN", applied_amount=Decimal("250.00"), financial_version=1, checkout_email=first.customer_email, status="successful", paid_at=now, verified_at=now, applied_at=now, provider_transaction_id=f"txn-{uuid4().hex[:8]}"),
    ])
    await session.flush()
    open_report = await procurement_summary(session, batch.id)
    assert open_report["totals"] == {"products": 1, "variants": 2, "ordered_units": 8, "payment_qualified_units": 3, "pending_units": 5, "final_units": 0, "received_units": 0}
    assert all(row["final_units"] is None for row in open_report["items"])
    batch.status = "closed"
    assert (await product_readiness(product.id, session=session, user=owner))["ready"] is False
    first.procurement_qualified_at = now
    session.add_all([
        ProcurementLine(batch_id=batch.id, offer_id=offer_black.id, variant_id=black.id, quantity=2),
        ProcurementLine(batch_id=batch.id, offer_id=offer_brown.id, variant_id=brown.id, quantity=1),
        ProcurementReceipt(batch_id=batch.id, variant_id=black.id, required_quantity=2, received_quantity=1, requires_review=False),
    ])
    await session.flush()
    closed_report = await procurement_summary(session, batch.id)
    assert closed_report["totals"] == {"products": 1, "variants": 2, "ordered_units": 8, "payment_qualified_units": 3, "pending_units": 5, "final_units": 3, "received_units": 1}
    assert {(row["variant_name"], row["final_units"]) for row in closed_report["items"]} == {("Black", 2), ("Brown", 1)}
    linked_offers = await batch_offers(batch.id, session=session, user=owner)
    assert {(row["product_name"], row["variant_name"], row["purchase_type"]) for row in linked_offers} == {(product.name, black.name, "preorder"), (product.name, brown.name, "preorder")}
    arrival_view = await batch_items(batch.id, session=session, user=owner)
    assert {(row["product_name"], row["variant_name"], row["sku"]) for row in arrival_view["items"]} == {(product.name, black.name, black.sku), (product.name, brown.name, brown.sku)}
    filtered = await procurement_summary(session, batch.id, search="brown")
    assert filtered["totals"]["final_units"] == 1
    assert [row["variant_name"] for row in filtered["items"]] == ["Brown"]
    csv_export = await _supplier_export(session, batch.id, None, "brown", "csv")
    csv_text = csv_export.body.decode("utf-8-sig")
    assert "Brown" in csv_text and "Black" not in csv_text
    xlsx_export = await _supplier_export(session, batch.id, None, "brown", "xlsx")
    with ZipFile(BytesIO(xlsx_export.body)) as workbook:
        sheet = workbook.read("xl/worksheets/sheet1.xml").decode()
    assert "Brown" in sheet and "Black" not in sheet
    assert 'state="frozen"' in sheet and '<autoFilter ref="A5:M6"/>' in sheet
    assert '<c r="L6"><v>1</v></c>' in sheet
    pdf_export = await _supplier_export(session, batch.id, None, "brown", "pdf")
    assert pdf_export.body.startswith(b"%PDF-")


@pytest.mark.asyncio
async def test_cash_series_uses_verified_receipt_date_and_currency(summary_session):
    session = summary_session
    _, _, order = await seed_order(session, purchase_type="in_stock")
    paid_at = datetime(2026, 12, 15, 23, 30, tzinfo=UTC)
    session.add(Payment(order_id=order.id, reference=f"PAY-{uuid4().hex[:8]}", provider="mock", amount=Decimal("20.00"), currency="NGN", actual_received_amount=Decimal("20.00"), actual_received_currency="NGN", applied_amount=Decimal("20.00"), financial_version=1, checkout_email=order.customer_email, status="successful", paid_at=paid_at, verified_at=paid_at, applied_at=paid_at, provider_transaction_id=f"txn-{uuid4().hex[:8]}"))
    await session.flush()
    start, end = lagos_date_bounds(date(2026, 12, 15), date(2026, 12, 16))
    result = await cash_refund_series(session, start, end)
    assert result["currencies"] == ["NGN"]
    assert result["days"] == [
        {"date": "2026-12-15", "cash": {"NGN": "0.00"}, "refunds": {"NGN": "0.00"}},
        {"date": "2026-12-16", "cash": {"NGN": "20.00"}, "refunds": {"NGN": "0.00"}},
    ]


@pytest.mark.asyncio
async def test_campaign_list_includes_server_qualified_progress(summary_session):
    session = summary_session
    owner, first_customer, first_order = await seed_order(session, purchase_type="in_stock", amount="200.00")
    batch = ProcurementBatch(reference=f"B-{uuid4().hex[:8]}", name="Progress batch", shipping_method="sea", status="open", closes_at=datetime.now(UTC) + timedelta(days=2), created_by=owner.id)
    session.add(batch)
    await session.flush()
    campaign = MoqCampaign(batch_id=batch.id, name="One buyer", min_quantity=3, qualification_mode="single_buyer", status="open", created_by=owner.id)
    session.add(campaign)
    await session.flush()
    first_order.batch_id = batch.id
    first_order.moq_campaign_id = campaign.id
    first_order.purchase_type = "moq"
    first_customer.phone_number = "+2348031234569"
    first_customer.email = "first@example.test"
    await session.flush()
    _, _, second_order = await seed_order(session, purchase_type="moq", amount="200.00", campaign=campaign, batch=batch)
    product = Product(name="Group bag", slug=f"group-{uuid4().hex[:8]}", is_active=True, created_by=owner.id)
    variant = ProductVariant(product=product, sku=f"GROUP-{uuid4().hex[:8]}", name="Default", attributes={}, stock_quantity=0)
    session.add(variant)
    await session.flush()
    offer = PurchaseOffer(variant_id=variant.id, purchase_type="moq", batch_id=batch.id, moq_campaign_id=campaign.id, selling_price=Decimal("100.00"), is_active=True, created_by=owner.id)
    session.add(offer)
    await session.flush()
    for order in (first_order, second_order):
        session.add(OrderItem(order_id=order.id, variant_id=variant.id, offer_id=offer.id, product_name=product.name, variant_name=variant.name, variant_attributes={}, sku=variant.sku, quantity=2, unit_price=Decimal("100.00"), unit_shipping_fee=Decimal(0)))
        session.add(Payment(order_id=order.id, reference=f"PAY-{uuid4().hex[:8]}", provider="mock", amount=Decimal("100.00"), currency="NGN", actual_received_amount=Decimal("100.00"), actual_received_currency="NGN", applied_amount=Decimal("100.00"), financial_version=1, checkout_email=order.customer_email, status="successful", paid_at=datetime.now(UTC), verified_at=datetime.now(UTC), applied_at=datetime.now(UTC), provider_transaction_id=f"txn-{uuid4().hex[:8]}"))
    await session.flush()
    result = await list_campaigns(session=session, user=owner)
    assert result[0]["qualified_quantity"] == 4
    assert result[0]["largest_qualified_order_units"] == 2
    assert result[0]["threshold_met"] is False


@pytest.mark.asyncio
async def test_product_image_cover_reorder_is_atomic(summary_session):
    session = summary_session
    owner, _, _ = await seed_order(session, purchase_type="in_stock")
    product = Product(name="Image product", slug=f"image-{uuid4().hex[:8]}", created_by=owner.id)
    session.add(product)
    await session.flush()
    first = ProductImage(product_id=product.id, image_url="https://example.test/first.jpg", storage_key="first", sort_order=0)
    second = ProductImage(product_id=product.id, image_url="https://example.test/second.jpg", storage_key="second", sort_order=1)
    session.add_all([first, second])
    await session.flush()
    request = SimpleNamespace(state=SimpleNamespace(request_id="image-order-test"))
    with pytest.raises(ConflictError):
        await reorder_images(product.id, ImageReorder(image_ids=[second.id]), request, session=session, user=owner)
    assert (first.sort_order, second.sort_order) == (0, 1)
    result = await reorder_images(product.id, ImageReorder(image_ids=[second.id, first.id]), request, session=session, user=owner)
    assert [row["id"] for row in result] == [second.id, first.id]
    assert (first.sort_order, second.sort_order) == (1, 0)
