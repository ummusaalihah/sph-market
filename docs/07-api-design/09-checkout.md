# 09. Checkout API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

[Master API reference](README.md)

## Purpose

Validate cart offers, split incompatible purchases and create guest orders safely.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| POST | `/checkout/quote` | Public, rate limited | 200 | Items with offer_id and quantity, fulfilment choice → grouped quote, totals, minimum deposit, expiry |
| POST | `/checkout/orders` | Public, rate limited | 201 | Selected groups, customer name/phone/email, accepted quote, idempotency key → order references and payment requirements |

## Business rules

- Cart lives on frontend; backend recalculates prices and validates offer, variant, batch deadlines and quantities.
- Separate in-stock, regular preorder and MOQ; different batches or campaigns form independent groups. Customer selects groups before submission.
- In-stock requires full payment; preorder and MOQ require at least configured 50% deposit. Deposit calculated with upward kobo rounding.
- Guest contact snapshots required; do not expose existing customer identity/history. Delivery locally arranged, fees excluded.
- Create selected groups and reserve physical stock atomically; scoped idempotency and request fingerprint prevent duplicate orders. Reject changed quote terms with 409 and fresh quote request.
- Quote expires; pending payment reconciliation must precede safe stock release. Never trust client totals.

## Illustrative journey

```mermaid
flowchart TD
A[Cart offer IDs and quantities] --> B[POST /checkout/quote]
B --> C[Validate and group purchases]
C --> D[Customer selects groups and accepts totals]
D --> E[POST /checkout/orders]
E --> F{Still valid and stock available?}
F -->|No| G[409 requote]
F -->|Yes| H[Find or create customer]
H --> I[Create orders and reserve stock atomically]
I --> J[Return secure references]
J --> K[Initialize payment separately per order]
```

## Database dependencies

customers, purchase_offers, product_variants, procurement_batches, moq_campaigns, business_settings, orders, order_items, audit_logs, notifications

## Design notes / acceptance checks

Proposed signed short-lived quote or server revalidation with canonical fingerprint; no extra quote table. Cross-group checkout idempotency and legitimate duplicate warning require design/testing. Independent payment per order is a proposed default.
