"""M6 procurement lifecycle checks against isolated PostgreSQL tables."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.customers.models import Customer
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.fulfilment import complete_order, mark_order_ready
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.payments.provider import MockPaymentProvider, VerificationResult
from app.modules.payments.service import apply_verified_result
from app.modules.procurement.models import (
    MoqCampaign,
    ProcurementBatch,
    ProcurementLine,
    ProcurementReceipt,
)
from app.modules.procurement.permissions_m6 import provision_m6_permissions
from app.modules.procurement.service import (
    close_batch,
    procure_batch,
    record_arrival,
    ship_batch,
)
from app.modules.procurement.worker import close_expired_batch

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("mode", "minimum", "outcome"),
    [
        ("pooled", 2, "successful"),
        ("pooled", 3, "unsuccessful"),
        ("single_buyer", 2, "unsuccessful"),
        ("single_buyer", 1, "successful"),
    ],
)
async def test_campaign_finalization_counts_only_accepted_qualified_orders(
    m2_session, mode, minimum, outcome
):
    now = datetime.now(UTC)
    owner = User(
        full_name="Owner",
        username="m6-owner",
        email="m6-owner@example.test",
        password_hash="unused",
        role=Role(name="m6-owner"),
        password_changed_at=now,
    )
    m2_session.add(owner)
    await m2_session.flush()
    customer = Customer(
        full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test"
    )
    product = Product(
        name="Clock", slug="m6-clock", is_active=True, created_by=owner.id
    )
    variant = ProductVariant(
        product=product, sku="M6-CLOCK", name="Black", attributes={}, stock_quantity=0
    )
    batch = ProcurementBatch(
        reference="M6-BATCH",
        name="Air batch",
        shipping_method="air",
        status="open",
        opens_at=now - timedelta(days=2),
        closes_at=now - timedelta(hours=1),
        created_by=owner.id,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Clock MOQ",
        min_quantity=minimum,
        qualification_mode=mode,
        status="open",
        created_by=owner.id,
    )
    m2_session.add_all([owner, customer, product, variant, batch, campaign])
    await m2_session.flush()
    owner_id = owner.id
    batch_id = batch.id
    variant_id = variant.id
    offer = PurchaseOffer(
        variant_id=variant.id,
        batch_id=batch.id,
        moq_campaign_id=campaign.id,
        purchase_type="moq",
        selling_price=Decimal("100.00"),
        is_active=True,
        created_by=owner.id,
    )
    m2_session.add(offer)
    await m2_session.flush()
    order_ids = []
    for position, (status, applied) in enumerate(
        (
            ("confirmed", Decimal("50.00")),
            ("confirmed", Decimal("100.00")),
            ("pending", Decimal(0)),
        ),
        1,
    ):
        order = Order(
            reference=f"{position:032d}",
            customer_id=customer.id,
            batch_id=batch.id,
            moq_campaign_id=campaign.id,
            purchase_type="moq",
            source="web",
            status=status,
            fulfilment_method="pickup",
            currency="NGN",
            subtotal=Decimal("100.00"),
            shipping_total=Decimal(0),
            total_amount=Decimal("100.00"),
            required_deposit_percentage=Decimal(50),
            refund_percentage=Decimal(90),
            customer_name=customer.full_name,
            customer_phone=customer.phone_number,
            customer_email=customer.email,
            idempotency_key=f"m6-{position}",
            idempotency_scope="web",
            request_fingerprint="a" * 64,
            quote_expires_at=now - timedelta(hours=1),
        )
        m2_session.add(order)
        await m2_session.flush()
        order_ids.append(order.id)
        m2_session.add(
            OrderItem(
                order_id=order.id,
                variant_id=variant.id,
                offer_id=offer.id,
                product_name="Clock",
                variant_name="Black",
                variant_attributes={},
                sku=variant.sku,
                quantity=1,
                unit_price=Decimal("100.00"),
                unit_shipping_fee=Decimal(0),
                reservation_status="not_required",
            )
        )
        if applied:
            m2_session.add(
                Payment(
                    order_id=order.id,
                    reference=f"M6-PAY-{position}",
                    provider="mock",
                    amount=applied,
                    currency="NGN",
                    actual_received_amount=applied,
                    actual_received_currency="NGN",
                    applied_amount=applied,
                    financial_version=1,
                    checkout_email=customer.email,
                    status="successful",
                    verified_at=now,
                    paid_at=now - timedelta(days=1),
                    applied_at=now,
                    provider_transaction_id=f"M6-TX-{position}",
                )
            )
    await m2_session.flush()
    closed = await close_batch(m2_session, batch.id, owner_id)
    assert closed.status == "closed"
    await m2_session.refresh(campaign)
    assert campaign.status == outcome
    assert campaign.finalized_quantity == 2
    await close_batch(m2_session, batch.id, owner_id)
    assert (
        await m2_session.scalar(
            select(MoqCampaign.finalized_quantity).where(MoqCampaign.id == campaign.id)
        )
    ) == 2
    if outcome == "successful":
        line = await m2_session.scalar(
            select(ProcurementLine).where(ProcurementLine.batch_id == batch.id)
        )
        assert line.quantity == 2
        late = Payment(
            order_id=order_ids[2],
            reference="M6-LATE-RECEIPT",
            provider="mock",
            amount=Decimal("50.00"),
            currency="NGN",
            financial_version=1,
            checkout_email="buyer@example.test",
            status="pending",
        )
        m2_session.add(late)
        await m2_session.flush()
        await apply_verified_result(
            m2_session,
            late.id,
            VerificationResult(
                reference=late.reference,
                status="success",
                amount_kobo=5000,
                currency="NGN",
                transaction_id="M6-LATE-TX",
                paid_at=datetime.now(UTC),
            ),
        )
        assert late.requires_review and late.applied_amount == 0
        assert (
            await m2_session.scalar(
                select(ProcurementLine.quantity).where(
                    ProcurementLine.batch_id == batch_id
                )
            )
            == 2
        )
        await procure_batch(m2_session, batch.id, owner_id)
        await ship_batch(m2_session, batch.id, owner_id)
        await record_arrival(m2_session, batch.id, {variant_id: 1}, owner_id)
        receipt = await m2_session.scalar(
            select(ProcurementReceipt).where(ProcurementReceipt.batch_id == batch.id)
        )
        assert receipt.received_quantity == 1 and receipt.requires_review
        await record_arrival(m2_session, batch.id, {variant_id: 1}, owner_id)
        assert receipt.received_quantity == 1
        with pytest.raises(ValueError, match="goods"):
            await mark_order_ready(m2_session, order_ids[1], owner_id)
        await m2_session.rollback()
        await record_arrival(m2_session, batch_id, {variant_id: 2}, owner_id)
        assert (await m2_session.get(ProcurementBatch, batch_id)).status == "arrived"
        assert (
            await m2_session.scalar(
                select(ProductVariant.stock_quantity).where(
                    ProductVariant.id == variant_id
                )
            )
            == 0
        )
        await mark_order_ready(m2_session, order_ids[0], owner_id)
        await mark_order_ready(m2_session, order_ids[1], owner_id)
        with pytest.raises(ValueError, match="full payment"):
            await complete_order(m2_session, order_ids[0], owner_id)
        await m2_session.rollback()
        await complete_order(m2_session, order_ids[1], owner_id)
        with pytest.raises(ValueError, match="completed"):
            await complete_order(m2_session, order_ids[1], owner_id)


@pytest.mark.asyncio
async def test_worker_closes_expired_batch_once(m2_session):
    now = datetime.now(UTC)
    owner = User(
        full_name="Owner",
        username="m6-worker-owner",
        email="m6-worker@example.test",
        password_hash="unused",
        role=Role(name="m6-worker-role"),
        password_changed_at=now,
    )
    m2_session.add(owner)
    await m2_session.flush()
    batch = ProcurementBatch(
        reference="M6-WORKER",
        name="Worker batch",
        shipping_method="sea",
        status="open",
        opens_at=now - timedelta(days=2),
        closes_at=now - timedelta(days=1),
        created_by=owner.id,
    )
    m2_session.add(batch)
    await m2_session.flush()
    batch_id = batch.id
    blocked = ProcurementBatch(
        reference="M6-BLOCKED",
        name="Unresolved payment",
        shipping_method="air",
        status="open",
        opens_at=now - timedelta(days=4),
        closes_at=now - timedelta(days=3),
        created_by=owner.id,
    )
    customer = Customer(
        full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test"
    )
    m2_session.add_all([blocked, customer])
    await m2_session.flush()
    blocked_id = blocked.id
    waiting = Order(
        reference="W" * 32,
        customer_id=customer.id,
        batch_id=blocked_id,
        purchase_type="preorder",
        source="web",
        status="pending",
        fulfilment_method="pickup",
        currency="NGN",
        subtotal=Decimal("100.00"),
        shipping_total=Decimal(0),
        total_amount=Decimal("100.00"),
        required_deposit_percentage=Decimal(50),
        refund_percentage=Decimal(90),
        customer_name=customer.full_name,
        customer_phone=customer.phone_number,
        customer_email=customer.email,
        idempotency_key="m6-waiting",
        idempotency_scope="web",
        request_fingerprint="a" * 64,
        quote_expires_at=now - timedelta(days=3),
    )
    m2_session.add(waiting)
    await m2_session.flush()
    m2_session.add(
        Payment(
            order_id=waiting.id,
            reference="M6-PENDING-WORKER",
            provider="mock",
            amount=Decimal("50.00"),
            currency="NGN",
            financial_version=1,
            checkout_email=customer.email,
            status="pending",
        )
    )
    await m2_session.flush()
    assert await close_expired_batch(m2_session) == 1
    assert await close_expired_batch(m2_session) == 0
    assert (
        await m2_session.scalar(
            select(ProcurementBatch.status).where(ProcurementBatch.id == batch_id)
        )
        == "closed"
    )
    assert (
        await m2_session.scalar(
            select(ProcurementBatch.status).where(ProcurementBatch.id == blocked_id)
        )
        == "open"
    )


@pytest.mark.asyncio
async def test_concurrent_batch_finalization_writes_one_audit(
    m2_schema, db_session_factory
):
    now = datetime.now(UTC)
    async with db_session_factory() as setup:
        owner = User(
            full_name="Owner",
            username="m6-concurrent",
            email="m6-concurrent@example.test",
            password_hash="unused",
            role=Role(name="m6-concurrent-role"),
            password_changed_at=now,
        )
        setup.add(owner)
        await setup.flush()
        batch = ProcurementBatch(
            reference="M6-CONCURRENT",
            name="Concurrent",
            shipping_method="air",
            status="open",
            opens_at=now - timedelta(days=2),
            closes_at=now - timedelta(days=1),
            created_by=owner.id,
        )
        setup.add(batch)
        await setup.commit()
        batch_id, owner_id = batch.id, owner.id

    async def finalize():
        async with db_session_factory() as session:
            await close_batch(session, batch_id, owner_id)

    await asyncio.gather(finalize(), finalize())
    async with db_session_factory() as session:
        assert (
            await session.scalar(
                select(ProcurementBatch.status).where(ProcurementBatch.id == batch_id)
            )
            == "closed"
        )
        assert (
            await session.scalar(
                select(func.count())
                .select_from(AuditLog)
                .where(
                    AuditLog.action == "batches.close",
                    AuditLog.entity_id == str(batch_id),
                )
            )
            == 1
        )


@pytest.mark.asyncio
async def test_stock_order_ready_and_collection_do_not_decrement_twice(m2_session):
    now = datetime.now(UTC)
    owner = User(
        full_name="Owner",
        username="m6-stock-owner",
        email="m6-stock@example.test",
        password_hash="unused",
        role=Role(name="m6-stock-role"),
        password_changed_at=now,
    )
    m2_session.add(owner)
    await m2_session.flush()
    customer = Customer(
        full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test"
    )
    product = Product(
        name="Stock clock", slug="m6-stock-clock", is_active=True, created_by=owner.id
    )
    variant = ProductVariant(
        product=product, sku="M6-STOCK", name="Black", attributes={}, stock_quantity=0
    )
    m2_session.add_all([customer, product, variant])
    await m2_session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="in_stock",
        selling_price=Decimal("100.00"),
        is_active=True,
        created_by=owner.id,
    )
    m2_session.add(offer)
    await m2_session.flush()
    order = Order(
        reference="S" * 32,
        customer_id=customer.id,
        purchase_type="in_stock",
        source="web",
        status="confirmed",
        fulfilment_method="pickup",
        currency="NGN",
        subtotal=Decimal("100.00"),
        shipping_total=Decimal(0),
        total_amount=Decimal("100.00"),
        required_deposit_percentage=Decimal(100),
        refund_percentage=Decimal(90),
        customer_name=customer.full_name,
        customer_phone=customer.phone_number,
        customer_email=customer.email,
        idempotency_key="m6-stock",
        idempotency_scope="web",
        request_fingerprint="a" * 64,
        quote_expires_at=now + timedelta(minutes=15),
    )
    m2_session.add(order)
    await m2_session.flush()
    item = OrderItem(
        order_id=order.id,
        variant_id=variant.id,
        offer_id=offer.id,
        product_name=product.name,
        variant_name=variant.name,
        variant_attributes={},
        sku=variant.sku,
        quantity=1,
        unit_price=Decimal("100.00"),
        unit_shipping_fee=Decimal(0),
        reservation_status="committed",
    )
    payment = Payment(
        order_id=order.id,
        reference="M6-STOCK-PAY",
        provider="mock",
        amount=Decimal("100.00"),
        currency="NGN",
        actual_received_amount=Decimal("100.00"),
        actual_received_currency="NGN",
        applied_amount=Decimal("100.00"),
        financial_version=1,
        checkout_email=customer.email,
        status="successful",
        verified_at=now,
        paid_at=now,
        applied_at=now,
        provider_transaction_id="M6-STOCK-TX",
    )
    m2_session.add_all([item, payment])
    await m2_session.flush()
    await mark_order_ready(m2_session, order.id, owner.id)
    await complete_order(m2_session, order.id, owner.id)
    assert order.status == "completed"
    assert variant.stock_quantity == 0
    assert item.reservation_status == "committed"
    with pytest.raises(ValueError, match="completed"):
        await complete_order(m2_session, order.id, owner.id)


@pytest.mark.asyncio
async def test_pooled_campaign_combines_variants_within_one_campaign(m2_session):
    now = datetime.now(UTC)
    owner = User(
        full_name="Owner",
        username="m6-pool-owner",
        email="m6-pool@example.test",
        password_hash="unused",
        role=Role(name="m6-pool-role"),
        password_changed_at=now,
    )
    m2_session.add(owner)
    await m2_session.flush()
    customer = Customer(
        full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test"
    )
    product = Product(
        name="Clock", slug="m6-pool-clock", is_active=True, created_by=owner.id
    )
    first = ProductVariant(
        product=product,
        sku="M6-POOL-1",
        name="Black",
        attributes={"color": "black"},
        stock_quantity=0,
    )
    second = ProductVariant(
        product=product,
        sku="M6-POOL-2",
        name="White",
        attributes={"color": "white"},
        stock_quantity=0,
    )
    batch = ProcurementBatch(
        reference="M6-POOL-BATCH",
        name="Pool",
        shipping_method="sea",
        status="open",
        opens_at=now - timedelta(days=2),
        closes_at=now - timedelta(hours=1),
        created_by=owner.id,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Pooled",
        min_quantity=2,
        qualification_mode="pooled",
        status="open",
        created_by=owner.id,
    )
    m2_session.add_all([customer, product, first, second, batch, campaign])
    await m2_session.flush()
    offers = [
        PurchaseOffer(
            variant_id=variant.id,
            batch_id=batch.id,
            moq_campaign_id=campaign.id,
            purchase_type="moq",
            selling_price=Decimal("50.00"),
            is_active=True,
            created_by=owner.id,
        )
        for variant in (first, second)
    ]
    m2_session.add_all(offers)
    await m2_session.flush()
    order = Order(
        reference="P" * 32,
        customer_id=customer.id,
        batch_id=batch.id,
        moq_campaign_id=campaign.id,
        purchase_type="moq",
        source="web",
        status="confirmed",
        fulfilment_method="pickup",
        currency="NGN",
        subtotal=Decimal("100.00"),
        shipping_total=Decimal(0),
        total_amount=Decimal("100.00"),
        required_deposit_percentage=Decimal(50),
        refund_percentage=Decimal(90),
        customer_name=customer.full_name,
        customer_phone=customer.phone_number,
        customer_email=customer.email,
        idempotency_key="m6-pool",
        idempotency_scope="web",
        request_fingerprint="a" * 64,
        quote_expires_at=now - timedelta(hours=1),
    )
    m2_session.add(order)
    await m2_session.flush()
    for variant, offer in zip((first, second), offers, strict=True):
        m2_session.add(
            OrderItem(
                order_id=order.id,
                variant_id=variant.id,
                offer_id=offer.id,
                product_name=product.name,
                variant_name=variant.name,
                variant_attributes={},
                sku=variant.sku,
                quantity=1,
                unit_price=Decimal("50.00"),
                unit_shipping_fee=Decimal(0),
                reservation_status="not_required",
            )
        )
    m2_session.add(
        Payment(
            order_id=order.id,
            reference="M6-POOL-PAY",
            provider="mock",
            amount=Decimal("50.00"),
            currency="NGN",
            actual_received_amount=Decimal("50.00"),
            actual_received_currency="NGN",
            applied_amount=Decimal("50.00"),
            financial_version=1,
            checkout_email=customer.email,
            status="successful",
            verified_at=now,
            paid_at=now - timedelta(days=1),
            applied_at=now,
            provider_transaction_id="M6-POOL-TX",
        )
    )
    await m2_session.flush()
    batch_id, campaign_id, owner_id = batch.id, campaign.id, owner.id
    await close_batch(m2_session, batch_id, owner_id)
    assert (
        await m2_session.scalar(
            select(MoqCampaign.finalized_quantity).where(MoqCampaign.id == campaign_id)
        )
        == 2
    )
    lines = (
        await m2_session.scalars(
            select(ProcurementLine).where(ProcurementLine.batch_id == batch_id)
        )
    ).all()
    assert {(line.variant_id, line.quantity) for line in lines} == {
        (first.id, 1),
        (second.id, 1),
    }


@pytest.mark.asyncio
async def test_m6_permission_provisioning_is_repeatable(m2_schema, db_session_factory):
    async with db_session_factory() as session:
        session.add_all([Role(name="owner"), Role(name="worker")])
        await session.commit()
    for _ in range(2):
        async with db_session_factory() as session:
            await provision_m6_permissions(session)
    async with db_session_factory() as session:
        grants = (
            await session.execute(
                select(Role.name, Permission.code)
                .join(Role.permissions)
                .where(
                    Permission.code.in_(
                        ("batches.procure", "batches.ship", "batches.arrive")
                    )
                )
            )
        ).all()
        cancel_grants = (
            await session.execute(
                select(Role.name, Permission.code)
                .join(Role.permissions)
                .where(Permission.code.in_(("batches.cancel", "moq_campaigns.cancel")))
            )
        ).all()
    assert set(grants) == {
        (role, code)
        for role in ("owner", "worker")
        for code in ("batches.procure", "batches.ship", "batches.arrive")
    }
    assert set(cancel_grants) == {
        ("owner", "batches.cancel"),
        ("owner", "moq_campaigns.cancel"),
    }


@pytest.mark.asyncio
async def test_procurement_transition_rejects_missing_permission(m2_session):
    user = User(
        full_name="Worker",
        username="m6-restricted",
        email="m6-restricted@example.test",
        password_hash="unused",
        role=Role(name="worker"),
        password_changed_at=datetime.now(UTC),
    )
    m2_session.add(user)
    await m2_session.flush()
    user_id = user.id
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )

    async def db_override():
        yield m2_session

    async def user_override():
        return await m2_session.scalar(
            select(User)
            .options(selectinload(User.role).selectinload(Role.permissions))
            .where(User.id == user_id)
            .execution_options(populate_existing=True)
        )

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        response = await client.post(f"/api/v1/admin/batches/{uuid4()}/procure")
        assert response.status_code == 403


@pytest.mark.asyncio
async def test_checkout_to_mock_payment_moq_arrival_and_collection(m2_session):
    now = datetime.now(UTC)
    role = Role(
        name="owner",
        permissions=[
            Permission(code=code)
            for code in (
                "batches.close",
                "batches.procure",
                "batches.ship",
                "batches.arrive",
                "moq_campaigns.read",
                "moq_campaigns.manage",
                "orders.update",
                "orders.fulfil",
            )
        ],
    )
    owner = User(
        full_name="Owner",
        username="m6-api-owner",
        email="m6-api-owner@example.test",
        password_hash="unused",
        role=role,
        password_changed_at=now,
    )
    m2_session.add(owner)
    await m2_session.flush()
    owner_id = owner.id
    batch = ProcurementBatch(
        reference="M6-API",
        name="MOQ air",
        shipping_method="air",
        status="open",
        opens_at=now - timedelta(days=1),
        closes_at=now + timedelta(days=1),
        created_by=owner.id,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Clock MOQ",
        min_quantity=1,
        qualification_mode="pooled",
        status="open",
        created_by=owner.id,
    )
    product = Product(
        name="Clock", slug="m6-api-clock", is_active=True, created_by=owner.id
    )
    variant = ProductVariant(
        product=product,
        sku="M6-API-CLOCK",
        name="Black",
        attributes={},
        stock_quantity=0,
    )
    m2_session.add_all([batch, campaign, product, variant])
    await m2_session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id,
        batch_id=batch.id,
        moq_campaign_id=campaign.id,
        purchase_type="moq",
        selling_price=Decimal("100.00"),
        is_active=True,
        created_by=owner.id,
    )
    m2_session.add(offer)
    await m2_session.flush()
    batch_id, campaign_id, variant_id, offer_id = (
        batch.id,
        campaign.id,
        variant.id,
        offer.id,
    )
    provider = MockPaymentProvider()
    app = create_app(
        Settings(
            database_url="", test_database_url="", jwt_secret="x" * 32, _env_file=None
        )
    )
    app.state.payment_provider = provider

    async def db_override():
        yield m2_session

    async def user_override():
        return await m2_session.scalar(
            select(User)
            .options(selectinload(User.role).selectinload(Role.permissions))
            .where(User.id == owner_id)
            .execution_options(populate_existing=True)
        )

    app.dependency_overrides[get_db] = db_override
    app.dependency_overrides[current_user] = user_override
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        locked_terms = await client.patch(
            f"/api/v1/admin/moq-campaigns/{campaign_id}",
            json={"min_quantity": 2, "qualification_mode": "single_buyer"},
        )
        assert locked_terms.status_code == 409
        quoted = await client.post(
            "/api/v1/checkout/quote",
            json={
                "items": [{"offer_id": str(offer_id), "quantity": 1}],
                "fulfilment_method": "pickup",
            },
        )
        assert quoted.status_code == 200, quoted.text
        created = await client.post(
            "/api/v1/checkout/orders",
            json={
                "quote_token": quoted.json()["quote_token"],
                "selected_groups": [quoted.json()["groups"][0]["key"]],
                "customer": {
                    "full_name": "Buyer",
                    "phone_number": "+2348031234567",
                    "email": "buyer@example.test",
                },
                "idempotency_key": "m6-checkout",
            },
        )
        assert created.status_code == 201, created.text
        order_reference = created.json()["orders"][0]["reference"]
        order_id = created.json()["orders"][0]["id"]
        first = await client.post(
            "/api/v1/payments/initialize",
            json={
                "order_reference": order_reference,
                "phone_number": "+2348031234567",
                "amount": "50.00",
                "idempotency_key": "m6-first-payment",
            },
        )
        assert first.status_code == 201, first.text
        first_reference = first.json()["payment_reference"]
        provider.set_verification(
            first_reference,
            VerificationResult(
                reference=first_reference,
                status="success",
                amount_kobo=5000,
                currency="NGN",
                transaction_id="m6-first-tx",
                paid_at=now - timedelta(hours=1),
            ),
        )
        verified = await client.post(
            "/api/v1/payments/verify",
            json={
                "order_reference": order_reference,
                "phone_number": "+2348031234567",
                "payment_reference": first_reference,
            },
        )
        assert (
            verified.status_code == 200 and verified.json()["status"] == "confirmed"
        ), verified.text
        progress = await client.get(f"/api/v1/admin/moq-campaigns/{campaign_id}")
        assert (
            progress.status_code == 200 and progress.json()["qualified_quantity"] == 1
        )
        assert (
            progress.json()["threshold_met"] is True
            and progress.json()["finalized"] is False
        )
        batch.closes_at = datetime.now(UTC) - timedelta(seconds=1)
        await m2_session.flush()
        closed = await client.post(f"/api/v1/admin/batches/{batch_id}/close")
        assert closed.status_code == 200, closed.text
        assert (
            await client.post(f"/api/v1/admin/batches/{batch_id}/procure")
        ).status_code == 200
        assert (await client.post(f"/api/v1/admin/batches/{batch_id}/ship")).status_code == 200
        arrived = await client.post(
            f"/api/v1/admin/batches/{batch_id}/arrive",
            json={
                "receipts": [{"variant_id": str(variant_id), "cumulative_quantity": 1}]
            },
        )
        assert arrived.status_code == 200, arrived.text
        assert (
            await client.post(f"/api/v1/admin/orders/{order_id}/ready", json={})
        ).status_code == 200
        method_change = await client.patch(f"/api/v1/admin/orders/{order_id}/fulfilment", json={"fulfilment_method": "delivery"})
        assert method_change.status_code == 200 and method_change.json()["fulfilment_method"] == "delivery"
        assert (
            await client.post(f"/api/v1/admin/orders/{order_id}/complete", json={})
        ).status_code == 409
        second = await client.post(
            "/api/v1/payments/initialize",
            json={
                "order_reference": order_reference,
                "phone_number": "+2348031234567",
                "amount": "50.00",
                "idempotency_key": "m6-final-payment",
            },
        )
        assert second.status_code == 201, second.text
        second_reference = second.json()["payment_reference"]
        provider.set_verification(
            second_reference,
            VerificationResult(
                reference=second_reference,
                status="success",
                amount_kobo=5000,
                currency="NGN",
                transaction_id="m6-final-tx",
                paid_at=datetime.now(UTC),
            ),
        )
        assert (
            await client.post(
                "/api/v1/payments/verify",
                json={
                    "order_reference": order_reference,
                    "phone_number": "+2348031234567",
                    "payment_reference": second_reference,
                },
            )
        ).status_code == 200
        complete = await client.post(
            f"/api/v1/admin/orders/{order_id}/complete", json={}
        )
        assert (
            complete.status_code == 200 and complete.json()["status"] == "completed"
        ), complete.text
    assert (
        await m2_session.scalar(
            select(ProductVariant.stock_quantity).where(ProductVariant.id == variant_id)
        )
        == 0
    )
