from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.modules.whatsapp.models import Conversation, Message
from app.modules.whatsapp.schemas import Content, Incoming
from app.modules.whatsapp.service import accept, simulator
from app.modules.whatsapp.worker import process

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio
config = Settings(_env_file=None, whatsapp_simulator_enabled=True, jwt_secret="x" * 40)


async def send(s, text, key, **kwargs):
    event = Incoming(
        provider="mock",
        business="sandbox",
        sender="demo-A",
        external=str(key),
        stamp=datetime.now(UTC),
        content=Content(text=text),
    )
    cid = await accept(s, event, **kwargs)
    await s.commit()
    for _ in range(5):
        if not await process(s, config):
            break
    return await s.get(Conversation, cid)


async def test_capture(m2_session):
    s = m2_session
    await send(s, "hi", 1, fail=True)
    await send(s, "hi", 1)
    assert list(await s.scalars(select(Message.status).order_by(Message.id))) == [
        "processed",
        "failed",
    ]


async def test_security(client, test_app):
    assert not simulator(Settings(_env_file=None))
    test_app.state.settings.whatsapp_simulator_enabled = True
    test_app.state.settings.app_env = "production"
    assert (await client.get("/api/v1/dev/whatsapp/conversations")).status_code == 404
    with pytest.raises(ValueError):
        Content(
            kind="buttons",
            text="hi",
            choices=[{"id": str(i), "title": "x"} for i in range(4)],
        )


async def test_navigation(m2_session):
    s = m2_session
    assert (await send(s, "Hi", 1)).state == "main"
    assert (await send(s, "1", 2)).state == "shop"
    assert (await send(s, "back", 3)).state == "main"
    assert (await send(s, "oops", 4)).state == "main"
    chat = await send(s, "admin", 5)
    assert chat.mode == "human"
    await send(s, "menu", 6)
    assert chat.state == "handover"
    assert (
        await s.scalar(select(Message).order_by(Message.id.desc()))
    ).direction == "in"


async def stock_cart(s):
    from tests.integration.test_payments_m5 import pending_stock_order

    _, _, variant, _ = await pending_stock_order(s)
    variant.stock_quantity = 3
    for i, (text, state) in enumerate(
        zip(
            ["shop", "1", "1", "1", "1", "0", "4", "2"],
            [
                "shop",
                "products",
                "variants",
                "offers",
                "quantity",
                "quantity",
                "quantity",
                "added",
            ],
            strict=True,
        )
    ):
        chat = await send(s, text, i)
        assert chat.state == state
    assert list(chat.context["cart"].values()) == [2]
    assert variant.stock_quantity == 3
    return chat


async def test_selection(m2_session):
    await stock_cart(m2_session)


async def test_handoff(m2_session):
    from app.core.exceptions import ConflictError, ResourceNotFoundError
    from app.modules.orders.schemas import OrderRequest
    from app.modules.orders.service import create_orders
    from app.modules.orders.store_config import documents
    from app.modules.whatsapp.cart import claim, quote

    s = m2_session
    chat = await stock_cart(s)
    await send(s, "restart", 10)
    await send(s, "cart", 11)
    assert chat.context["quote"]
    await send(s, "1", 12)
    reply = await s.scalar(select(Message).order_by(Message.id.desc()))
    token = reply.content["text"].split("#wa=")[1]
    assert (await claim(s, token, "device", config))[0]["quantity"] == 2
    with pytest.raises(ResourceNotFoundError):
        await claim(s, token, "other", config)
    result = await quote(s, chat.context["cart"], config)
    docs = documents(config)
    payload = OrderRequest(
        customer={
            "full_name": "Test Guest",
            "whatsapp_consent": True,
            "email": "test@example.org",
            "phone_number": "+2348012345678",
        },
        quote_token=result["quote_token"],
        selected_groups=["in_stock"],
        idempotency_key="demo-checkout",
        acceptance={
            "agreed": True,
            "terms": docs["terms"]["version"],
            "refunds": docs["refunds"]["version"],
        },
    )
    args = {"guest_digest": "device", "checkout_config": config, "handoff": token}
    order = await create_orders(s, payload, config.jwt_secret, **args)
    assert chat.context["cart"] == {}
    assert await create_orders(s, payload, config.jwt_secret, **args) == order
    with pytest.raises(ConflictError):
        await claim(s, token, "device", config)
    await send(s, "track", 13)
    await send(s, "A" * 32, 14)
    assert chat.state == "track"
    await send(s, order["orders"][0]["reference"], 15)
    assert chat.state == "order"
    text = (await s.scalar(select(Message).order_by(Message.id.desc()))).content["text"]
    assert "Amount remaining" in text and "/my-orders" in text
    from app.modules.notifications.provider import MockNotificationProvider
    from app.modules.notifications.worker import process_notification_work

    provider = MockNotificationProvider()
    for _ in range(3):
        await process_notification_work(
            s, provider, {"order_received": "order_received"}, config=config
        )
    mirrored = list(
        await s.scalars(select(Message).filter_by(direction="notification"))
    )
    assert (
        len(mirrored) == 1
        and order["orders"][0]["reference"] in mirrored[0].content["text"]
    )


async def test_takeover(m2_session):
    from app.modules.audit.models import AuditLog
    from app.modules.identity.models import User
    from app.modules.whatsapp.inbox import manage
    from app.modules.whatsapp.router import Operation, history
    from tests.integration.test_payments_m5 import pending_stock_order

    s = m2_session
    await pending_stock_order(s)
    actor = await s.scalar(select(User))
    await send(s, "help", 1)
    await send(s, "2", 2)
    chat = await send(s, "Blue bag", 3)
    assert chat.reason == "Custom product request"
    for a in ["takeover", "note", "reply"]:
        await manage(s, chat, actor, Operation(action=a, text="support"))
    assert await process(s, config)
    assert all(
        m["direction"] != "note" for m in (await history(s, chat, None))["messages"]
    )
    await manage(s, chat, actor, Operation(action="resume"))
    assert (await send(s, "hello", 4)).state == "main"
    assert await s.scalar(select(AuditLog).filter_by(action="whatsapp.resume"))


async def test_concurrent_delivery(m2_schema, db_session_factory):
    import asyncio

    async def inbound(key):
        async with db_session_factory() as s:
            event = Incoming(
                provider="mock",
                business="sandbox",
                sender="demo-B",
                external=key,
                stamp=datetime.now(UTC),
                content=Content(text="menu"),
            )
            cid = await accept(s, event)
            await s.commit()
            return cid

    ids = await asyncio.gather(inbound("one"), inbound("two"), inbound("one"))
    assert len(set(ids)) == 1

    async def drain():
        async with db_session_factory() as s:
            for _ in range(5):
                if not await process(s, config):
                    break

    await asyncio.gather(drain(), drain())
    async with db_session_factory() as s:
        chat = await s.get(Conversation, ids[0])
        assert chat.context["revision"] == 2
        assert len(list(await s.scalars(select(Message)))) == 4


async def test_expired_window_and_crash(m2_session):
    from datetime import timedelta

    from app.modules.whatsapp.service import enqueue

    s = m2_session
    chat = await send(s, "hi", 1)
    chat.last_in -= timedelta(days=2)
    enqueue(s, chat, Content(text="blocked"))
    await s.commit()
    await process(s, config)
    row = await s.scalar(select(Message).order_by(Message.id.desc()))
    assert row.status == "suppressed"
    row.status = "sending"
    await s.commit()
    await process(s, config)
    assert row.status == "ambiguous"
    await send(s, "menu", 2)
    assert (
        await s.scalar(select(Message).order_by(Message.id.desc()))
    ).status == "delivered"


async def test_cart_management(m2_session):
    s = m2_session
    chat = await stock_cart(s)
    for key, cmd in enumerate(["cart", "4", "1", "1"], 10):
        await send(s, cmd, key)
    assert list(chat.context["cart"].values()) == [1]
    for key, cmd in enumerate(["cart", "3", "cancel"], 20):
        await send(s, cmd, key)
    assert chat.context["cart"]
    for key, cmd in enumerate(["cart", "4", "2", "1"], 30):
        await send(s, cmd, key)
    assert not chat.context["cart"]


async def test_simulator_auth_and_size(client, test_app, m2_session):
    from app.db.session import get_db

    async def db():
        yield m2_session

    test_app.dependency_overrides[get_db] = db
    test_app.state.settings.whatsapp_simulator_enabled = True
    assert (await client.get("/api/v1/dev/whatsapp/conversations")).status_code == 401
    assert (
        await client.post("/api/v1/dev/whatsapp/messages", content=b"x" * 33000)
    ).status_code == 413


async def test_stale_id_and_duplicate_cart(m2_session):
    from app.modules.whatsapp.conversation import respond

    s = m2_session
    chat = await stock_cart(s)
    await send(s, "2", 7)
    assert list(chat.context["cart"].values()) == [2]
    result = await respond(s, chat, Content(kind="button", text="1:1"), config)
    assert "expired" in result.text
    assert chat.state == "added"


async def test_expired_transfer(m2_session):
    from datetime import timedelta

    from app.core.exceptions import ResourceNotFoundError
    from app.modules.whatsapp.cart import claim
    from app.modules.whatsapp.models import Handoff

    s = m2_session
    chat = await stock_cart(s)
    await send(s, "cart", 10)
    await send(s, "1", 11)
    transfer = await s.get(Handoff, chat.context["link"])
    reply = await s.scalar(select(Message).order_by(Message.id.desc()))
    token = reply.content["text"].split("#wa=")[1]
    transfer.expires = datetime.now(UTC) - timedelta(minutes=1)
    await s.commit()
    with pytest.raises(ResourceNotFoundError):
        await claim(s, token, "device", config)
    assert chat.context["cart"]
