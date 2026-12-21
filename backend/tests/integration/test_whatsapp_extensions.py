import hmac
import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.exceptions import ResourceNotFoundError
from app.db.session import get_db
from app.main import create_app
from app.modules.audit.models import AuditLog
from app.modules.catalogue.models import Product
from app.modules.catalogue.service import get_required, mutate
from app.modules.orders.service import fingerprint
from app.modules.settings.schemas import MessagingPreferences
from app.modules.whatsapp.models import Conversation, Handoff, Message
from app.modules.whatsapp.retention import purge
from app.modules.whatsapp.tracking import open_order
from tests.integration.test_payments_m5 import pending_stock_order
from tests.integration.test_whatsapp import config, send
from tests.integration.test_whatsapp_meta import cfg

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


async def test_archived_product_preserves_history_and_cannot_republish(m2_session):
    s = m2_session
    order, item, variant, _ = await pending_stock_order(s)
    product = variant.product
    await mutate(
        s,
        Product,
        {"is_active": False, "deleted_at": datetime.now(UTC)},
        user_id=product.created_by,
        action="products.delete",
        identifier=product.id,
    )
    assert item.product_name == product.name and item.order_id == order.id
    assert not product.is_active
    with pytest.raises(ResourceNotFoundError):
        await get_required(s, Product, product.id)
    with pytest.raises(ResourceNotFoundError):
        await mutate(
            s,
            Product,
            {"is_active": True},
            user_id=product.created_by,
            action="products.publish",
            identifier=product.id,
        )
    assert await s.scalar(select(AuditLog.action)) == "products.delete"


async def test_retention_keeps_identity_and_deduplication(m2_session):
    s = m2_session
    chat = await send(s, "hi", 1)
    old = datetime.now(UTC) - timedelta(days=31)
    chat.mode, chat.updated_at = "resolved", old
    row = await s.scalar(select(Message).filter_by(direction="in"))
    row.stamp = old
    row.content = {"kind": "image", "media": "private", "text": "secret"}
    row.attachment = b"fixture"
    await s.commit()
    assert await purge(s, config) == 2
    assert row.content["text"] == "[Expired]" and row.attachment is None
    assert await purge(s, config) == 0
    await send(s, "hi", 1)
    assert len(list(await s.scalars(select(Message)))) == 2


async def test_private_order_link_requires_device_sender_expiry_and_single_use(
    m2_session,
):
    s = m2_session
    order, *_ = await pending_stock_order(s)
    order.guest_digest = "checkout"
    chat = Conversation(provider="meta", business="11", sender=order.customer_phone[1:])
    s.add(chat)
    await s.flush()
    grant = Handoff(
        digest=fingerprint("token"),
        conversation_id=chat.id,
        order_id=order.id,
        cart={},
        expires=datetime.now(UTC) - timedelta(minutes=1),
    )
    s.add(grant)
    await s.commit()
    with pytest.raises(ResourceNotFoundError):
        await open_order(s, "token", "checkout", cfg())
    grant.expires = datetime.now(UTC) + timedelta(minutes=1)
    with pytest.raises(ResourceNotFoundError):
        await open_order(s, "token", "another", cfg())
    chat.sender = "2348000000000"
    with pytest.raises(ResourceNotFoundError):
        await open_order(s, "token", "checkout", cfg())
    chat.sender = order.customer_phone[1:]
    assert (await open_order(s, "token", "checkout", cfg()))[
        "reference"
    ] == order.reference
    with pytest.raises(ResourceNotFoundError):
        await open_order(s, "token", "checkout", cfg())


async def test_provider_error_is_sanitized_and_deduplicated(m2_session):
    app = create_app(cfg())

    async def db():
        yield m2_session

    app.dependency_overrides[get_db] = db
    value = {
        "metadata": {"phone_number_id": "11"},
        "errors": [{"code": 130429, "message": "private"}],
    }
    data = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "22", "changes": [{"field": "messages", "value": value}]}],
    }
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:
        for expected in [200, 200, 400]:
            if expected == 400:
                value["errors"] = [None]
            raw = json.dumps(data).encode()
            response = await client.post(
                "/api/v1/webhooks/whatsapp",
                content=raw,
                headers={
                    "x-hub-signature-256": "sha256="
                    + hmac.digest(b"fixture", raw, "sha256").hex()
                },
            )
            assert response.status_code == expected
    rows = list(await m2_session.scalars(select(AuditLog)))
    assert len(rows) == 1 and rows[0].new_values == {"codes": [130429]}


async def test_faq_and_preferences(m2_session):
    s = m2_session
    await send(s, "help", 1)
    chat = await send(s, "1", 2)
    assert len(chat.context["actions"]) == 10
    await send(s, "5", 3)
    assert (
        "minimum"
        in (await s.scalar(select(Message).order_by(Message.id.desc()))).content["text"]
    )
    with pytest.raises(ValueError):
        MessagingPreferences(paused_events=["invalid"])


async def test_owner_pause_holds_template_before_delivery(m2_session):
    from app.modules.notifications.provider import MockNotificationProvider
    from app.modules.notifications.service import queue_event
    from app.modules.notifications.worker import process_notification_work
    from app.modules.settings.models import BusinessSettings

    s = m2_session
    order, *_ = await pending_stock_order(s)
    settings = await s.get(BusinessSettings, 1)
    settings.messaging = MessagingPreferences(
        paused_events=["order_received"]
    ).model_dump()
    record = await queue_event(s, order, "order_received", "test")
    await s.commit()
    assert (
        await process_notification_work(
            s, MockNotificationProvider(), {"order_received": "order_received"}
        )
        == 1
    )
    assert record.requires_review and record.last_error == "paused_by_owner"
    assert record.attempt_count == 0 and not record.provider_message_id


async def test_media_download_checks_identity_and_decodes_image():
    from io import BytesIO

    from PIL import Image

    from app.modules.whatsapp.meta import download

    stream = BytesIO()
    Image.new("RGB", (2, 2)).save(stream, format="PNG")
    data = stream.getvalue()

    def respond(request):
        if request.url.host == "graph.facebook.com":
            assert request.url.params["phone_number_id"] == "11"
            return httpx.Response(
                200,
                json={
                    "id": "123",
                    "mime_type": "image/png",
                    "file_size": len(data),
                    "url": "https://lookaside.fbsbx.com/fixture",
                },
            )
        return httpx.Response(200, content=data, headers={"content-type": "image/png"})

    transport = httpx.MockTransport(respond)
    assert await download(cfg(), "123", "image", transport) == (data, "image/png")
    with pytest.raises(ValueError):
        await download(cfg(), "124", "image", transport)
    data = data[:12]
    with pytest.raises(ValueError):
        await download(cfg(), "123", "image", transport)


async def test_expired_recent_choice_does_not_grant_access(m2_session):
    s = m2_session
    chat = await send(s, "track", 1)
    chat.context = {
        **chat.context,
        "verified": {"A" * 32: 1},
        "actions": ["recent:" + "A" * 32],
    }
    await s.commit()
    await send(s, "1", 2)
    result = await s.scalar(select(Message).order_by(Message.id.desc()))
    assert "Verification expired" in result.content["text"]
