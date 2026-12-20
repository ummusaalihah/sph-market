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
            "Stock requires full payment. Please wait for a pickup notice before travelling.",
        ],
        [
            "Preorders",
            "We procure items in scheduled batches. Review freight charges and the order deadline. Arrival dates are estimates. Contact support about delays and available options.",
        ],
        [
            "Group buys",
            "Pooled offers combine eligible units. Individual campaigns require one eligible order meeting the target. Smaller eligible orders participate once it succeeds. Each offer has its own minimum.",
        ],
        [
            "Payments",
            "Orders may require a deposit or full payment. Different batches and campaigns can require separate payments. Credit follows verification. Each credited payment has a receipt.",
        ],
        [
            "Pickup and tracking",
            "Pay in full before collection. Bring your order reference for verification. Check My Orders or Track order for progress.",
        ],
        [
            "Custom sourcing",
            "An enquiry does not place an order or guarantee price or arrival. The owner confirms any offer separately.",
        ],
        [
            "Problems and cancellations",
            "Contact support with your reference. See Refunds for failed campaigns and cancellation options. Your statutory rights remain protected.",
        ],
    ],
    "refunds": [
        [
            "Failed group purchases",
            "Eligible customers can request a full refund or consider a replacement batch. We require your explicit agreement to transfer credit.",
        ],
        [
            "Cancellation and product issues",
            "Contact support with your order reference about cancellation, damage, defects or an incorrect product. We review eligibility and explain applicable lawful charges before processing. Your statutory rights remain protected.",
        ],
        [
            "Refund status",
            "Approval and successful settlement are separate. Completed refunds appear in the current order statement. Original payment receipts remain available. Contact support about unresolved payments.",
        ],
    ],
    "privacy": [
        [
            "Information we use",
            "We use your name, phone, email, order note, items and transaction records to process orders, arrange pickup, reconcile payments and respond to enquiries.",
        ],
        [
            "Services",
            "Paystack handles payment processing. Meta handles WhatsApp messages when enabled. Hosting, database and product image providers support the shop.",
        ],
        [
            "Your browser",
            "We keep cart selections and recently viewed public product identifiers on this device. A session cookie links new orders for up to 24 hours. Use Forget orders on shared devices. Reference and phone recover a single order.",
        ],
        [
            "WhatsApp",
            "Order updates and receipts are automatic with your permission. Send STOP to the business on WhatsApp to opt out. You can still use the website.",
        ],
        [
            "Retention and contact",
            "For privacy enquiries contact the store. Retention periods, controller contact, processor details and rights procedures require owner review before publication.",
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
