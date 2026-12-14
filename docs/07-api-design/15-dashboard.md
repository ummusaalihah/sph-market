# 15. Dashboard and reporting API

Version 0.2 · 2026-12-14 · M8 routes and permissions approved by owner

[Master API reference](README.md)

## Purpose

Provide operational metrics and owner-only financial reporting.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/dashboard/overview` | Staff: dashboard.read | 200 | Date/batch filters → counts, pending work, ready orders, stock alerts |
| GET | `/admin/reports/orders` | Staff: reports.orders.read | 200 | Date, status, batch filters → order aggregates |
| GET | `/admin/reports/procurement` | Staff: reports.procurement.read | 200 | Batch filters → operational quantities and status |
| GET | `/admin/reports/financial` | Owner: financial_reports.read | 200 | Date filters → cash collected, refunds, order value, balances, estimated profitability |
| GET | `/admin/reports/orders/export` | Staff: reports.orders.read | 200 | Filtered safe CSV export |
| GET | `/admin/reports/financial/export` | Owner: financial_reports.read | 200 | Filtered financial CSV export |
| GET | `/admin/reports/orders/export.xlsx` | Staff: reports.orders.read | 200 | Filtered safe XLSX export |
| GET | `/admin/reports/financial/export.xlsx` | Owner: financial_reports.read | 200 | Filtered financial XLSX export |

## Business rules

- Derive from verified records, not independently editable totals.
- Separate cash receipts, applied credit, refunds, order value and collectible balances; rollovers are not revenue.
- Estimated cost/markup is not realized profit; disclose limitations of supplier cost snapshots.
- Workers must not see restricted supplier costs, profit or confidential financial reports even through exports.
- Use bounded date ranges, pagination or export limits; protect CSV cells against formula injection.

## Illustrative journey

```mermaid
flowchart TD
A[Staff opens dashboard] --> B[GET dashboard overview]
B --> C[Aggregate operational records]
D[Owner requests financial report] --> E[Authorize owner permission]
E --> F[Aggregate verified payments and refunds]
F --> G[Account for rollover credits separately]
G --> H[Return metrics or export]
```

## Database dependencies

orders, order_items, payments, refunds, refund_transactions, order_rollovers, product_variants, procurement_batches

## Design notes / acceptance checks

## M8 owner approval (2026-12-14)

Use Africa/Lagos calendar dates for filters, stored UTC timestamps and half-open UTC intervals. Interactive ranges are limited to 366 calendar days. Exports use identical filters and permissions for CSV and XLSX, reject more than 10,000 data rows with a clear error, and prevent spreadsheet formula injection.

Period activity reports distinguish provider-verified cash received (including receipts awaiting reconciliation), accepted applied payments, provider-confirmed completed refunds, rollover credit and created order value. Created order value excludes rollover replacement orders and reports rollover credit separately. Current snapshots distinguish active refund obligations, unfulfilled order value and collectible balances on active collectible orders. Rollover credit is not new cash. Avoid double counting across original and replacement orders, installments and refund attempts. Group money by currency; do not combine currencies without a documented conversion policy. Owner and worker permissions in this module are approved and provisioned idempotently. No reporting tables are needed initially.
