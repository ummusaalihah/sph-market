"""Add repeatable demo storefront data: uv run python -m scripts.seed_storefront_dev."""

import asyncio
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from urllib.parse import urlparse

from sqlalchemy import select

import app.db.models  # noqa: F401 - register all foreign key targets
from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.catalogue.models import Category, Product, ProductImage, ProductVariant
from app.modules.customers.models import Customer
from app.modules.identity.models import User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.settings.models import BusinessSettings


async def seed(session) -> str:
    owner = await session.scalar(select(User).order_by(User.created_at))
    business = await session.get(BusinessSettings, 1)
    if owner is None or business is None:
        raise RuntimeError("Seed the staff owner and business settings first")
    now = datetime.now(UTC)

    async def category(slug: str, name: str) -> Category:
        row = await session.scalar(select(Category).where(Category.slug == slug))
        if row is None:
            row = Category(slug=slug, name=name, is_active=True)
            session.add(row)
            await session.flush()
        return row

    async def product(slug: str, name: str, group: Category, image: str) -> Product:
        row = await session.scalar(select(Product).where(Product.slug == slug))
        if row is None:
            row = Product(slug=slug, name=name, description="Development catalogue sample.", category_id=group.id, is_active=True, created_by=owner.id)
            session.add(row)
            await session.flush()
        existing_image = await session.scalar(select(ProductImage.id).where(ProductImage.product_id == row.id, ProductImage.storage_key == image))
        if existing_image is None:
            session.add(ProductImage(product_id=row.id, image_url=f"/demo/{image}", storage_key=image, alt_text=f"Illustration of {name}", sort_order=0))
        return row

    async def variant(row: Product, sku: str, name: str, attributes: dict, stock: int) -> ProductVariant:
        value = await session.scalar(select(ProductVariant).where(ProductVariant.sku == sku))
        if value is None:
            value = ProductVariant(product_id=row.id, sku=sku, name=name, attributes=attributes, stock_quantity=stock, is_active=True)
            session.add(value)
            await session.flush()
        return value

    async def offer(value: ProductVariant, kind: str, price: str, *, batch_id=None, campaign_id=None, minimum=1, shipping="0.00", active=True) -> PurchaseOffer:
        row = await session.scalar(select(PurchaseOffer).where(PurchaseOffer.variant_id == value.id, PurchaseOffer.purchase_type == kind, PurchaseOffer.batch_id == batch_id, PurchaseOffer.moq_campaign_id == campaign_id))
        if row is None:
            row = PurchaseOffer(variant_id=value.id, purchase_type=kind, batch_id=batch_id, moq_campaign_id=campaign_id, selling_price=Decimal(price), shipping_fee=Decimal(shipping), min_order_quantity=minimum, is_active=active, created_by=owner.id)
            session.add(row)
            await session.flush()
        return row

    bags = await category("demo-bags", "Demo bags")
    home = await category("demo-home", "Demo home")
    tote = await product("demo-everyday-tote", "Demo Everyday Tote", bags, "tote.svg")
    olive = await variant(tote, "DEMO-TOTE-OLIVE", "Olive", {"color": "Olive"}, 8)
    clay = await variant(tote, "DEMO-TOTE-CLAY", "Clay", {"color": "Clay"}, 0)
    await offer(olive, "in_stock", "4200.00")
    await offer(clay, "in_stock", "4200.00", active=False)

    batch = await session.scalar(select(ProcurementBatch).where(ProcurementBatch.reference == "DEMO-NEXT-BATCH"))
    if batch is None:
        batch = ProcurementBatch(reference="DEMO-NEXT-BATCH", name="Demo next batch", shipping_method="sea", status="open", opens_at=now - timedelta(days=1), closes_at=now + timedelta(days=14), estimated_arrival_at=now + timedelta(days=45), created_by=owner.id)
        session.add(batch)
        await session.flush()
    flask = await product("demo-travel-flask", "Demo Travel Flask", home, "flask.svg")
    standard = await variant(flask, "DEMO-FLASK-STD", "Standard", {"size": "500 ml"}, 0)
    preorder = await offer(standard, "preorder", "6000.00", batch_id=batch.id, shipping="300.00")

    pooled = await session.scalar(select(MoqCampaign).where(MoqCampaign.batch_id == batch.id, MoqCampaign.name == "Demo pooled group"))
    if pooled is None:
        pooled = MoqCampaign(batch_id=batch.id, name="Demo pooled group", min_quantity=10, qualification_mode="pooled", status="open", created_by=owner.id)
        session.add(pooled)
        await session.flush()
    single = await session.scalar(select(MoqCampaign).where(MoqCampaign.batch_id == batch.id, MoqCampaign.name == "Demo single buyer group"))
    if single is None:
        single = MoqCampaign(batch_id=batch.id, name="Demo single buyer group", min_quantity=6, qualification_mode="single_buyer", status="open", created_by=owner.id)
        session.add(single)
        await session.flush()
    organizer = await product("demo-desk-organizer", "Demo Desk Organizer", home, "organizer.svg")
    small = await variant(organizer, "DEMO-ORGANIZER-S", "Compact", {"size": "Compact"}, 0)
    large = await variant(organizer, "DEMO-ORGANIZER-L", "Large", {"size": "Large"}, 0)
    await offer(small, "moq", "3500.00", batch_id=batch.id, campaign_id=pooled.id, shipping="200.00")
    await offer(large, "moq", "5000.00", batch_id=batch.id, campaign_id=single.id, minimum=6, shipping="250.00")

    customer = await session.scalar(select(Customer).where(Customer.phone_number == "+2348000000000"))
    if customer is None:
        customer = Customer(full_name="Demo Shopper", phone_number="+2348000000000", email="demo-shopper@example.test")
        session.add(customer)
        await session.flush()
    order = await session.scalar(select(Order).where(Order.idempotency_scope == "dev-seed", Order.idempotency_key == "partial-preorder-v1"))
    if order is None:
        order = Order(reference=secrets.token_hex(16).upper(), customer_id=customer.id, batch_id=batch.id, purchase_type="preorder", source="web", status="confirmed", fulfilment_method="pickup", currency="NGN", subtotal=Decimal("6000.00"), shipping_total=Decimal("300.00"), total_amount=Decimal("6300.00"), required_deposit_percentage=Decimal(50), refund_percentage=business.standard_refund_percentage, customer_name=customer.full_name, customer_phone=customer.phone_number, customer_email=customer.email, idempotency_key="partial-preorder-v1", idempotency_scope="dev-seed", request_fingerprint="0" * 64, quote_expires_at=batch.closes_at, confirmed_at=now, created_by=owner.id)
        session.add(order)
        await session.flush()
        session.add(OrderItem(order_id=order.id, variant_id=standard.id, offer_id=preorder.id, product_name=flask.name, variant_name=standard.name, variant_attributes=standard.attributes, sku=standard.sku, quantity=1, unit_price=Decimal("6000.00"), unit_shipping_fee=Decimal("300.00"), reservation_status="not_required"))
        session.add(Payment(order_id=order.id, reference="PAY-DEMO-" + secrets.token_hex(8).upper(), provider="mock", amount=Decimal("3150.00"), currency="NGN", actual_received_amount=Decimal("3150.00"), actual_received_currency="NGN", applied_amount=Decimal("3150.00"), applied_at=now, financial_version=1, checkout_email=customer.email, status="successful", paid_at=now, verified_at=now, provider_transaction_id="DEMO-" + secrets.token_hex(8).upper()))
    await session.commit()
    return order.reference


async def main() -> None:
    database_name = urlparse(settings.database_url).path.rsplit("/", 1)[-1]
    if settings.app_env != "development" or not database_name.endswith("_dev") or settings.payment_provider != "mock":
        raise RuntimeError("Development seed requires a _dev database and mock payments")
    engine = create_engine(settings)
    try:
        async with create_session_factory(engine)() as session:
            reference = await seed(session)
            print("Development storefront ready. Demo tracking reference:", reference)
            print("Demo tracking phone: +2348000000000")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
