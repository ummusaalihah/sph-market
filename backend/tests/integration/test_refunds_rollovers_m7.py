"""M7 financial invariants against isolated PostgreSQL tables."""

import asyncio
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.core.exceptions import ConflictError, PermissionDeniedError
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.customers.models import Customer
from app.modules.identity.models import Role, User
from app.modules.offers.models import PurchaseOffer
from app.modules.orders.cancellation import cancel_order
from app.modules.orders.models import Order, OrderItem
from app.modules.payments.models import Payment
from app.modules.payments.provider import MockPaymentProvider, RefundResult
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.procurement.service import close_batch
from app.modules.refunds.models import Refund, RefundTransaction
from app.modules.refunds.permissions import provision_m7_permissions
from app.modules.refunds.service import (
    approve_refund,
    refund_for_order,
    retry_refund_transaction,
)
from app.modules.refunds.worker import process_refund_work
from app.modules.rollovers.service import (
    complete_rollover,
    guest_rollover,
    propose_rollover,
)

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_concurrent_refund_requests_share_one_active_obligation(m2_schema, db_engine):
    factory = async_sessionmaker(db_engine, expire_on_commit=False)
    async with factory() as setup:
        user, _, order = await seed_order(setup, status="cancelled", purchase_type="in_stock")
        order.cancellation_initiator = "business"
        setup.add(Payment(order_id=order.id, reference="PAY-M7-CONCURRENT", provider="mock", amount=Decimal("20.00"), currency="NGN", actual_received_amount=Decimal("20.00"), actual_received_currency="NGN", applied_amount=Decimal("20.00"), financial_version=1, checkout_email=order.customer_email, status="successful", paid_at=datetime.now(UTC), verified_at=datetime.now(UTC), provider_transaction_id="m7-concurrent"))
        await setup.commit()
        order_id, actor_id = order.id, user.id

    async def request_once():
        async with factory() as session:
            return (await refund_for_order(session, order_id, "cancellation", "Business cancelled", actor_id)).id

    first, second = await asyncio.gather(request_once(), request_once())
    assert first == second
    async with factory() as check:
        assert len((await check.scalars(select(Refund).where(Refund.order_id == order_id))).all()) == 1


@pytest.mark.asyncio
async def test_m7_permissions_provision_idempotently_and_keep_financial_actions_owner_only(
    m2_session,
):
    m2_session.add_all([Role(name="owner"), Role(name="worker")])
    await m2_session.commit()
    await provision_m7_permissions(m2_session)
    await provision_m7_permissions(m2_session)
    from sqlalchemy.orm import selectinload

    roles = (
        await m2_session.scalars(select(Role).options(selectinload(Role.permissions)))
    ).all()
    grants = {
        role.name: {permission.code for permission in role.permissions}
        for role in roles
    }
    assert {
        "refunds.approve",
        "refunds.process",
        "rollovers.propose",
        "rollovers.complete",
        "orders.cancel.paid",
    } <= grants["owner"]
    assert {"refunds.read", "refunds.request", "rollovers.read"} <= grants["worker"]
    assert "refunds.approve" not in grants["worker"]
    assert "rollovers.complete" not in grants["worker"]


async def seed_order(
    session,
    *,
    status="confirmed",
    purchase_type="preorder",
    amount="100.00",
    campaign=None,
    batch=None,
):
    now = datetime.now(UTC)
    user = User(
        full_name="Owner",
        username=f"owner-{uuid4().hex[:8]}",
        email=f"owner-{uuid4().hex[:8]}@example.test",
        password_hash="unused",
        role=Role(name=f"role-{uuid4().hex[:8]}"),
        password_changed_at=now,
    )
    customer = Customer(
        full_name="Buyer", phone_number="+2348031234567", email="buyer@example.test"
    )
    session.add_all([user, customer])
    await session.flush()
    order = Order(
        reference=uuid4().hex.upper(),
        customer_id=customer.id,
        batch_id=batch.id if batch else None,
        moq_campaign_id=campaign.id if campaign else None,
        purchase_type=purchase_type,
        source="web",
        status=status,
        fulfilment_method="pickup",
        currency="NGN",
        subtotal=Decimal(amount),
        shipping_total=Decimal(0),
        total_amount=Decimal(amount),
        required_deposit_percentage=Decimal(50),
        refund_percentage=Decimal(90),
        refund_terms_snapshot="90% voluntary cancellation",
        customer_name=customer.full_name,
        customer_phone=customer.phone_number,
        customer_email=customer.email,
        idempotency_key=uuid4().hex,
        idempotency_scope="web",
        request_fingerprint="a" * 64,
        quote_expires_at=now + timedelta(hours=1),
        created_by=user.id,
    )
    session.add(order)
    await session.flush()
    return user, customer, order


@pytest.mark.asyncio
async def test_unpaid_cancellation_releases_stock_reservation_once(m2_session):
    user, _, order = await seed_order(
        m2_session, status="pending", purchase_type="in_stock"
    )
    product = Product(name="Lamp", slug="m7-lamp", is_active=True, created_by=user.id)
    variant = ProductVariant(
        product=product, sku="M7-LAMP", name="White", attributes={}, stock_quantity=4
    )
    m2_session.add(variant)
    await m2_session.flush()
    offer = PurchaseOffer(
        variant_id=variant.id,
        purchase_type="in_stock",
        selling_price=Decimal("100.00"),
        is_active=True,
        created_by=user.id,
    )
    m2_session.add(offer)
    await m2_session.flush()
    m2_session.add(
        OrderItem(
            order_id=order.id,
            variant_id=variant.id,
            offer_id=offer.id,
            product_name="Lamp",
            variant_name="White",
            variant_attributes={},
            sku="M7-LAMP",
            quantity=1,
            unit_price=Decimal("100.00"),
            unit_shipping_fee=Decimal(0),
            reservation_status="reserved",
        )
    )
    await m2_session.commit()
    await cancel_order(
        m2_session,
        order.id,
        "Customer requested cancellation",
        "customer",
        user.id,
        is_owner=False,
    )
    await cancel_order(
        m2_session,
        order.id,
        "Customer requested cancellation",
        "customer",
        user.id,
        is_owner=False,
    )
    assert (await m2_session.get(ProductVariant, variant.id)).stock_quantity == 5
    item = await m2_session.scalar(
        select(OrderItem).where(OrderItem.order_id == order.id)
    )
    assert item.reservation_status == "released"


@pytest.mark.asyncio
async def test_paid_cancellation_requires_owner_and_refund_splits_original_installments(
    m2_session,
):
    user, _, order = await seed_order(m2_session, purchase_type="in_stock")
    for index, amount in enumerate((Decimal("40.00"), Decimal("30.00")), 1):
        m2_session.add(
            Payment(
                order_id=order.id,
                reference=f"PAY-M7-{index}",
                provider="mock",
                amount=amount,
                currency="NGN",
                actual_received_amount=amount,
                actual_received_currency="NGN",
                applied_amount=amount,
                financial_version=1,
                checkout_email=order.customer_email,
                status="successful",
                paid_at=datetime.now(UTC),
                verified_at=datetime.now(UTC),
                provider_transaction_id=f"m7-{index}",
            )
        )
    await m2_session.commit()
    order_id, user_id = order.id, user.id
    with pytest.raises(PermissionDeniedError):
        await cancel_order(
            m2_session,
            order_id,
            "Customer requested cancellation",
            "customer",
            user_id,
            is_owner=False,
        )
    await m2_session.rollback()
    cancelled = await cancel_order(
        m2_session,
        order_id,
        "Customer requested cancellation",
        "customer",
        user_id,
        is_owner=True,
    )
    assert cancelled.status == "cancelled"
    assert (
        await cancel_order(
            m2_session,
            order_id,
            "Customer requested cancellation",
            "customer",
            user_id,
            is_owner=True,
        )
    ).id == order_id
    refund = await refund_for_order(
        m2_session, order_id, "cancellation", "Customer request", user_id
    )
    assert refund.eligible_amount == Decimal("70.00")
    assert refund.refund_amount == Decimal("63.00")
    assert (
        await refund_for_order(
            m2_session, order_id, "cancellation", "Customer request", user_id
        )
    ).id == refund.id
    await approve_refund(m2_session, refund.id, user_id)
    rows = (
        await m2_session.scalars(
            select(RefundTransaction)
            .where(RefundTransaction.refund_id == refund.id)
            .order_by(RefundTransaction.amount.desc())
        )
    ).all()
    assert sorted([row.amount for row in rows]) == [Decimal("23.00"), Decimal("40.00")]


@pytest.mark.asyncio
async def test_refund_worker_waits_for_verified_success_and_retries_only_terminal_failure(
    m2_session,
):
    user, _, order = await seed_order(
        m2_session, status="cancelled", purchase_type="in_stock"
    )
    order.cancellation_initiator = "business"
    payment = Payment(
        order_id=order.id,
        reference="PAY-M7-WORK",
        provider="mock",
        amount=Decimal("20.00"),
        currency="NGN",
        actual_received_amount=Decimal("20.00"),
        actual_received_currency="NGN",
        applied_amount=Decimal("20.00"),
        financial_version=1,
        checkout_email=order.customer_email,
        status="successful",
        paid_at=datetime.now(UTC),
        verified_at=datetime.now(UTC),
        provider_transaction_id="m7-work",
    )
    m2_session.add(payment)
    await m2_session.commit()
    refund = await refund_for_order(
        m2_session, order.id, "cancellation", "Business cancelled", user.id
    )
    await approve_refund(m2_session, refund.id, user.id)
    from app.modules.refunds.service import queue_refund

    await queue_refund(m2_session, refund.id, user.id)
    provider = MockPaymentProvider()
    assert await process_refund_work(m2_session, provider) == 1
    row = await m2_session.scalar(
        select(RefundTransaction).where(RefundTransaction.refund_id == refund.id)
    )
    assert row.status == "processing"
    row_id, row_reference, payment_reference, user_id = (
        row.id,
        row.reference,
        payment.reference,
        user.id,
    )
    with pytest.raises(ConflictError):
        await retry_refund_transaction(m2_session, row_id, user_id)
    await m2_session.rollback()
    provider.set_refund_verification(
        row_reference,
        RefundResult(
            row_reference, "failed", 2000, "NGN", "refund-1", payment_reference
        ),
    )
    from app.modules.refunds.service import apply_refund_result

    await apply_refund_result(
        m2_session, row_id, await provider.verify_refund(row_reference)
    )
    replacement = await retry_refund_transaction(m2_session, row_id, user_id)
    assert replacement.reference != row_reference
    assert (
        await retry_refund_transaction(m2_session, row_id, user_id)
    ).id == replacement.id


@pytest.mark.asyncio
async def test_rollover_excess_creates_full_refund_obligation_atomically(m2_session):
    now = datetime.now(UTC)
    user, customer, source = await seed_order(
        m2_session,
        status="awaiting_moq_resolution",
        purchase_type="in_stock",
        amount="100.00",
    )
    old_batch = ProcurementBatch(
        reference="M7-OLD",
        name="Old",
        shipping_method="air",
        status="closed",
        opens_at=now - timedelta(days=2),
        closes_at=now - timedelta(days=1),
        created_by=user.id,
    )
    old_campaign = MoqCampaign(
        batch=old_batch,
        name="Old MOQ",
        min_quantity=2,
        status="unsuccessful",
        created_by=user.id,
    )
    new_batch = ProcurementBatch(
        reference="M7-NEW",
        name="New",
        shipping_method="air",
        status="open",
        opens_at=now - timedelta(days=1),
        closes_at=now + timedelta(days=1),
        created_by=user.id,
    )
    new_campaign = MoqCampaign(
        batch=new_batch,
        name="New MOQ",
        min_quantity=1,
        status="open",
        created_by=user.id,
    )
    product = Product(name="Clock", slug="m7-clock", is_active=True, created_by=user.id)
    variant = ProductVariant(
        product=product, sku="M7-CLOCK", name="Black", attributes={}, stock_quantity=0
    )
    m2_session.add_all(
        [old_batch, old_campaign, new_batch, new_campaign, product, variant]
    )
    await m2_session.flush()
    source.batch_id = old_batch.id
    source.moq_campaign_id = old_campaign.id
    source.purchase_type = "moq"
    offer = PurchaseOffer(
        variant_id=variant.id,
        batch_id=new_batch.id,
        moq_campaign_id=new_campaign.id,
        purchase_type="moq",
        selling_price=Decimal("60.00"),
        is_active=True,
        created_by=user.id,
    )
    payment = Payment(
        order_id=source.id,
        reference="PAY-M7-ROLL",
        provider="mock",
        amount=Decimal("100.00"),
        currency="NGN",
        actual_received_amount=Decimal("100.00"),
        actual_received_currency="NGN",
        applied_amount=Decimal("100.00"),
        financial_version=1,
        checkout_email=source.customer_email,
        status="successful",
        paid_at=now - timedelta(hours=2),
        verified_at=now,
        provider_transaction_id="m7-roll",
    )
    m2_session.add_all([offer, payment])
    await m2_session.commit()
    rollover = await propose_rollover(
        m2_session,
        source.id,
        new_campaign.id,
        [{"offer_id": str(offer.id), "quantity": 1}],
        now + timedelta(hours=1),
        user.id,
    )
    rollover_id, source_reference, phone, signature, user_id = (
        rollover.id,
        source.reference,
        customer.phone_number,
        rollover.proposal_fingerprint,
        user.id,
    )
    with pytest.raises(ConflictError):
        await complete_rollover(m2_session, rollover_id, user_id)
    await m2_session.rollback()
    await guest_rollover(
        m2_session, rollover_id, source_reference, phone, "accepted", signature
    )
    completed = await complete_rollover(m2_session, rollover_id, user_id)
    assert completed.credit_amount == Decimal("60.00")
    assert completed.payment_allocations[0]["payment_id"] == str(payment.id)
    assert (
        await m2_session.get(Order, completed.destination_order_id)
    ).status == "confirmed"
    refund = await m2_session.scalar(select(Refund).where(Refund.order_id == source.id))
    assert refund.refund_amount == Decimal("40.00")
    assert refund.refund_percentage == Decimal(100)
    assert refund.status == "processing"
    transaction = await m2_session.scalar(
        select(RefundTransaction).where(RefundTransaction.refund_id == refund.id)
    )
    assert transaction.payment_id == payment.id
    assert transaction.amount == Decimal("40.00")
    assert (
        await complete_rollover(m2_session, rollover_id, user_id)
    ).destination_order_id == completed.destination_order_id
    new_batch.closes_at = datetime.now(UTC) - timedelta(seconds=1)
    await m2_session.commit()
    await close_batch(m2_session, new_batch.id, user_id)
    destination = await m2_session.get(Order, completed.destination_order_id)
    assert destination.procurement_qualified_at is not None
