import hashlib
import hmac
import json
import re
import time

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.payments.models import WebhookInbox


def verify_paystack_signature(
    raw_body: bytes,
    modern_header: str | None,
    legacy_header: str | None,
    signing_secrets: list[str],
    legacy_secret_key: str | None,
    allow_legacy: bool,
    *,
    now: int | None = None,
) -> bool:
    if modern_header is not None:
        timestamp = None
        signatures: list[str] = []
        for part in modern_header.split(","):
            key, separator, value = part.strip().partition("=")
            if not separator:
                continue
            if key == "t":
                if timestamp is not None or not value.isascii() or not value.isdigit():
                    return False
                timestamp = int(value)
            elif key == "v1":
                kid, separator, digest = value.partition(":")
                if separator and kid.startswith("whk_") and re.fullmatch(r"[0-9a-f]{128}", digest):
                    signatures.append(digest)
        if timestamp is None or not signatures or not signing_secrets or abs((now if now is not None else int(time.time())) - timestamp) > 300:
            return False
        message = f"{timestamp}.".encode() + raw_body
        return any(
            hmac.compare_digest(hmac.new(secret.encode(), message, hashlib.sha512).hexdigest(), signature)
            for secret in signing_secrets if secret
            for signature in signatures
        )

    if not allow_legacy or not legacy_secret_key or not legacy_header or not re.fullmatch(r"[0-9a-f]{128}", legacy_header):
        return False
    expected = hmac.new(legacy_secret_key.encode(), raw_body, hashlib.sha512).hexdigest()
    return hmac.compare_digest(expected, legacy_header)


async def persist_webhook(session: AsyncSession, raw_body: bytes) -> WebhookInbox:
    if len(raw_body) > 65536:
        raise ValueError("Webhook payload is too large")
    try:
        parsed = json.loads(raw_body)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Invalid webhook payload") from exc
    if not isinstance(parsed, dict) or not isinstance(parsed.get("event"), str) or not isinstance(parsed.get("data"), dict):
        raise TypeError("Invalid webhook payload")
    event_type = parsed["event"]
    if len(event_type) > 100:
        raise ValueError("Invalid webhook event type")
    reference = parsed["data"].get("refund_reference") if event_type.startswith("refund.") else parsed["data"].get("reference")
    if reference is not None and (not isinstance(reference, str) or len(reference) > 100):
        raise ValueError("Invalid webhook reference")
    event_key = hashlib.sha256(raw_body).hexdigest()
    await session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"webhook:{event_key}"})
    existing = await session.scalar(select(WebhookInbox).where(WebhookInbox.event_key == event_key))
    if existing is not None:
        await session.commit()
        return existing
    entry = WebhookInbox(event_key=event_key, event_type=event_type, reference=reference, status="pending", attempts=0)
    session.add(entry)
    await session.commit()
    return entry
