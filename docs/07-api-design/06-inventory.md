# 06. Inventory API

Version 0.1 · 2026-12-11 · Reviewed in conversation; consolidated

[Master API reference](README.md)

## Purpose

Track available stock and incoming unallocated quantities.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/inventory` | Staff: inventory.read | 200 | Variant filters → inventory list |
| GET | `/admin/inventory/{variant_id}` | Staff: inventory.read | 200 | Available, reserved, incoming quantities |
| POST | `/admin/inventory/{variant_id}/adjustments` | Staff: inventory.adjust | 200 | quantity_change, reason, idempotency key → quantity |
| GET | `/admin/inventory/incoming` | Staff: inventory.read | 200 | Expected stock list |
| POST | `/admin/inventory/incoming` | Staff: incoming_stock.create | 201 | variant_id, batch_id, expected_quantity |
| PATCH | `/admin/inventory/incoming/{id}` | Staff: incoming_stock.update | 200 | Allowed expected-stock changes |
| POST | `/admin/inventory/incoming/{id}/receive` | Staff: incoming_stock.receive | 200 | Cumulative received quantity, receipt finalization flag → inventory |
| POST | `/admin/inventory/incoming/{id}/cancel` | Staff: incoming_stock.cancel | 200 | reason → cancel remaining expected stock |

## Business rules

- Available quantity never negative; adjust atomically with audit reason.
- Incoming quantities exclude allocated preorders; only confirmed receipt increases available stock.
- Receipt uses cumulative quantity under lock, adding only the delta; reject lower totals and prevent duplicate increases.
- Partial receipts supported; shortage resolution remains open.
- Reservations are internal checkout/order operations.

## Illustrative journey

```mermaid
flowchart TD
A[POST incoming stock] --> B[Expected]
B --> C[POST receive]
C --> D[Lock incoming record and variant]
D --> E[Calculate new receipt delta]
E --> F[Update receipt and stock atomically]
F --> G[Audit and commit]
G --> H[GET inventory]
I[POST adjustment] --> J[Validate nonnegative stock]
J --> G
```

## Database dependencies

product_variants, incoming_stock, procurement_batches, order_items, orders, audit_logs

## Design notes / acceptance checks

Static incoming route must be registered ahead of dynamic variant route. Cumulative receipt contract is proposed to support idempotency without a stock movements table.

## M3 implementation decision (owner-approved)

The MVP uses structured audit records as its stock movement history. Adjustments and cumulative receipts record quantities before and after, the applied difference, reason where applicable, and actor. Stock mutations lock the relevant PostgreSQL rows. A repeated cumulative receipt applies a zero difference and cannot add stock twice. No dedicated movement ledger is introduced.

M6 owner approval: customer-allocated procurement goods use cumulative per-variant batch receipts separate from `incoming_stock`, which remains additional unallocated inventory. Partial receipts are recorded and flagged for review. No customer allocation or READY transition occurs until all frozen batch obligations are physically present. Repeated cumulative receipts cannot create additional goods or increase available stock.
