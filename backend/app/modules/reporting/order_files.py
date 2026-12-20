"""Order totals and individual items deliberately live on separate sheets."""

from collections import Counter

from fastapi import HTTPException, Response
from sqlalchemy import func, select

from app.modules.orders.models import OrderItem
from app.modules.orders.worklist import WAT, balance, filtered, items_by_order
from app.modules.reporting.exports import csv_bytes, xlsx_bytes


async def order_file(session, orders, queue, view, fmt, limit):
    query = filtered(orders, queue)
    values = (await session.execute(query.limit(limit + 1))).all()
    ids = [v.id for v in values]
    if len(ids) > limit or (
        ids
        and await session.scalar(
            select(func.count())
            .select_from(OrderItem)
            .where(OrderItem.order_id.in_(ids))
        )
        > limit
    ):
        raise HTTPException(413, "Export exceeds 10,000 rows. Narrow the filters.")
    items = await items_by_order(session, ids)
    common = [
        "Order reference",
        "Customer",
        "Type",
        "Batch reference",
        "Batch",
        "Shipping",
        "Campaign",
        "Fulfilment",
        "Method",
        "Payment",
    ]
    master, lines, packing, payments = [], [], [], []
    products = Counter()
    totals = Counter()
    for v in values:
        prefix = [
            v.reference,
            v.customer_name,
            v.purchase_type.replace("_", " "),
            v.batch_reference,
            v.batch,
            v.shipping_method,
            v.campaign,
            v.status.replace("_", " "),
            v.fulfilment_method,
            v.payment_state,
        ]
        amounts = [v.currency, v.total_amount, v.paid_amount, balance(v)]
        master.append(
            prefix
            + amounts
            + [
                v.created_at.astimezone(WAT).strftime("%Y-%m-%d %H:%M"),
                "Yes" if v.procurement_qualified_at else "—",
            ]
        )
        payments.append(
            [v.reference, v.customer_name, v.payment_state, v.status] + amounts
        )
        totals[v.currency] += v.total_amount
        for i in items.get(v.id, []):
            key = (i["product_name"], i["variant_name"], i["sku"])
            qty = i["quantity"]
            products[
                (
                    *key,
                    v.batch_reference or "",
                    v.campaign or "",
                    v.purchase_type.replace("_", " "),
                    v.status.replace("_", " "),
                )
            ] += qty
            lines.append(
                prefix
                + [
                    *key,
                    qty,
                    v.currency,
                    i["unit_price"],
                    i["unit_shipping_fee"],
                    qty * (i["unit_price"] + i["unit_shipping_fee"]),
                ]
            )
            packing.append(
                [
                    v.reference,
                    v.customer_name,
                    v.fulfilment_method,
                    v.status.replace("_", " "),
                    v.payment_state,
                    *key,
                    qty,
                    i["reservation_status"],
                ]
            )
    amounts_header = [
        "Currency",
        "Order total",
        "Accepted credit",
        "Order total less credit",
    ]
    sku = ["Product", "Variant", "SKU"]
    context = [
        f"{len(master)} orders | Order value "
        + " · ".join(f"{c} {n:,.2f}" for c, n in sorted(totals.items())),
        f"{sum(products.values())} units across matching orders. Includes all selected statuses.",
    ]
    sheets = {
        "orders": (
            "Orders",
            common + amounts_header + ["Created WAT", "Procurement qualified"],
            master,
            context,
        ),
        "items": (
            "Order items",
            common
            + sku
            + ["Quantity", "Currency", "Unit price", "Shipping each", "Line total"],
            lines,
            None,
        ),
        "products": (
            "Products",
            sku + ["Batch", "Campaign", "Type", "Order status", "Ordered units"],
            [[*k, n] for k, n in sorted(products.items())],
            None,
        ),
        "payments": (
            "Payment summary",
            ["Order reference", "Customer", "Payment", "Order status"] + amounts_header,
            payments,
            None,
        ),
        "fulfilment": (
            "Fulfilment",
            ["Order reference", "Customer", "Method", "Status", "Payment"]
            + sku
            + ["Quantity", "Reservation"],
            packing,
            None,
        ),
    }
    if view not in sheets:
        raise HTTPException(422, "Unknown export view")
    title, headers, rows, notes = sheets.pop(view)
    if fmt == "csv":
        data = csv_bytes(headers, rows)
        mime = "text/csv; charset=utf-8"
    else:
        data = xlsx_bytes(headers, rows, notes, list(sheets.values()), title)
        mime = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(
        data,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="orders-{view}.{fmt}"',
            "Cache-Control": "no-store",
        },
    )
