# 10. Orders API

Version 0.2 · 2026-12-14 · M4 contract and M6 fulfilment routes approved by owner

[Master API reference](README.md)

## Purpose

Track orders securely and manage administrative fulfilment and cancellations.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| POST | `/orders/track` | Public, rate limited | 200 | reference, phone_number → safe order detail, balances and status |
| GET | `/admin/orders` | Staff: orders.read | 200 | Search, status, batch, pagination → operational list |
| GET | `/admin/orders/{id}` | Staff: orders.read | 200 | Order and items, permitted payment summaries |
| PATCH | `/admin/orders/{id}/notes` | Staff: orders.update | 200 | internal_note → updated note |
| PATCH | `/admin/orders/{id}/fulfilment` | Staff: orders.update | 200 | fulfilment_method → allowed pickup/delivery change |
| POST | `/admin/orders/{id}/ready` | Staff: orders.fulfil | 200 | Confirm complete goods ready |
| POST | `/admin/orders/{id}/complete` | Staff: orders.fulfil | 200 | Confirm pickup/delivery after full payment |
| POST | `/admin/orders/bulk-status` | Staff: orders.fulfil | 200 | order IDs, target status, versions → per-order results |
| POST | `/admin/orders/{id}/cancel` | Staff for unpaid; owner for paid | 200 | reason, expected version → cancellation and applicable refund workflow |
| POST | `/admin/orders` | Staff: orders.create | 201 | Same validated checkout contract for assisted order; no manual payment entry |

## Business rules

- Track only by unpredictable reference plus normalized matching phone; generic not-found response and rate limits; never log credentials.
- Confirmed requires minimum deposit; ready is independent of payment progress; completion requires full payment and goods handed over.
- Procurement/transit transitions originate from batch services; stocked orders can skip procurement.
- Financial terms locked after accepted payment except explicit approved rollover workflow.
- Unpaid cancellation releases reservation once after unresolved payment reconciliation; paid cancellation requires owner and inventory disposition.
- Bulk operation validates permissions, lifecycle and versions per order; no item-level fulfilment status.

## Illustrative journey

```mermaid
flowchart TD
A[Checkout creates pending order] --> B[Verified minimum payment]
B --> C[Confirmed]
C -->|Preorder| D[Batch procure and ship]
C -->|Stocked| E[POST ready]
D --> E
E --> F{Fully paid?}
F -->|No| G[Await balance payment]
G --> F
F -->|Yes| H[POST complete]
A --> I[Expiry or authorized cancellation]
C --> J[Owner cancellation and refund workflow]
K[POST /orders/track] --> L[Return safe status]
```

## Database dependencies

orders, order_items, customers, payments, refunds, order_rollovers, product_variants, procurement_batches, audit_logs, notifications

## Design notes / acceptance checks

Customer cancellation remains privately requested, not self-service, based on earlier business rules; guest track uses POST to avoid sensitive query strings. M4 implements assisted order creation and administrative retrieval. Payment, fulfilment, cancellation, and bulk status transitions are assigned to later milestones. Business-initiated refund policy remains unresolved.

Owner-approved public tracking limit: 10 attempts per 15 minutes per IP by default, configurable. The database counter is incremented atomically and returns 429 with `Retry-After` when exceeded. Invalid reference or phone combinations return the same generic 404. Tracking rate-limit records contain no raw credentials.

M4 permissions granted to worker and owner: `customers.read`, `customers.update`, `customers.orders.read`, `orders.read`, `orders.create`, `orders.update`, and `orders.fulfil`. `orders.cancel.paid` is owner-only. Permissions are provisioned idempotently for existing roles. M4 routes enforce the permissions they use; later milestone routes must enforce the remaining grants when implemented.

M6 approval: `READY` records that all applicable goods are physically available, including for an order with an outstanding balance. Collection or delivery completion requires provider-verified full payment. Orders in a partially received batch remain unready until the finalized batch obligations are physically available. Authorized staff use the approved fulfilment-method, ready, complete and bulk-status routes; each successful transition is audited. Pickup-to-delivery changes do not recalculate historical order totals because local delivery charges remain private.

M7 approval (2026-12-14): the documented cancellation route is approved. Workers may cancel unpaid orders; paid cancellations require the owner. Record whether the request originated with the customer or business, the reason, and audit actor. Unresolved payment attempts must be reconciled first. Completed or procurement-committed orders are ineligible. Release unpaid reservations once; paid goods require separate inventory disposition. Business-initiated cancellation refunds 100% of eligible accepted funds; customer-requested cancellation uses the order's agreed percentage through the separate refund approval workflow.
