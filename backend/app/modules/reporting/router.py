# ruff: noqa: B008
import re
from datetime import date, timedelta
from decimal import Decimal
from typing import Annotated
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.orders.models import Order
from app.modules.orders.worklist import order_set
from app.modules.procurement.models import ProcurementBatch
from app.modules.reporting.costs import record_costs
from app.modules.reporting.exports import csv_bytes, procurement_pdf_bytes, xlsx_bytes
from app.modules.reporting.financial import LAGOS, METRICS
from app.modules.reporting.order_files import order_file
from app.modules.reporting.service import (
    activity_series,
    cash_refund_series,
    dashboard_overview,
    financial_report,
    lagos_date_bounds,
    orders_report,
    procurement_report,
    procurement_summary,
)

router = APIRouter(tags=["reporting"])
MAX_EXPORT_ROWS = 10000


def bounds(start_date: date | None, end_date: date | None):
    from datetime import datetime
    today = datetime.now(ZoneInfo("Africa/Lagos")).date()
    last = end_date or today
    try:
        return lagos_date_bounds(start_date or last - timedelta(days=29), last)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/admin/dashboard/overview")
async def overview(start_date: date | None = None, end_date: date | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("dashboard.read"))):
    start, end = bounds(start_date, end_date)
    return await dashboard_overview(session, start, end, batch_id)


@router.get("/admin/dashboard/activity-series")
async def dashboard_activity(
    start_date: date | None = None,
    end_date: date | None = None,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("dashboard.read")),
):
    start, end = bounds(start_date, end_date)
    return await activity_series(session, start, end)


@router.get("/admin/dashboard/cash-series")
async def dashboard_cash_series(
    start_date: date | None = None,
    end_date: date | None = None,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(require_permission("financial_reports.read")),
):
    start, end = bounds(start_date, end_date)
    return await cash_refund_series(session, start, end)


@router.get("/admin/reports/orders")
async def orders(start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    start, end = bounds(start_date, end_date)
    return await orders_report(session, start, end, status, batch_id)


@router.get("/admin/reports/procurement")
async def procurement(batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.procurement.read"))):
    return await procurement_report(session, batch_id)


@router.get("/admin/reports/procurement-summary")
async def supplier_summary(
    batch_id: UUID | None = None,
    campaign_id: UUID | None = None,
    search: str | None = Query(None, max_length=100),
    limit: int = 50,
    offset: int = 0,
    session: AsyncSession = Depends(get_db),
    user: User = Depends(staff_permission("reports.procurement.read")),
):
    if limit < 1 or limit > 100 or offset < 0:
        raise HTTPException(status_code=422, detail="Invalid pagination")
    report = await procurement_summary(session, batch_id, campaign_id, search)
    items = report["items"]
    return {**report, "items": items[offset:offset + limit], "total": len(items), "limit": limit, "offset": offset}


async def _supplier_export(session: AsyncSession, batch_id: UUID | None, campaign_id: UUID | None, search: str | None, fmt: str) -> Response:
    report = await procurement_summary(session, batch_id, campaign_id, search)
    batch = await session.get(ProcurementBatch, batch_id) if batch_id else None
    batch_label = batch.reference if batch else "all-batches"
    batch_context = (
        f"{batch.reference} | {batch.name} | {batch.shipping_method} | {batch.status} | closes {batch.closes_at.astimezone(ZoneInfo('Africa/Lagos')).strftime('%d %b %Y %H:%M WAT')}"
        if batch else "All batches (separate batch and shipping rows)"
    )
    items = report["items"]
    if len(items) > MAX_EXPORT_ROWS:
        raise HTTPException(status_code=413, detail="Export exceeds 10,000 rows; narrow the filters")
    headers = ["Batch", "Shipping", "Status", "Product", "Variant", "SKU", "Campaign", "Qualification mode", "Ordered units", "Payment-qualified units", "Pending/unqualified units", "Final units", "Received units"]
    rows = [[row["batch_reference"], row["shipping_method"], row["batch_status"], row["product_name"], row["variant_name"], row["sku"], row["campaign_name"], row["qualification_mode"], row["ordered_units"], row["payment_qualified_units"], row["pending_units"], row["final_units"], row["received_units"]] for row in items]
    totals = report["totals"]
    totals_context = f"Leaf units: {totals['ordered_units']} ordered | {totals['payment_qualified_units']} payment-qualified | {totals['pending_units']} pending/unqualified | {totals['final_units']} final | {totals['received_units']} received"
    if fmt == "csv":
        data = csv_bytes(headers, rows)
        content_type = "text/csv; charset=utf-8"
    elif fmt == "xlsx":
        as_of = report["as_of"].astimezone(ZoneInfo("Africa/Lagos")).strftime("%d %b %Y %H:%M WAT")
        data = xlsx_bytes(headers, rows, context=["SPH Market | Procurement summary", f"As of {as_of}", f"Batch: {batch_context} | Campaign: {campaign_id or 'all'} | Search: {search or 'all'}", totals_context])
        content_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    else:
        context = f"As of {report['as_of'].astimezone(ZoneInfo('Africa/Lagos')).strftime('%d %b %Y %H:%M')} WAT | Batch: {batch_context} | Campaign: {campaign_id or 'all'} | Search: {search or 'all'} | Open quantities are provisional | {totals_context}"
        data = procurement_pdf_bytes("Procurement summary", context, headers, rows)
        content_type = "application/pdf"
    safe_batch = re.sub(r"[^A-Za-z0-9-]", "-", batch_label)
    date_label = report["as_of"].astimezone(ZoneInfo("Africa/Lagos")).strftime("%Y-%m-%d")
    return Response(data, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="procurement-summary-{safe_batch}-{date_label}.{fmt}"'})


@router.get("/admin/reports/procurement-summary/export")
async def supplier_export_csv(batch_id: UUID | None = None, campaign_id: UUID | None = None, search: str | None = Query(None, max_length=100), session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.procurement.read"))):
    return await _supplier_export(session, batch_id, campaign_id, search, "csv")


@router.get("/admin/reports/procurement-summary/export.xlsx")
async def supplier_export_xlsx(batch_id: UUID | None = None, campaign_id: UUID | None = None, search: str | None = Query(None, max_length=100), session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.procurement.read"))):
    return await _supplier_export(session, batch_id, campaign_id, search, "xlsx")


@router.get("/admin/reports/procurement-summary/export.pdf")
async def supplier_export_pdf(batch_id: UUID | None = None, campaign_id: UUID | None = None, search: str | None = Query(None, max_length=100), session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.procurement.read"))):
    return await _supplier_export(session, batch_id, campaign_id, search, "pdf")


@router.get("/admin/reports/financial")
async def financial(metric:str|None=None,currency:str|None=Query(None,pattern="^[A-Z]{3}$"),offset:int=Query(0,ge=0),start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    start, end = bounds(start_date, end_date)
    if metric is not None and metric not in METRICS:
        raise HTTPException(422,"Unknown financial measure")
    return await financial_report(session, start, end,metric=metric,currency=currency,offset=offset)

Amount=Annotated[Decimal,Field(ge=0,max_digits=14,decimal_places=2)]
class DirectCosts(BaseModel):
    model_config=ConfigDict(extra="forbid")
    goods:Amount
    freight:Amount
    other:Amount
    currency:str=Field(pattern="^[A-Z]{3}$")
    version:int=Field(ge=0)

@router.patch("/admin/reports/financial/orders/{identifier}/costs")
async def update_costs(identifier:UUID,payload:DirectCosts,request:Request,session:AsyncSession=Depends(get_db),user:User=Depends(require_permission("financial_reports.read"))):
    return await record_costs(session,identifier,user,payload,request.state.request_id)


async def _order_export(session: AsyncSession, start_date: date | None, end_date: date | None, status: str | None, batch_id: UUID | None, fmt: str) -> Response:
    start, end = bounds(start_date, end_date)
    query = select(Order.reference, Order.status, Order.purchase_type, Order.currency, Order.total_amount, Order.created_at).where(Order.created_at >= start, Order.created_at < end)
    if status:
        query = query.where(Order.status == status)
    if batch_id:
        query = query.where(Order.batch_id == batch_id)
    values = (await session.execute(query.order_by(Order.created_at, Order.id).limit(MAX_EXPORT_ROWS + 1))).all()
    if len(values) > MAX_EXPORT_ROWS:
        raise HTTPException(status_code=413, detail="Export exceeds 10,000 rows; narrow the filters")
    rows = [[reference, state, purchase_type, currency, amount, created_at.isoformat()] for reference, state, purchase_type, currency, amount, created_at in values]
    headers = ["Order reference", "Status", "Purchase type", "Currency", "Order total", "Created at UTC"]
    data = csv_bytes(headers, rows) if fmt == "csv" else xlsx_bytes(headers, rows)
    content_type = "text/csv; charset=utf-8" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="orders.{fmt}"'})


@router.get("/admin/reports/orders/export")
async def export_orders(view: str | None = None, queue: str | None = None, orders=Depends(order_set), start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    if view:
        if not any(p.code == "orders.read" for p in user.role.permissions):
            raise HTTPException(403)
        return await order_file(session, orders, queue, view, "csv", MAX_EXPORT_ROWS)
    return await _order_export(session, start_date, end_date, status, batch_id, "csv")


@router.get("/admin/reports/orders/export.xlsx")
async def export_orders_xlsx(view: str | None = None, queue: str | None = None, orders=Depends(order_set), start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    if view:
        if not any(p.code == "orders.read" for p in user.role.permissions):
            raise HTTPException(403)
        return await order_file(session, orders, queue, view, "xlsx", MAX_EXPORT_ROWS)
    return await _order_export(session, start_date, end_date, status, batch_id, "xlsx")


async def _financial_export(session: AsyncSession, start_date: date | None, end_date: date | None, fmt: str) -> Response:
    start, end = bounds(start_date, end_date)
    report = await financial_report(session, start, end)
    window=f"{start.astimezone(LAGOS).date()} to {end.astimezone(LAGOS).date()-timedelta(days=1)} WAT"
    snapshot=report["as_of"].astimezone(LAGOS).strftime("%Y-%m-%d %H:%M WAT")
    headers=["Time basis","Dates or snapshot","Section","Measure","Unit","Amount","Explanation"]
    rows=[]
    for key,definition in METRICS.items():
        current=definition["scope"]=="current"
        for code,amount in report[definition["scope"]][key].items():
            unit="%" if definition["unit"]=="percent" else code
            rows.append(["Now" if current else "Selected period",snapshot if current else window,definition["group"],definition["title"],unit if unit!="%" else code+" %",Decimal(amount) if amount is not None else "Unknown",definition["description"]])
    if len(rows)>MAX_EXPORT_ROWS:
        raise HTTPException(413,"Too many report rows")
    data=csv_bytes(headers,rows) if fmt=="csv" else xlsx_bytes(headers,rows,title="Financial report")
    content_type = "text/csv; charset=utf-8" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="financial.{fmt}"'})


@router.get("/admin/reports/financial/export")
async def export_financial(start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    return await _financial_export(session, start_date, end_date, "csv")


@router.get("/admin/reports/financial/export.xlsx")
async def export_financial_xlsx(start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    return await _financial_export(session, start_date, end_date, "xlsx")
