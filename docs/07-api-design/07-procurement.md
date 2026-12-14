# 07. Procurement API

Version 0.2 · 2026-12-14 · M6 lifecycle and permissions approved by owner

[Master API reference](README.md)

## Purpose

Manage deadline-based batches and independent MOQ campaigns.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/batches` | Staff: batches.read | 200 | Filters → batches |
| GET | `/admin/batches/{id}` | Staff: batches.read | 200 | Batch detail and summary |
| POST | `/admin/batches` | Staff: batches.create | 201 | name, reference, shipping_method, closes_at, estimated_arrival_at → draft |
| PATCH | `/admin/batches/{id}` | Staff: batches.update | 200 | Allowed metadata and timing fields |
| POST | `/admin/batches/{id}/open` | Staff: batches.open | 200 | Open draft |
| POST | `/admin/batches/{id}/close` | Staff: batches.close | 200 | Finalize expired batch only |
| POST | `/admin/batches/{id}/procure` | Staff: batches.procure | 200 | Confirm actual purchase |
| POST | `/admin/batches/{id}/ship` | Staff: batches.ship | 200 | Confirm shipment |
| POST | `/admin/batches/{id}/arrive` | Staff: batches.arrive | 200 | Confirm arrival |
| POST | `/admin/batches/{id}/cancel` | Owner: batches.cancel | 200 | reason → cancel under policy |
| GET | `/admin/batches/{id}/orders` | Staff: batches.read | 200 | Associated orders |
| GET | `/admin/batches/{id}/items` | Staff: batches.read | 200 | Aggregate eligible quantities by variant |
| GET | `/admin/moq-campaigns` | Staff: moq_campaigns.read | 200 | List campaigns |
| GET | `/admin/moq-campaigns/{id}` | Staff: moq_campaigns.read | 200 | Details and progress |
| POST | `/admin/moq-campaigns` | Staff: moq_campaigns.manage | 201 | batch_id, name, terms, min_quantity |
| PATCH | `/admin/moq-campaigns/{id}` | Staff: moq_campaigns.manage | 200 | Allowed campaign updates |
| POST | `/admin/moq-campaigns/{id}/open` | Staff: moq_campaigns.manage | 200 | Open campaign |
| POST | `/admin/moq-campaigns/{id}/cancel` | Owner: moq_campaigns.cancel | 200 | reason → cancel |
| GET | `/admin/moq-campaigns/{id}/orders` | Staff: moq_campaigns.read | 200 | Participating orders |

## Business rules

- No batch maximum capacity; deadlines block new commitments even before closure job runs.
- MOQ inherits batch expiration; eligible deposit-paid quantities count; minimum is not a maximum.
- Finalize campaigns independently within batch closure transaction; failed campaigns offer refund or rollover.
- Procurement list includes eligible orders and unallocated incoming stock, without duplicate commitments.
- Arrival does not establish full payment or automatically receipt unallocated stock.

## Illustrative journey

```mermaid
flowchart TD
A[POST batch and campaigns] --> B[Open batch and campaigns]
B --> C[Accept eligible customer commitments]
C --> D[Batch deadline]
D --> E[Scheduled close or POST close]
E --> F{MOQ threshold met?}
F -->|Yes| G[Finalize eligible procurement]
F -->|No| H[Refund or rollover]
G --> I[POST procure]
I --> J[POST ship]
J --> K[POST arrive]
```

## Database dependencies

procurement_batches, moq_campaigns, purchase_offers, orders, order_items, incoming_stock, payments, audit_logs, notifications

## Design notes / acceptance checks

Supplier shortages, variant pooling and late payments at expiration remain unresolved. Restrict commercial changes after commitments; do not silently change customer terms.

M3 implementation boundary: an expired batch with an open MOQ campaign cannot be finalized until payment-based eligible order quantities are available in the later purchasing/payment milestones. M3 does not assume an open campaign failed merely because its qualifying orders are not yet represented. Draft campaigns may be cancelled when the parent batch closes.

## M6 owner-approved decisions

- Each campaign has `qualification_mode` (`pooled` by default, or `single_buyer`). Pooled mode sums payment-qualified quantities across variants within that campaign only. Single-buyer mode requires one eligible customer order to independently meet the minimum. Mode and minimum become immutable after opening.
- An order qualifies only through accepted provider-verified payments meeting its snapshotted initial payment threshold, with provider-confirmed payment time at or before the batch deadline. Pending attempts must be reconciled before finalization. Persistently unresolved attempts are flagged for owner review; late successful receipts stay in financial reconciliation and never change frozen procurement quantities.
- Closure freezes eligible offer, variant and campaign quantities. An expired campaign with zero eligible quantity finalizes unsuccessful. A worker may close expired batches using the same transactional service as staff.
- Staff confirms procurement, shipment and cumulative per-variant arrivals through the documented routes. Partial supplier receipts stay in review; customer goods remain allocated outside general available stock. No customer receives priority during a shortage. READY requires physical availability of all finalized batch obligations; full verified payment is required for collection or completion.
- `batches.procure`, `batches.ship` and `batches.arrive` are granted to owner and worker idempotently. Existing `batches.close`, `batches.read`, `moq_campaigns.read` and `moq_campaigns.manage` assignments remain in force.
