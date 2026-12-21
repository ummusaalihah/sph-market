import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import UUID

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.catalogue.models import Product, ProductVariant
from app.modules.orders.schemas import QuoteRequest
from app.modules.orders.service import fingerprint, make_quote, money
from app.modules.payments.service import outstanding_balance

from .catalogue import date
from .models import Conversation, Handoff
from .service import simulator


def origin(config):
    return config.storefront_origin.rstrip("/") or (
        "http://localhost:3000" if config.app_env != "production" else ""
    )


async def quote(session, cart, config):
    return await make_quote(
        session,
        QuoteRequest(
            items=[{"offer_id": k, "quantity": v} for k, v in cart.items()],
            fulfilment_method="pickup",
        ),
        config.jwt_secret,
    )


async def review(session, chat, ctx, action, menu, config):
    if action == "clear":
        return menu(
            chat,
            ctx,
            "clear",
            "Clear the entire cart?",
            [("empty", "Yes, clear cart"), ("cart", "Keep items")],
        )
    if action == "empty":
        ctx.link = None
        ctx.cart = {}
    if action and action.startswith("line:"):
        ctx.offer = UUID(action[5:])
        return menu(
            chat,
            ctx,
            "line",
            "Manage this item",
            [
                ("edit", "Change quantity"),
                ("remove", "Remove item"),
                ("cart", "Keep item"),
            ],
        )
    if action == "edit":
        return menu(chat, ctx, "edit", "Enter the new quantity.")
    if action == "remove":
        return menu(
            chat,
            ctx,
            "remove",
            "Remove this item?",
            [("drop", "Yes, remove"), ("cart", "Keep item")],
        )
    if action == "drop":
        ctx.link = None
        ctx.cart.pop(str(ctx.offer), None)
    if action not in (
        "cart",
        "checkout",
        "drop",
        "empty",
        "more_items",
        "previous_items",
    ):
        return
    if not ctx.cart:
        return menu(
            chat, ctx, "cart", "Your cart is empty.", [("shop", "Continue shopping")]
        )
    ctx.offset = max(
        0,
        ctx.offset + 5
        if action == "more_items"
        else ctx.offset - 5
        if action == "previous_items"
        else 0,
    )
    options = []
    try:
        result = await quote(session, ctx.cart, config)
    except ConflictError as exc:
        result = None
        text = exc.message + " Edit or remove an item."
        lines = [(k, f"Item {i} × {v}") for i, (k, v) in enumerate(ctx.cart.items(), 1)]
    if result:
        groups = result["groups"]
        digest = fingerprint(groups)
        if action == "checkout" and ctx.quote == digest and origin(config):
            token = secrets.token_urlsafe(32)
            ctx.link = fingerprint(token)
            session.add(
                Handoff(
                    digest=ctx.link,
                    conversation_id=chat.id,
                    expires=datetime.now(UTC) + timedelta(minutes=10),
                    cart=ctx.cart,
                )
            )
            return menu(
                chat,
                ctx,
                "checkout",
                f"Review your order and payment options within 10 minutes. Keep this link private. Type Cart for a new link.\n{origin(config)}/checkout#wa={token}",
            )
        text = (
            "Updated quotation. Please review again."
            if ctx.quote and ctx.quote != digest
            else "Your cart · pickup"
        )
        if len(groups) > 1:
            text += f"\n{len(groups)} separate orders. Choose which groups to pay for at checkout. Other items stay in your cart."
        ctx.quote = digest
        lines = []
        for g in groups:
            text += f"\n{g['batch_name'] or 'Available now'} · {g['shipping_method'] or 'pickup'}\nItems ₦{g['subtotal']} + shipping ₦{g['shipping_total']}\nTotal ₦{g['total_amount']} · minimum ₦{g['required_initial_payment']}"
            later = outstanding_balance(
                Decimal(g["total_amount"]), Decimal(g["required_initial_payment"])
            )
            text += f"\nAfter minimum payment: ₦{money(later)} remaining"
            if g["closes_at"]:
                text += "\nCloses " + date(datetime.fromisoformat(g["closes_at"]))
            lines.extend(
                (
                    i["offer_id"],
                    f"{i['product_name']} · {i['variant_name']} × {i['quantity']}",
                )
                for i in g["items"]
            )
        if origin(config):
            options.append(("checkout", "Review checkout"))
    options.extend([("shop", "Continue shopping"), ("clear", "Clear cart")])
    options.extend(
        ("line:" + k, "Edit item " + str(i), label)
        for i, (k, label) in enumerate(
            lines[ctx.offset : ctx.offset + 5], ctx.offset + 1
        )
    )
    if ctx.offset:
        options.append(("previous_items", "Previous items"))
    if len(lines) > ctx.offset + 5:
        options.append(("more_items", "More items"))
    return menu(chat, ctx, "cart", text, options)


async def lookup(session, token, device, config):
    row = await session.get(Handoff, fingerprint(token), with_for_update=True)
    if (
        not row
        or row.order_id
        or row.device not in (None, device)
        or row.expires <= datetime.now(UTC)
    ):
        raise ResourceNotFoundError()
    chat = await session.get(Conversation, row.conversation_id, with_for_update=True)
    if chat.provider == "meta" and (
        not config.whatsapp_bot_enabled
        or chat.business != config.whatsapp_phone_number_id
    ):
        raise ResourceNotFoundError()
    if chat.provider == "mock" and not simulator(config):
        raise ResourceNotFoundError()
    if (
        row.checkout_key
        or chat.context.get("link") != row.digest
        or chat.context.get("cart") != row.cart
    ):
        raise ConflictError("Request a new link from your WhatsApp cart.")
    return row, chat


async def claim(session, token, device, config):
    row, chat = await lookup(session, token, device, config)
    result = await quote(session, row.cart, config)
    if fingerprint(result["groups"]) != chat.context.get("quote"):
        raise ConflictError("Purchase terms changed; request a new quote")
    lines = []
    for group in result["groups"]:
        for item in group["items"]:
            variant = await session.get(ProductVariant, UUID(item["variant_id"]))
            product = await session.get(Product, variant.product_id)
            lines.append(
                {
                    "productSlug": product.slug,
                    "productName": product.name,
                    "variantId": str(variant.id),
                    "variantName": variant.name,
                    "offerId": item["offer_id"],
                    "quantity": item["quantity"],
                    "purchaseType": group["purchase_type"],
                    "unitPrice": item["unit_price"],
                    "unitShippingFee": item["unit_shipping_fee"],
                }
            )
    row.device = device
    await session.commit()
    return lines


async def consume(session, token, device, config, payload, groups):
    row, chat = await lookup(session, token, device, config)
    if not device or row.device != device or not payload.acceptance:
        raise ResourceNotFoundError()
    if chat.provider == "meta" and payload.customer.phone_number != "+" + chat.sender:
        raise ResourceNotFoundError()
    remaining = dict(row.cart)
    for group in groups:
        for item in group["items"]:
            if remaining.pop(item["offer_id"], None) != item["quantity"]:
                raise ConflictError("Cart changed")
    row.checkout_key = payload.idempotency_key
    chat.context = {
        **chat.context,
        "cart": remaining,
        "link": None,
        "actions": [],
        "quote": None,
    }
    chat.state = "main"
