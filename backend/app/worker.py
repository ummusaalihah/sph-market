"""Standalone payment reconciliation and housekeeping worker.

Run with: uv run python -m app.worker
"""

import asyncio
import logging

from app.core.config import settings
from app.db.session import create_engine, create_session_factory
from app.modules.notifications.provider import select_notification_provider
from app.modules.notifications.worker import process_notification_work
from app.modules.orders.receipt import generate_next
from app.modules.orders.service import clean_expired_rate_limits, release_expired_unpaid
from app.modules.payments.provider import select_payment_provider
from app.modules.payments.worker import process_webhook_work, reconcile_pending_payment
from app.modules.pricing.fx import configured_provider, scheduled_refresh
from app.modules.procurement.worker import close_expired_batch
from app.modules.refunds.worker import process_refund_work
from app.modules.rollovers.worker import expire_rollover_proposals

logger = logging.getLogger(__name__)


async def main() -> None:
    provider = select_payment_provider(settings)
    notification_provider = select_notification_provider(settings)
    fx_provider = configured_provider(settings)
    engine = create_engine(settings)
    factory = create_session_factory(engine)
    try:
        while True:
            try:
                async with factory() as session:
                    worked = await process_webhook_work(session, provider)
                    worked += await reconcile_pending_payment(session, provider)
                    worked += await process_refund_work(session, provider)
                    worked += await expire_rollover_proposals(session)
                    worked += await generate_next(session, settings)
                    worked += await process_notification_work(
                        session,
                        notification_provider,
                        settings.whatsapp_templates,
                        config=settings,
                        amount_templates=settings.whatsapp_amount_templates,
                    )
                    worked += await scheduled_refresh(session, fx_provider)
                    worked += await close_expired_batch(session)
                    await release_expired_unpaid(session)
                    await clean_expired_rate_limits(session)
                await asyncio.sleep(1 if worked else 10)
            except Exception:
                logger.exception("Payment worker iteration failed")
                await asyncio.sleep(10)
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
