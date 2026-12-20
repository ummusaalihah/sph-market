import asyncio
from datetime import UTC, datetime, timedelta
from threading import Event

import pytest
from sqlalchemy import select, update

from app.core.config import Settings
from app.core.exceptions import ProviderUnavailableError
from app.modules.orders import receipt
from app.modules.payments.models import Payment
from app.modules.payments.provider import VerificationResult
from app.modules.payments.service import apply_verified_result
from tests.integration.test_payments_m5 import pending_stock_order

pytest_plugins = ("tests.integration.m2_fixtures",)


@pytest.mark.asyncio
async def test_download_and_worker_share_recoverable_render_claim(
    m2_schema, db_session_factory, monkeypatch
):
    config = Settings(_env_file=None)
    async with db_session_factory() as session:
        _, _, _, payment = await pending_stock_order(session)
        identifier = payment.id
        proof = VerificationResult(
            payment.reference, "success", 10000, "NGN", "receipt"
        )
        await apply_verified_result(session, identifier, proof)
        await session.commit()

    started = asyncio.Event()
    release = Event()
    loop = asyncio.get_running_loop()
    calls = []

    def render(data, config):
        calls.append(data["receipt"])
        loop.call_soon_threadsafe(started.set)
        assert release.wait(5)
        return b"%PDF-synthetic"

    monkeypatch.setattr(receipt, "render_receipt", render)
    async with db_session_factory() as download, db_session_factory() as peer:
        task = asyncio.create_task(receipt.ensure_pdf(download, identifier, config))
        try:
            await asyncio.wait_for(started.wait(), 3)
            assert not download.in_transaction()
            assert await receipt.generate_next(peer, config) == 0
            with pytest.raises(ProviderUnavailableError):
                await receipt.ensure_pdf(peer, identifier, config)
        finally:
            task.cancel()
            release.set()
            await asyncio.gather(task, return_exceptions=True)
        assert task.cancelled() and len(calls) == 1

    async with db_session_factory() as restarted:
        assert await restarted.scalar(select(Payment.receipt_pdf)) is None
        await restarted.execute(
            update(Payment)
            .where(Payment.id == identifier)
            .values(receipt_next_attempt=datetime.now(UTC) - timedelta(seconds=1))
        )
        await restarted.commit()
        assert await receipt.generate_next(restarted, config) == 1
        assert (
            await receipt.ensure_pdf(restarted, identifier, config) == b"%PDF-synthetic"
        )
        assert len(calls) == 2
