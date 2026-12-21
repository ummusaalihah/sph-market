from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.core.exceptions import ApplicationError
from app.modules.catalogue.models import Category
from app.modules.catalogue.router import public_product, public_products
from app.modules.orders.schemas import QuoteRequest
from app.modules.orders.service import calculate_groups

from .schemas import Content
from .service import enqueue

LABELS = {"in_stock": "Available now", "preorder": "Preorder", "moq": "Group purchase"}
PAGE = 6


def date(value):
    return value.astimezone(ZoneInfo("Africa/Lagos")).strftime("%d %b %Y, %H:%M WAT")


def describe(o):
    label = LABELS[o["purchase_type"]]
    if o["moq_qualification_mode"] == "single_buyer":
        label = "Single buyer"
    details = [
        f"{label} · ₦{Decimal(o['selling_price']):,.2f}",
        f"Min {o['min_order_quantity']} · shipping ₦{Decimal(o['shipping_fee']):,.2f}",
    ]
    if o["purchase_type"] == "in_stock":
        details.append(f"Available: {o['max_order_quantity']}")
    if o["moq_min_quantity"]:
        details.append(f"Target: {o['moq_min_quantity']} units")
    if o["closes_at"]:
        details.append(f"{o['shipping_method']} · closes {date(o['closes_at'])}")
    if o["estimated_arrival_at"]:
        details.append("Est. arrival " + date(o["estimated_arrival_at"]))
    return "\n".join(details)


def page(ctx, options, total):
    if ctx.offset:
        options.append(("prev", "Previous page"))
    if ctx.offset + PAGE < total:
        options.append(("next", "Next page"))
    return options


async def browse(session, chat, ctx, action, raw, menu):
    if action == "search":
        return menu(chat, ctx, "search", "Type a product name or keyword.")
    if action == "category_search":
        return menu(chat, ctx, "category_search", "Type part of a category name.")
    if action in ("prev", "next"):
        ctx.offset = max(0, ctx.offset + (PAGE if action == "next" else -PAGE))
        action = chat.state
    elif action != "products":
        ctx.offset = 0
    if action == "categories" and chat.state != "categories":
        ctx.category = ctx.search = None
    if action and action.startswith("cat:"):
        ctx.category = action[4:]
        ctx.search = None
        action = "categories"
    if not action and chat.state in ("search", "category_search"):
        ctx.search = raw[:120]
        ctx.category = ctx.purchase = None
        action = "categories" if chat.state == "category_search" else "products"
    if action == "categories":
        q = select(Category).filter_by(is_active=True)
        if ctx.search:
            q = q.where(Category.name.icontains(ctx.search, autoescape=True))
        else:
            q = q.where(
                Category.parent_id == (UUID(ctx.category) if ctx.category else None)
            )
        rows = (
            await session.scalars(
                q.order_by(Category.name).offset(ctx.offset).limit(PAGE + 1)
            )
        ).all()
        options = [("cat:" + str(c.id), c.name) for c in rows[:PAGE]]
        if ctx.category:
            options.insert(0, ("category_items", "See products here"))
        page(ctx, options, ctx.offset + len(rows))
        options.append(("category_search", "Search categories"))
        return menu(
            chat,
            ctx,
            "categories",
            "Browse categories" if rows else "No subcategories found.",
            options,
        )
    if action in LABELS or action == "category_items":
        ctx.purchase = action if action in LABELS else None
        if ctx.purchase:
            ctx.category = None
        ctx.search = None
        action = "products"
    if action == "products":
        category = (
            await session.get(Category, UUID(ctx.category)) if ctx.category else None
        )
        result = await public_products(
            search=ctx.search,
            category=category.slug if category else None,
            purchase_type=ctx.purchase,
            availability="available",
            min_price=None,
            max_price=None,
            offset=ctx.offset,
            limit=PAGE,
            session=session,
        )
        options = []
        for item in result["items"]:
            p = await public_product(item["slug"], session)
            offers = [
                o
                for o in p["offers"]
                if not ctx.purchase or o["purchase_type"] == ctx.purchase
            ]
            if not offers:
                continue
            best = min(offers, key=lambda o: Decimal(o["selling_price"]))
            options.append(
                (
                    "product:" + p["slug"],
                    p["name"],
                    describe(best).splitlines()[0]
                    + (" · " + date(best["closes_at"]) if best["closes_at"] else ""),
                )
            )
        if not options:
            return menu(
                chat,
                ctx,
                "empty",
                "No matches. Try another search or ask us to source it.",
                [
                    ("search", "Search again"),
                    ("categories", "Browse categories"),
                    ("custom", "Request a product"),
                    ("admin", "Speak to an admin"),
                ],
            )
        page(ctx, options, result["total"])
        return menu(
            chat,
            ctx,
            "products",
            "Choose a product · starting prices",
            [*options, ("shop", "Change filter"), ("search", "Search")],
        )
    if action and action.startswith("product:"):
        ctx.product = action[8:]
        action = "variants"
    if action and action.startswith("variant:"):
        ctx.variant = UUID(action[8:])
        action = "offers"
    if action and action.startswith("offer:"):
        ctx.offer = UUID(action[6:])
        action = "quantity"
    if action in ("variants", "offers", "quantity"):
        p = await public_product(ctx.product, session)
        offers = [
            o
            for o in p["offers"]
            if not ctx.purchase or o["purchase_type"] == ctx.purchase
        ]
        variants = [
            v for v in p["variants"] if any(o["variant_id"] == v["id"] for o in offers)
        ]
        if action == "variants":
            options = [
                (
                    "variant:" + str(v["id"]),
                    v["name"],
                    " · ".join(map(str, v["attributes"].values())),
                )
                for v in variants
            ]
            text = (
                p["name"]
                + "\n"
                + (p["description"] or "")[:380]
                + "\nChoose a variant."
            )
        else:
            offers = [o for o in offers if o["variant_id"] == ctx.variant]
            if action == "quantity":
                offer = next((o for o in offers if o["id"] == ctx.offer), None)
                if not offer:
                    return Content(text="Offer unavailable. Type Shop to try again.")
                return menu(
                    chat,
                    ctx,
                    "quantity",
                    describe(offer) + "\nHow many would you like?",
                )
            options = [
                (
                    "offer:" + str(o["id"]),
                    describe(o).split(" · ")[0],
                    describe(o).replace("\n", " · "),
                )
                for o in offers
            ]
            text = p["name"] + " · Choose how to buy"
        images = p["images"]
        image = next(
            (
                i
                for i in images
                if action == "offers" and i["variant_id"] == ctx.variant
            ),
            images[0] if images else None,
        )
        if image and ctx.offset == 0:
            enqueue(
                session,
                chat,
                Content(kind="image", media=image["image_url"], text=p["name"]),
            )
        if not options:
            return menu(chat, ctx, "empty", "No longer available.", [("shop", "Shop")])
        return menu(
            chat,
            ctx,
            action,
            text,
            page(ctx, options[ctx.offset : ctx.offset + PAGE], len(options)),
        )
    if action is None and chat.state in ("quantity", "edit"):
        if (
            not raw.isascii()
            or not raw.isdigit()
            or len(raw) > 5
            or not 1 <= int(raw) <= 10000
        ):
            return Content(text="Enter a whole quantity from 1 to 10,000.")
        key = str(ctx.offer)
        qty = int(raw) + (ctx.cart.get(key, 0) if chat.state == "quantity" else 0)
        if qty > 10000 or (len(ctx.cart) >= 100 and key not in ctx.cart):
            return Content(text="Cart limit reached. Type Cart to edit.")
        try:
            await calculate_groups(
                session,
                QuoteRequest(
                    items=[{"offer_id": key, "quantity": qty}],
                    fulfilment_method="pickup",
                ),
            )
        except ApplicationError as exc:
            return Content(text=exc.message + " Try another quantity or type Shop.")
        ctx.cart[key] = qty
        ctx.link = None
        return menu(
            chat,
            ctx,
            "added",
            "Cart updated. Availability is checked again at checkout.",
            [("cart", "View cart"), ("shop", "Continue shopping")],
        )
