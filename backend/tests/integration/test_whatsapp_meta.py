import hmac
import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.whatsapp import meta
from app.modules.whatsapp.models import Message
from app.modules.whatsapp.schemas import Content

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


def cfg():
    return Settings(
        _env_file=None,
        notification_provider="meta",
        whatsapp_bot_enabled=True,
        whatsapp_phone_number_id="11",
        whatsapp_business_account_id="22",
        whatsapp_app_secret="fixture",
        whatsapp_access_token="fixture",
        whatsapp_verify_token="fixture",
        storefront_origin="https://store.invalid",
    )


@pytest.mark.parametrize(
    ("code", "state"),
    [
        (200, "accepted"),
        (400, "failed"),
        (401, "failed"),
        (429, "retryable"),
        (500, "ambiguous"),
    ],
)
async def test_send(code, state):
    def respond(request):
        assert (
            json.loads(request.content)["interactive"]["action"]["buttons"][0]["reply"][
                "id"
            ]
            == "1:1"
        )
        return httpx.Response(code, json={"messages": [{"id": "wamid.123"}]})

    body = Content(
        kind="buttons", text="Select", choices=[{"id": "1:1", "title": "Shop"}]
    )
    result = await meta.send(cfg(), "123456789", body, httpx.MockTransport(respond))
    assert result.status == state


async def test_webhook(m2_session):
    app = create_app(cfg())

    async def db():
        yield m2_session

    app.dependency_overrides[get_db] = db
    message = {
        "from": "2348000000000",
        "id": "wamid.1",
        "timestamp": str(int(datetime.now(UTC).timestamp())),
        "type": "interactive",
        "interactive": {
            "type": "list_reply",
            "list_reply": {"id": "9:2", "title": "ignored"},
        },
    }
    value = {"metadata": {"phone_number_id": "11"}, "messages": [message]}
    data = {
        "object": "whatsapp_business_account",
        "entry": [{"id": "22", "changes": [{"field": "messages", "value": value}]}],
    }
    url = "/api/v1/webhooks/whatsapp"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://testserver"
    ) as client:

        async def post(secret=b"fixture"):
            body = json.dumps(data).encode()
            return await client.post(
                url,
                content=body,
                headers={
                    "x-hub-signature-256": "sha256="
                    + hmac.digest(secret, body, "sha256").hex()
                },
            )

        assert (await post(b"wrong")).status_code == 403
        for _ in range(2):
            assert (await post()).status_code == 200
        rows = list(await m2_session.scalars(select(Message)))
        assert len(rows) == 1 and rows[0].content["text"] == "9:2"
        value["metadata"]["phone_number_id"] = "99"
        assert (await post()).status_code == 400
    assert not Settings(_env_file=None).whatsapp_bot_enabled
    with pytest.raises(ValueError):
        Settings(_env_file=None, whatsapp_bot_enabled=True)


async def test_media_redirect():
    def respond(request):
        return httpx.Response(
            200,
            json={
                "url": "https://example.invalid/",
                "id": "123",
                "mime_type": "image/jpeg",
                "file_size": 10,
            },
        )

    with pytest.raises(ValueError):
        await meta.download(cfg(), "123", "image", httpx.MockTransport(respond))


async def test_delivery_order(m2_session):
    from app.modules.whatsapp.models import Conversation
    from app.modules.whatsapp.service import accept, enqueue

    s = m2_session
    event = meta.normalize(
        {
            "type": "image",
            "image": {"id": "333", "mime_type": "image/jpeg"},
            "from": "2348000000001",
            "id": "wamid.test",
            "timestamp": "1700000000",
        },
        "11",
    )
    assert event.content.media == "333"
    chat = await s.get(Conversation, await accept(s, event))
    enqueue(s, chat, Content(text="Test"))
    await s.flush()
    row = await s.scalar(select(Message).filter_by(direction="bot"))
    row.external = "wamid.out"
    row.status = "accepted"
    await s.flush()
    for state in ["delivered", "sent", "read", "failed", "sent"]:
        assert await meta.apply_status(s, "11", {"id": "wamid.out", "status": state})
    assert row.status == "read"
