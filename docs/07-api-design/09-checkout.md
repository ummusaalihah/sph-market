# 09. Checkout API

Version 0.1 · 2026-12-13 · Approved for M4 by owner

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

M4 uses signed short-lived quotes and server revalidation; no quote table. Quote requests contain `items: [{offer_id, quantity}]` and `fulfilment_method: pickup|delivery`. The response contains grouped prices, a `quote_token`, and `expires_at`. Order submission contains that token, `selected_groups`, customer contact, and an idempotency key. Each selected group becomes an independent order and will use its own payment checkout in M5. Repeating the same submission returns the original result; changed payload with the same key is rejected. A durable checkout request record groups multiple order references under one key.

Owner-approved public quote rate limit: 30 requests per minute per IP by default, configurable. The database counter is incremented atomically and returns 429 with `Retry-After` when exceeded. Expired counters are removable. Rate-limit records contain no raw customer credentials.

The configured `JWT_SECRET` signs quotes and must contain at least 32 bytes. M4 housekeeping checks pending orders every minute and releases stock only when no payment attempt exists; any initialized attempt is left for M5 reconciliation. Rate-limit counter cleanup runs in the same task.
