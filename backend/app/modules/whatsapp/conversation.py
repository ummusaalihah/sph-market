from uuid import UUID

from pydantic import Field

from app.core.exceptions import ApplicationError
from app.modules.settings.models import BusinessSettings
from app.modules.settings.schemas import MessagingPreferences

from .cart import origin, review
from .catalogue import browse
from .schemas import Choice, Content, Strict
from .service import pause
from .tracking import tracking


class Context(Strict):
    verified: dict[str, int] = Field(default_factory=dict, max_length=5)
    revision: int = 0
    actions: list[str] = Field(default_factory=list, max_length=10)
    cart: dict[str, int] = Field(default_factory=dict, max_length=100)
    search: str | None = None
    category: str | None = None
    purchase: str | None = None
    product: str | None = None
    variant: UUID | None = None
    offer: UUID | None = None
    offset: int = 0
    quote: str | None = None
    link: str | None = None


def menu(chat, ctx, state, text, options=()):
    ctx.revision += 1
    ctx.actions = [item[0] for item in options]
    chat.state = state
    chat.context = ctx.model_dump(mode="json")
    if not options:
        return Content(text=text[:4096])
    choices = [
        Choice(
            id=f"{ctx.revision}:{i}",
            title=title[:24],
            description=desc[0][:72] if desc else "",
        )
        for i, (_, title, *desc) in enumerate(options, 1)
    ]
    buttons = len(choices) <= 3 and all(
        len(c.title) <= 20 and not c.description for c in choices
    )
    return Content(
        kind="buttons" if buttons else "list",
        text=text[:940] + "\nChoose an option or type its number.",
        choices=choices,
    )


async def respond(session, chat, message, config):
    ctx = Context.model_validate(chat.context)
    settings = await session.get(BusinessSettings, 1)
    prefs = MessagingPreferences.model_validate(settings.messaging if settings else {})
    if not prefs.enabled:
        await pause(session, chat, "Automation paused")
        return None
    raw = message.text.strip()
    cmd = raw.casefold()
    action = None
    if message.kind in ("button", "row"):
        action = next(
            (a for i, a in enumerate(ctx.actions, 1) if raw == f"{ctx.revision}:{i}"),
            None,
        )
        if not action:
            return Content(
                text="That choice has expired. Use the latest options or type Menu."
            )
    elif message.kind != "text" and not (
        chat.state == "custom" and message.kind in ("image", "document")
    ):
        return Content(text="Type Menu to shop or Talk to us if you need help with a file or photo.")
    elif (
        raw.isascii()
        and raw.isdigit()
        and len(raw) <= 2
        and 1 <= int(raw) <= len(ctx.actions)
    ):
        action = ctx.actions[int(raw) - 1]
    elif cmd in (
        "menu",
        "restart",
        "cancel",
        "hi",
        "hey",
        "hello",
        "start",
        "hello sph market",
    ):
        action = "main"
    elif cmd in ("talk to us", "contact us", "support"):
        action = "admin"
    elif cmd in ("cart", "help", "admin", "search", "shop", "track"):
        action = cmd
    elif cmd == "back":
        action = {
            "products": "shop",
            "categories": "shop",
            "search": "shop",
            "variants": "products",
            "offers": "variants",
            "quantity": "offers",
            "edit": "cart",
            "clear": "cart",
        }.get(chat.state, "main")
    elif chat.state == "idle":
        action = "main"
    if action == "main":
        welcome = (
            f"Welcome to {prefs.name}! 🛍️"
            if chat.state == "idle"
            else f"Welcome back to {prefs.name}."
        )
        return menu(
            chat,
            ctx,
            "main",
            welcome + " " + prefs.welcome,
            [
                ("shop", "Browse products"),
                ("track", "Track my order"),
                ("help", "More options"),
            ],
        )
    if action == "shop":
        return menu(
            chat,
            ctx,
            "shop",
            "How would you like to shop?",
            [
                ("in_stock", "Available now"),
                ("preorder", "Preorders"),
                ("moq", "Group purchases"),
                ("categories", "Browse categories"),
                ("search", "Search products"),
                ("cart", "View my cart"),
                ("main", "Main menu"),
            ],
        )
    if action == "help":
        return menu(
            chat,
            ctx,
            "help",
            "How can we help?",
            [
                ("faq", "FAQs"),
                ("custom", "Request a product"),
                ("admin", "Talk to us"),
                ("main", "Main menu"),
            ],
        )
    site = origin(config)
    topics = {
        "ordering": (
            "How to order",
            "Choose Shop, select a variant and quantity, then review your cart and complete secure checkout.",
        ),
        "stock": (
            "Available stock",
            "Choose Available now under Shop. We’ll check your items again at checkout.",
        ),
        "preorders": (
            "Preorders",
            "Choose Preorders to see the current batch deadline, payment terms and any estimated arrival.",
        ),
        "groups": (
            "Group purchases",
            "Choose Group purchases to see the target and deadline. Track your order for the outcome.",
        ),
        "minimum": (
            "Minimum payments",
            "Check the minimum shown for your offer in the cart. Checkout confirms the amount due today and the balance.",
        ),
        "methods": (
            "Payment methods",
            "Pay securely on our website at checkout. Never share card details in chat.",
        ),
        "pickup": (
            "Pickup",
            "Wait until we confirm your order is ready, then bring your order reference when you collect it.",
        ),
        "refunds": (
            "Refunds",
            f"See our refund policy and contact us with your order reference. {site}/refunds",
        ),
        "changes": (
            "Batch changes",
            f"Track your order for current estimates and any available rollover options. {site}/rollover-consent",
        ),
    }
    if action and action.startswith("faq:"):
        title, answer = topics[action[4:]]
        return menu(
            chat,
            ctx,
            "faq",
            f"{title}\n{answer}",
            [
                ("faq", "More questions"),
                ("admin", "Talk to us"),
                ("main", "Main menu"),
            ],
        )
    if action in ("faq", "more_faq"):
        choices = list(topics.items())
        more = action == "more_faq"
        page = choices[7:] if more else choices[:7]
        return menu(
            chat,
            ctx,
            "faq",
            f"Choose a topic or visit {site}/faq\n{prefs.faq}\n{prefs.hours}\n{settings.support_email if settings else ''}",
            [(f"faq:{key}", details[0]) for key, details in page]
            + [
                ("faq", "Previous topics")
                if more
                else ("more_faq", "Refunds & batch changes"),
                ("custom", "Custom request"),
                ("admin", "Talk to us"),
            ],
        )
    if action == "custom":
        return menu(
            chat,
            ctx,
            "custom",
            "Send the product name and any details you know — quantity, colour, budget, preferred date or instructions. You can add a reference image after sending. Type Cancel to go back.",
        )
    if chat.state == "custom" and action is None:
        await pause(session, chat, "Custom product request")
        return menu(
            chat,
            ctx,
            "handover",
            "We’ve received your request. You can send us a photo or add more details here.",
        )
    if action == "admin":
        await pause(session, chat, "Support requested")
        return menu(
            chat,
            ctx,
            "handover",
            prefs.handover + " " + prefs.hours,
        )
    if action == "cart" and not ctx.cart:
        return menu(
            chat, ctx, "cart", "Your cart is empty.", [("shop", "Continue shopping")]
        )
    try:
        result = await tracking(session, chat, ctx, action, raw, menu, config)
        if result:
            return result
        result = await review(session, chat, ctx, action, menu, config)
        if result:
            return result
        result = await browse(session, chat, ctx, action, raw, menu)
        if result:
            return result
    except ApplicationError:
        return Content(text="No longer available. Type Shop to browse again.")
    return Content(text="Choose an option above, type Menu to start again or type Talk to us for help.")
