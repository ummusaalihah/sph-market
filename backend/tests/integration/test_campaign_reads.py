"""Regression checks for admin reads during a storefront schema upgrade."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import ProgrammingError

from app.core.logging import unexpected_context
from app.modules.identity.models import User
from app.modules.notifications.router import list_notifications
from app.modules.procurement.models import MoqCampaign, ProcurementBatch
from app.modules.procurement.router import campaign_orders, campaigns
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_campaign_and_notification_reads_ignore_checkout_columns(m2_session):
    order, item, _, payment = await pending_stock_order(m2_session)
    owner = await m2_session.scalar(select(User))
    now = datetime.now(UTC)
    batch = ProcurementBatch(
        reference="MOQ-READ",
        name="Sea",
        shipping_method="sea",
        status="open",
        closes_at=now + timedelta(days=1),
        created_by=owner.id,
    )
    campaign = MoqCampaign(
        batch=batch,
        name="Group",
        min_quantity=1,
        qualification_mode="pooled",
        status="open",
        created_by=owner.id,
    )
    m2_session.add(campaign)
    await m2_session.flush()
    order.batch_id = batch.id
    order.moq_campaign_id = campaign.id
    order.purchase_type = "moq"
    order.status = "confirmed"
    item.reservation_status = "not_required"
    payment.status = "successful"
    payment.verified_at = payment.paid_at = now
    payment.applied_amount = payment.actual_received_amount = Decimal(100)
    await m2_session.flush()

    statements = []
    connection = (await m2_session.connection()).sync_connection

    @event.listens_for(connection, "before_cursor_execute")
    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    try:
        (progress,) = await campaigns(session=m2_session, user=owner)
        assert progress["qualified_quantity"] == 1
        assert progress["threshold_met"] is True
        (row,) = await campaign_orders(campaign.id, session=m2_session, user=owner)
        assert row["id"] == order.id
        result = await list_notifications(
            limit=20, offset=0, session=m2_session, user=owner
        )
        assert result["total"] == 0
    finally:
        event.remove(connection, "before_cursor_execute", capture)
    sql = " ".join(statements)
    assert "orders.moq_campaign_id" in sql
    assert "orders.guest_digest" not in sql
    assert "orders.accepted_at" not in sql
    assert "notifications.payment_id" not in sql


def test_database_failure_logs_only_valid_sqlstate():
    class DriverError(Exception):
        sqlstate = "42703"

    driver = DriverError("sensitive message")
    error = ProgrammingError("private SQL", {"phone": "private number"}, driver)
    context = unexpected_context("req_test", error)
    assert context["sqlstate"] == "42703"
    assert "private" not in str(context) and "sensitive" not in str(context)
    driver.sqlstate = "sensitive message"
    assert "sqlstate" not in unexpected_context("req_test", error)
