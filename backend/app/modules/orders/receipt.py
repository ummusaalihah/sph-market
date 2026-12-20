"""Immutable payment facts and private, write-once PDF storage."""

import asyncio
import logging
import re
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from botocore.exceptions import BotoCoreError, ClientError
from PIL import Image as Bitmap
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    Image,
    KeepTogether,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)
from sqlalchemy import select, update
from sqlalchemy.orm import undefer

from app.core.exceptions import ProviderUnavailableError, ResourceNotFoundError
from app.modules.catalogue.image_storage import R2ImageStore
from app.modules.catalogue.models import ProductImage, ProductVariant
from app.modules.orders.models import Order, OrderItem
from app.modules.orders.store_config import PALETTES
from app.modules.payments.models import Payment


async def capture(session, order, payment, items, prior=None):
    images = {}
    rows = await session.execute(
        select(
            ProductVariant.id,
            ProductImage.product_id,
            ProductImage.storage_key,
            ProductImage.variant_id,
        )
        .join(ProductImage, ProductImage.product_id == ProductVariant.product_id)
        .where(
            ProductVariant.id.in_([i.variant_id for i in items]),
            (ProductImage.variant_id == ProductVariant.id)
            | ProductImage.variant_id.is_(None),
        )
        .order_by(
            ProductImage.variant_id.is_(None), ProductImage.sort_order, ProductImage.id
        )
    )
    for variant, product, key, target in rows:
        if re.fullmatch(
            rf"products/{product}/(?:[a-f0-9]{{64}}-)?[a-f0-9]{{32}}\.(?:jpg|jpeg|png|webp)",
            key,
        ):
            images.setdefault(variant, {}).setdefault(bool(target), key)
    return {
        "receipt": "SPH-" + payment.reference,
        "order": order.reference,
        "issued": payment.applied_at.isoformat(),
        "customer": order.customer_name[:1] + "•••   ••••" + order.customer_phone[-4:],
        "method": order.fulfilment_method,
        "subtotal": str(order.subtotal),
        "shipping": str(order.shipping_total),
        "total": str(order.total_amount),
        "paid": str(payment.applied_amount if payment.combined_reference else payment.actual_received_amount),
        "combined_reference":payment.combined_reference,
        "credited": str(payment.applied_amount),
        "buyer_fee": str(payment.provider_fee) if not payment.combined_reference and payment.actual_received_amount != payment.applied_amount and payment.provider_fee is not None else None,
        "prior": str(prior) if prior is not None else None,
        "balance": str(payment.balance_at_issue)
        if payment.balance_at_issue is not None
        else None,
        "items": [
            {
                "name": i.product_name,
                "variant": i.variant_name,
                "quantity": i.quantity,
                "price": str(i.unit_price),
                "shipping": str(i.unit_shipping_fee),
                "keys": list(images.get(i.variant_id, {}).values()),
            }
            for i in items
        ],
    }


def thumbnail(store, key):
    if not re.fullmatch(
        r"products/[a-f0-9-]{36}/(?:[a-f0-9]{64}-)?[a-f0-9]{32}\.(?:jpg|jpeg|png|webp)",
        key,
    ):
        return None
    body = store.client.get_object(
        Bucket=store.bucket, Key=key, Range="bytes=0-4194303"
    )["Body"]
    try:
        data = body.read(4194304)
    finally:
        body.close()
    with Bitmap.open(BytesIO(data), formats=["JPEG", "PNG", "WEBP"]) as image:
        if image.width * image.height > 16000000:
            return None
        image.thumbnail((110, 110))
        out = BytesIO()
        image.convert("RGB").save(out, "PNG")
        out.seek(0)
        return Image(out, 39, 39, kind="proportional")


def render_receipt(data, config):
    palette = PALETTES[config.storefront_palette]
    font = "DejaVuSans"
    if font not in pdfmetrics.getRegisteredFontNames():
        path = next(
            p
            for p in (
                Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
                Path("/usr/share/fonts/TTF/DejaVuSans.ttf"),
            )
            if p.exists()
        )
        pdfmetrics.registerFont(TTFont(font, str(path)))
    out = BytesIO()
    height = (
        620
        if len(data["items"]) == 1
        and len(data["items"][0]["name"]) + len(data["items"][0]["variant"]) < 90
        and len(data["receipt"]) < 65
        else A4[1]
    )
    doc = SimpleDocTemplate(
        out,
        pagesize=(A4[0], height),
        title="SPH Market payment receipt",
        leftMargin=41,
        rightMargin=41,
        topMargin=84,
        bottomMargin=68,
    )

    def p(value, size=10, role="ink", right=False):
        return Paragraph(
            escape(str(value)),
            ParagraphStyle(
                "receipt",
                fontName=font,
                fontSize=size,
                leading=size * 1.45,
                alignment=2 if right else 0,
                textColor=colors.HexColor(palette[role]),
            ),
        )

    def page(canvas, doc):
        canvas.setFillColor(colors.HexColor(palette["primary"]))
        canvas.rect(0, height - 71, A4[0], 71, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor(palette["card"]))
        canvas.setFont(font, 19)
        canvas.drawString(48, height - 44, "SPH Market")
        canvas.setFont(font, 10)
        canvas.drawRightString(547, height - 41, "PAYMENT RECEIPT")
        canvas.setFillColor(colors.HexColor(palette["muted"]))
        canvas.drawString(48, 36, "Support and tracking   /orders/track")
        origin = urlsplit(config.storefront_origin or "")
        if (
            origin.scheme == "https"
            and origin.hostname
            and not origin.username
            and not origin.password
        ):
            canvas.linkURL(
                "https://" + origin.netloc + "/orders/track",
                (48, 31, 267, 50),
                relative=0,
            )
        canvas.drawRightString(547, 36, f"Page {doc.page}")

    def money(v):
        return f"₦{Decimal(v):,.2f}"

    issued = datetime.fromisoformat(data["issued"]).astimezone(ZoneInfo("Africa/Lagos"))
    status = (
        "Payment credited"
        if data["balance"] is None
        else "Partially paid"
        if Decimal(data["balance"])
        else "Paid in full"
    )
    parts = [
        p(status, 22, "primary"),
        Spacer(1, 6),
        p(data["receipt"] + "   ·   " + issued.strftime("%d %b %Y, %H:%M WAT")),
        p("Order " + data["order"]),
        p(data["customer"] + "   ·   " + data["method"].title(), 10, "muted"),
        Spacer(1, 20),
    ]
    rows = [
        [
            p(label, 9, "primary", i > 1)
            for i, label in enumerate(
                ["", "Product / variant", "Qty", "Unit price", "Line total"]
            )
        ]
    ]
    deadline = monotonic() + 6
    try:
        store = R2ImageStore(config, thumbnail=True)
    except ValueError, BotoCoreError, ClientError:
        store = None
    for item in data["items"]:
        photo = None
        for key in item["keys"]:
            if not store or monotonic() > deadline:
                break
            try:
                photo = thumbnail(store, key)
            except (
                OSError,
                ValueError,
                Bitmap.DecompressionBombError,
                BotoCoreError,
                ClientError,
            ):
                logging.getLogger(__name__).info("Receipt thumbnail unavailable")
                continue
            if photo:
                break
        desc = [p(item["name"]), p(item["variant"], 9, "muted")]
        if Decimal(item["shipping"]):
            desc.append(p("Shipping " + money(item["shipping"]) + " each", 8, "muted"))
        rows.append(
            [
                photo or p("SPH", 10, "primary"),
                desc,
                p(item["quantity"], 9, right=True),
                p(money(item["price"]), 9, right=True),
                p(money(Decimal(item["price"]) * item["quantity"]), 9, right=True),
            ]
        )
    table = Table(rows, colWidths=[53, 184, 43, 107, 113], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor(palette["mint"])),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                (
                    "LINEBELOW",
                    (0, 0),
                    (-1, -1),
                    0.5,
                    colors.HexColor(palette["border"]),
                ),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    parts.extend([table, Spacer(1, 15)])
    totals = []
    for label, key in [
        ("Subtotal", "subtotal"),
        ("International shipping", "shipping"),
        ("Order total", "total"),
        ("Prior credits", "prior"),
        ("Allocated to this order" if data.get("combined_reference") else "This payment", "paid"),
        ("Processing fee included", "buyer_fee"),
        ("Amount credited", "credited"),
        ("Outstanding at issue", "balance"),
    ]:
        if key == "buyer_fee" and not data.get(key):
            continue
        value = data[key]
        if key in ("shipping", "prior") and not Decimal(value or 0):
            continue
        if key == "credited" and Decimal(value) == Decimal(data["paid"]):
            continue
        size = 13 if key in ("balance", "paid") else 10
        totals.append(
            [
                p(label, size, "primary"),
                p(
                    money(value) if value is not None else "Unavailable",
                    size,
                    "primary",
                    True,
                ),
            ]
        )
    summary = Table(
        totals,
        colWidths=[290, 210],
        style=[
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor(palette["butter"])),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ],
    )
    parts.append(
        KeepTogether(
            [
                summary,
                Spacer(1, 20),
                p("Thank you for shopping with SPH Market.", 12, "primary"),
                p(
                    "See your current order statement for later payments, transfers or refunds.",
                    9,
                    "muted",
                ),
            ]
        )
    )
    doc.build(parts, onFirstPage=page, onLaterPages=page)
    return out.getvalue()


async def ensure_pdf(session, identifier, config, order_id=None):
    payment = await session.scalar(
        select(Payment)
        .where(Payment.id == identifier)
        .with_for_update()
        .options(undefer(Payment.receipt_pdf), undefer(Payment.receipt_snapshot))
        .execution_options(populate_existing=True)
    )
    if (
        not payment
        or (order_id and payment.order_id != order_id)
        or payment.status != "successful"
        or not payment.verified_at
        or not payment.applied_at
        or payment.applied_amount <= 0
    ):
        raise ResourceNotFoundError()
    data = payment.receipt_snapshot
    pdf, digest = payment.receipt_pdf, payment.receipt_sha256
    if pdf is None:
        # Share the durable render lease with downloads and WhatsApp attachments.
        now = datetime.now(UTC)
        if payment.receipt_next_attempt and payment.receipt_next_attempt > now:
            await session.rollback()
            raise ProviderUnavailableError(
                "Receipt is being prepared. Try again shortly."
            )
        payment.receipt_next_attempt = now + timedelta(minutes=5)
    if pdf is None and not data:
        order = await session.get(Order, payment.order_id)
        items = (
            await session.scalars(
                select(OrderItem)
                .where(OrderItem.order_id == order.id)
                .order_by(OrderItem.id)
            )
        ).all()
        data = await capture(session, order, payment, items)
    await session.commit()
    if pdf is None:
        pdf = await asyncio.to_thread(render_receipt, data, config)
        await session.execute(
            update(Payment)
            .where(Payment.id == identifier, Payment.receipt_pdf.is_(None))
            .values(
                receipt_pdf=pdf,
                receipt_sha256=sha256(pdf).hexdigest(),
                receipt_snapshot=data,
                receipt_next_attempt=None,
            )
        )
        pdf, digest = (
            await session.execute(
                select(Payment.receipt_pdf, Payment.receipt_sha256).where(
                    Payment.id == identifier
                )
            )
        ).one()
        await session.commit()
    if sha256(pdf).hexdigest() != digest:
        raise RuntimeError("Receipt integrity check failed")
    return pdf


async def generate_next(session, config):
    now = datetime.now(UTC)
    payment = await session.scalar(
        select(Payment)
        .where(Payment.receipt_next_attempt <= now, Payment.receipt_pdf.is_(None))
        .order_by(Payment.receipt_next_attempt)
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if not payment:
        return 0
    await ensure_pdf(session, payment.id, config)
    return 1
