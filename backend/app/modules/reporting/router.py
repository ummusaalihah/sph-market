# ruff: noqa: B008
from datetime import date, timedelta
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.modules.catalogue.router import staff_permission
from app.modules.identity.dependencies import require_permission
from app.modules.identity.models import User
from app.modules.orders.models import Order
from app.modules.reporting.exports import csv_bytes, xlsx_bytes
from app.modules.reporting.service import (
    dashboard_overview,
    financial_report,
    lagos_date_bounds,
    orders_report,
    procurement_report,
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


@router.get("/admin/reports/orders")
async def orders(start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    start, end = bounds(start_date, end_date)
    return await orders_report(session, start, end, status, batch_id)


@router.get("/admin/reports/procurement")
async def procurement(batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.procurement.read"))):
    return await procurement_report(session, batch_id)


@router.get("/admin/reports/financial")
async def financial(start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    start, end = bounds(start_date, end_date)
    return await financial_report(session, start, end)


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
async def export_orders(start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    return await _order_export(session, start_date, end_date, status, batch_id, "csv")


@router.get("/admin/reports/orders/export.xlsx")
async def export_orders_xlsx(start_date: date | None = None, end_date: date | None = None, status: str | None = None, batch_id: UUID | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(staff_permission("reports.orders.read"))):
    return await _order_export(session, start_date, end_date, status, batch_id, "xlsx")


async def _financial_export(session: AsyncSession, start_date: date | None, end_date: date | None, fmt: str) -> Response:
    start, end = bounds(start_date, end_date)
    report = await financial_report(session, start, end)
    rows = [[section, metric, currency, Decimal(amount)] for section in ("period", "current") for metric, totals in report[section].items() for currency, amount in totals.items()]
    if len(rows) > MAX_EXPORT_ROWS:
        raise HTTPException(status_code=413, detail="Export exceeds 10,000 rows; narrow the filters")
    headers = ["Section", "Metric", "Currency", "Amount"]
    data = csv_bytes(headers, rows) if fmt == "csv" else xlsx_bytes(headers, rows)
    content_type = "text/csv; charset=utf-8" if fmt == "csv" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return Response(data, media_type=content_type, headers={"Content-Disposition": f'attachment; filename="financial.{fmt}"'})


@router.get("/admin/reports/financial/export")
async def export_financial(start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    return await _financial_export(session, start_date, end_date, "csv")


@router.get("/admin/reports/financial/export.xlsx")
async def export_financial_xlsx(start_date: date | None = None, end_date: date | None = None, session: AsyncSession = Depends(get_db), user: User = Depends(require_permission("financial_reports.read"))):
    return await _financial_export(session, start_date, end_date, "xlsx")
