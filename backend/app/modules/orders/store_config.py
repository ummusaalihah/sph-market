"""Public, versioned store content. Never include provider credentials."""

import json
from datetime import date, datetime
from hashlib import sha256
from zoneinfo import ZoneInfo

from app.core.exceptions import ConflictError

PALETTES = {
    "market": {
        "primary": "#103D36",
        "secondary": "#F97316",
        "accent": "#FFC928",
        "canvas": "#FCFAF5",
        "card": "#FFFFFF",
        "mint": "#E8F5E9",
        "peach": "#FFF0E1",
        "butter": "#FFF8D6",
        "ink": "#172D29",
        "muted": "#526B65",
        "border": "#CBD9D2",
        "hover": "#195C50",
        "pressed": "#092923",
        "focus": "#10655A",
        "accentInk": "#172D29",
        "highlight": "#A54415",
    },
    "indigo": {
        "primary": "#29265C",
        "secondary": "#FB9970",
        "accent": "#FFD878",
        "canvas": "#FAF9FF",
        "card": "#FFFFFF",
        "mint": "#E9E8FA",
        "peach": "#FCE6EF",
        "butter": "#FFF4D9",
        "ink": "#201D38",
        "muted": "#585574",
        "border": "#D3CFE9",
        "hover": "#443D8A",
        "pressed": "#19163E",
        "focus": "#473EA0",
        "accentInk": "#201D38",
        "highlight": "#903B1A",
    },
}
CONTENT = {
    "terms": [
        [
            "Shopping with SPH Market",
            "Review your product, variant, quantity, purchase option, item charges and deadlines before ordering. Your confirmed terms apply subject to applicable law.",
        ],
        [
            "Available now",
            "We require full payment for items in stock. Please wait until we tell you your order is ready before travelling to collect it.",
        ],
        [
            "Preorders",
            "We order items in scheduled batches. Check the freight charges and order deadline before you pay. Arrival dates are estimates. If your batch is delayed, contact us to discuss your options.",
        ],
        [
            "Group buys",
            "For pooled group buys, we add up all eligible units. For individual group buys, one eligible order must reach the target. We then include smaller eligible orders. Each offer has its own minimum.",
        ],
        [
            "Payments",
            "We show you whether to pay a deposit or the full amount at checkout. You may need to pay separately for different batches or campaigns. We verify each payment before crediting it and issuing a receipt.",
        ],
        [
            "Pickup and tracking",
            "Pay your balance in full before collection and bring your order reference so we can verify your order. Follow your progress in My Orders or Track order.",
        ],
        [
            "Custom sourcing",
            "We’ll confirm availability, price and timing separately. Sending us a request does not place an order or guarantee a price or arrival date.",
        ],
        [
            "Problems and cancellations",
            "Contact us with your order reference. Our refund policy explains your options if a group buy falls short or you need to cancel. Your statutory rights remain protected.",
        ],
    ],
    "refunds": [
        [
            "Failed group purchases",
            "If your group buy falls short and you qualify, you can ask us for a full refund or consider a replacement batch. We only transfer your credit with your explicit agreement.",
        ],
        [
            "Cancellation and product issues",
            "If you need to cancel or receive a damaged, faulty or incorrect item, contact us with your order reference. We check eligibility and explain any lawful charges before processing your request. Your statutory rights remain protected.",
        ],
        [
            "Refund status",
            "An approved refund can still be pending. We show completed refunds on your order statement and keep your original payment receipts available. Contact us if a payment is still unresolved.",
        ],
    ],
    "privacy": [
        [
            "Information we use",
            "We use your name, phone, email, order note, items and transaction records to process orders, arrange pickup, reconcile payments and respond to enquiries.",
        ],
        [
            "Services",
            "We use Paystack to process payments and Meta to handle WhatsApp messages when enabled. We also use providers to host our shop, store data and display product images.",
        ],
        [
            "Your browser",
            "We save your cart and the public IDs of products you recently viewed on this device. We use a session cookie to link new orders for up to 24 hours. On shared devices, select Forget orders. You can still look up one order with your reference and phone number.",
        ],
        [
            "WhatsApp",
            "With your permission, we automatically send you order updates and receipts on WhatsApp. Send us STOP on WhatsApp to opt out. You can still use our website.",
        ],
        [
            "Retention and contact",
            "Contact us using the details below to ask what information we keep, how long we keep it, who processes it or how to exercise your privacy rights.",
        ],
    ],
}


def documents(config):
    effective = config.policy_effective_date
    published = bool(
        effective
        and date.fromisoformat(effective)
        <= datetime.now(ZoneInfo("Africa/Lagos")).date()
    )
    result = {}
    for key, sections in CONTENT.items():
        doc = {
            "sections": sections,
            "effective": effective or None,
            "published": published,
        }
        result[key] = {
            **doc,
            "version": sha256(json.dumps(doc, sort_keys=True).encode()).hexdigest(),
        }
    return result


def accepted(config, acceptance):
    docs = documents(config)
    if not docs["terms"]["published"]:
        if config.app_env == "production":
            raise ConflictError("Checkout policies are awaiting publication")
        if not config.review_checkout_terms and acceptance is None:
            return None
    if (
        not acceptance
        or not acceptance.agreed
        or any(
            getattr(acceptance, k) != docs[k]["version"] for k in ("terms", "refunds")
        )
    ):
        raise ConflictError(
            "Review the current terms and refund policy before ordering"
        )
    return {k: docs[k] for k in ("terms", "refunds")}
