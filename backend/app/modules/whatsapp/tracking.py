import re
import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.exceptions import ResourceNotFoundError
from app.modules.orders.guest import authorize, summary
from app.modules.orders.models import CheckoutRequest, Order
from app.modules.orders.service import fingerprint

from .cart import origin
from .catalogue import LABELS, date
from .models import Conversation, Handoff, Message
from .schemas import Content
from .service import simulator


def linked(reference):
    return (
        select(Conversation)
        .join(Handoff)
        .join(CheckoutRequest, CheckoutRequest.idempotency_key == Handoff.checkout_key)
        .where(
            CheckoutRequest.scope == "web",
            CheckoutRequest.result.contains({"orders": [{"reference": reference}]}),
        )
    )


async def tracking(session, chat, ctx, action, raw, menu, config):
    site = origin(config)
    now = datetime.now(UTC)
    ctx.verified = {
        ref: expiry for ref, expiry in ctx.verified.items() if expiry > now.timestamp()
    }
    if action == "track":
        return menu(
            chat,
            ctx,
            "track",
            f"Enter your 32-character order reference. Never send card details.\nOrders on this device: {site}/my-orders",
            [(f"recent:{ref}", f"Order …{ref[-8:]}") for ref in ctx.verified],
        )
    if action and action.startswith("recent:"):
        raw = action[7:]
        if raw not in ctx.verified:
            return Content(text="Verification expired. Enter the full order reference.")
    elif action is not None or chat.state != "track":
        return
    ref = raw.upper()
    denied = Content(
        text=f"We couldn’t verify that order. Check the reference or use {site}/orders/track"
    )
    if not re.fullmatch("[A-F0-9]{32}", ref):
        return denied
    q = select(Order).where(Order.reference == ref)
    if chat.provider == "mock":
        if not await session.scalar(linked(ref).where(Conversation.id == chat.id)):
            return denied
    else:
        q = q.where(Order.customer_phone == "+" + chat.sender)
    order = await session.scalar(q)
    if not order:
        return denied
    ctx.verified[ref] = int(now.timestamp()) + 900
    if len(ctx.verified) > 5:
        del ctx.verified[min(ctx.verified, key=ctx.verified.get)]
    data = await summary(session, order)
    lines = [ref, LABELS[order.purchase_type] + " · " + order.status.replace("_", " ")]
    lines.extend(
        f"{i['product_name'][:42]} · {i['variant_name'][:24]} × {i['quantity']}"
        for i in data["items"][:4]
    )
    lines.append(
        f"Paid ₦{data['paid_amount']} · Amount remaining ₦{data['outstanding_balance']}"
    )
    if order.status == "ready":
        lines.append(
            "Ready for pickup. Check the collection instructions on your order."
        )
    if len(data["items"]) > 4:
        lines.append("See the complete item list on the website.")
    lines.append(f"Refunded ₦{data['refunded']}")
    batch = data["batch"]
    if batch:
        lines.append(batch["reference"] + " · " + batch["shipping_method"])
        if batch["estimated_arrival_at"]:
            lines.append("Estimated arrival " + date(batch["estimated_arrival_at"]))
    if data["rollover_available"]:
        lines.append("Review your options to join the next batch on the website.")
    if data["can_pay"]:
        lines.append(
            "Review the permitted instalment or pay the balance on your checkout device."
        )
    receipts = sum(bool(p["receipt"]) for p in data["attempts"])
    lines.append(
        f"PDF receipts: {receipts}. View payments and receipts securely: {site}/my-orders\nOther device: {site}/orders/track"
    )
    if site and order.guest_digest and (receipts or data["can_pay"]):
        token = secrets.token_urlsafe(32)
        session.add(
            Handoff(
                digest=fingerprint(token),
                conversation_id=chat.id,
                order_id=order.id,
                cart={},
                expires=now + timedelta(minutes=10),
            )
        )
        lines.insert(
            1,
            f"Payments and receipts · checkout device only · one use within 10 minutes\n{site}/orders/track#wa={token}",
        )
    result = menu(
        chat,
        ctx,
        "order",
        "\n".join(lines),
        [("track", "Another order"), ("admin", "Ask for help"), ("main", "Main menu")],
    )
    if receipts and chat.provider == "mock":
        result.receipt_order = ref
    return result


async def open_order(session, token, device, config):
    grant = await session.get(Handoff, fingerprint(token), with_for_update=True)
    if (
        not grant
        or not grant.order_id
        or grant.device
        or grant.expires <= datetime.now(UTC)
    ):
        raise ResourceNotFoundError()
    chat = await session.get(Conversation, grant.conversation_id)
    order = await session.get(Order, grant.order_id)
    if chat.provider == "mock":
        if not simulator(config) or not await session.scalar(
            linked(order.reference).where(Conversation.id == chat.id)
        ):
            raise ResourceNotFoundError()
    elif (
        not config.whatsapp_bot_enabled
        or chat.business != config.whatsapp_phone_number_id
        or order.customer_phone != "+" + chat.sender
    ):
        raise ResourceNotFoundError()
    verified = await authorize(session, device, order.reference)
    result = await summary(session, verified)
    grant.device = device
    await session.commit()
    return result


async def capture_notification(session, notification, config):
    """Mirror an already accepted mock template. Never send a second notification."""
    order = await session.get(Order, notification.order_id)
    if order.source != "whatsapp":
        return
    chat = await session.scalar(
        linked(order.reference).where(Conversation.provider == "mock")
    )
    if not chat:
        return
    updates = {
        "batch_schedule_changed": "We’ve updated your batch schedule.",
        "order_received": "We’ve received your order.",
        "payment_confirmed": "We’ve confirmed your payment.",
        "balance_payment_confirmed": "We’ve confirmed your balance payment.",
        "order_ready": "Your order is ready for pickup. Bring your order reference.",
        "order_cancelled": "Your order has been cancelled.",
        "refund_confirmed": "We’ve confirmed your refund.",
        "moq_unsuccessful": "Your group buy fell short. Contact us about your options.",
        "moq_rollover_confirmed": "We’ve moved your order to the new batch.",
    }
    body = f"{updates[notification.event_type]}\nOrder reference: {order.reference}"
    amounts = notification.payload.get("amount_parameters")
    if amounts and notification.event_type in (
        "payment_confirmed",
        "balance_payment_confirmed",
    ):
        body += f"\nCredited ₦{amounts[1]} · Amount remaining ₦{amounts[2]}\nReceipts: {origin(config)}/my-orders"
    now = datetime.now(UTC)
    session.add(
        Message(
            conversation_id=chat.id,
            provider="mock",
            business=chat.business,
            external="notification-" + str(notification.id),
            direction="notification",
            content=Content(kind="template", text=body).model_dump(),
            status="sent",
            stamp=now,
            due=now,
        )
    )
