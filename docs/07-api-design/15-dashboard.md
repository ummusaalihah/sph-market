# 15. Dashboard and reporting API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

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

Exact KPIs, timezone presentation, report accounting periods and export limits proposed; no reporting tables initially.
