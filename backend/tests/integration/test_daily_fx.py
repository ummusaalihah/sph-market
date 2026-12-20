from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.modules.identity.dependencies import current_user
from app.modules.identity.models import Permission, Role, User
from app.modules.pricing.fx import (
    ExchangeRateAPI,
    configured_provider,
    refresh,
    scheduled_refresh,
)
from app.modules.pricing.models import CurrencySettings, ExchangeRate
from app.modules.pricing.service import set_manual_rate
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)
pytestmark = pytest.mark.asyncio


def feed(**changes):
    now = int(datetime.now(UTC).timestamp())
    return {
        "result": "success",
        "base_code": "CNY",
        "rates": {"NGN": 211.12345678},
        "time_last_update_unix": now - 300,
        "time_next_update_unix": now + 86000,
        **changes,
    }


async def test_daily_provider_roundtrip_and_manual_override(m2_session):
    assert isinstance(configured_provider(Settings(_env_file=None)), ExchangeRateAPI)
    assert configured_provider(Settings(_env_file=None, fx_provider="disabled")) is None
    await pending_stock_order(m2_session)
    actor = await m2_session.scalar(select(User.id))
    data = feed()

    def respond(request):
        assert not m2_session.in_transaction()
        assert str(request.url) == "https://open.er-api.com/v6/latest/CNY"
        return httpx.Response(200, json=data)

    provider = ExchangeRateAPI(httpx.MockTransport(respond))
    result = await refresh(m2_session, provider, "CNY", test=True, actor=actor)
    assert result["rate"] == "211.12345678" and not result["stale"]
    assert await m2_session.get(CurrencySettings, "CNY") is None
    await refresh(m2_session, provider, "CNY", activate=True, actor=actor)
    row = await m2_session.get(CurrencySettings, "CNY")
    assert row.update_mode == "automatic"
    assert row.next_refresh_at.timestamp() == data["time_next_update_unix"]
    assert await scheduled_refresh(m2_session, provider) == 0
    await refresh(m2_session, provider, "CNY", actor=actor)
    assert await m2_session.scalar(select(func.count(ExchangeRate.id))) == 1
    data["time_last_update_unix"] -= 3 * 3600
    sample = await refresh(m2_session, provider, "CNY", test=True)
    assert sample["stale"] and sample["max_age_minutes"] == 120
    with pytest.raises(ValueError, match="stale"):
        await refresh(m2_session, provider, "CNY", actor=actor)
    assert await m2_session.scalar(
        select(ExchangeRate.rate).where(ExchangeRate.is_active)
    ) == Decimal("211.12345678")
    await set_manual_rate(m2_session, "CNY", Decimal(220), "buyer", actor)
    assert await scheduled_refresh(m2_session, provider) == 0
    assert (await m2_session.get(CurrencySettings, "CNY")).update_mode == "manual"


@pytest.mark.parametrize(
    "bad",
    [
        {"result": "error"},
        {"base_code": "USD"},
        {"rates": {"USD": 1}},
        {"rates": {"NGN": True}},
        {"rates": {"NGN": 0}},
        {"rates": {"NGN": -1}},
        {
            "time_last_update_unix": int(
                (datetime.now(UTC) + timedelta(hours=1)).timestamp()
            )
        },
    ],
)
async def test_invalid_feed_is_never_applied(m2_session, bad):
    provider = ExchangeRateAPI(
        httpx.MockTransport(lambda _: httpx.Response(200, json=feed(**bad)))
    )
    with pytest.raises(ValueError, match="Refresh failed"):
        await refresh(m2_session, provider, "CNY", activate=True)
    assert await m2_session.get(CurrencySettings, "CNY") is None


async def test_provider_rejects_redirect_and_unlisted_pair():
    urls = []

    def respond(request):
        urls.append(request.url)
        return httpx.Response(302, headers={"Location": "https://example.test"})

    provider = ExchangeRateAPI(httpx.MockTransport(respond))
    with pytest.raises(httpx.HTTPStatusError):
        await provider.observe("USD")
    with pytest.raises(ValueError):
        await provider.observe("NGN")
    assert len(urls) == 1


async def test_owner_edits_global_rate_and_checks_provider(m2_session):
    owner = User(
        full_name="Owner",
        username="fx-owner",
        email="fx@example.test",
        password_hash="unused",
        password_changed_at=datetime.now(UTC),
        role=Role(
            name="owner",
            permissions=[
                Permission(code="exchange_rates.read"),
                Permission(code="exchange_rates.update"),
            ],
        ),
    )
    m2_session.add(owner)
    await m2_session.flush()
    app = create_app(Settings(_env_file=None, jwt_secret="s" * 40))

    async def db():
        yield m2_session

    async def user():
        return owner

    data = feed()
    app.dependency_overrides[get_db] = db
    app.dependency_overrides[current_user] = user
    app.state.fx_provider = ExchangeRateAPI(
        httpx.MockTransport(lambda _: httpx.Response(200, json=data))
    )
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app),
        base_url="http://testserver/api/v1/admin/",
    ) as client:
        manual = {"base_currency": "CNY", "rate": "210.32", "source": "Supplier quote"}
        assert (
            await client.post("exchange-rates/manual", json=manual)
        ).status_code == 201
        (row,) = (await client.get("currencies")).json()
        assert row["provider"] == "ExchangeRate-API" and row["update_mode"] == "manual"
        assert Decimal(row["rate"]) == Decimal("210.32")
        assert (await client.post("currencies/CNY/test")).json()[
            "rate"
        ] == "211.12345678"
        assert (await client.post("currencies/CNY/refresh")).status_code == 409
        assert (
            await client.post("currencies/CNY/refresh?activate=true")
        ).status_code == 200
        manual["rate"] = "215.45"
        assert (
            await client.post("exchange-rates/manual", json=manual)
        ).status_code == 201
        (after,) = (await client.get("currencies")).json()
        assert after["update_mode"] == "manual" and after["next_refresh_at"] is None
        assert Decimal(after["rate"]) == Decimal("215.45")
