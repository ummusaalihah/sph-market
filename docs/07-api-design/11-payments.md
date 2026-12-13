# 11. Payments API

Version 0.2 · 2026-12-13 · Approved for M5 by owner

[Master API reference](README.md)

## Purpose

Initialize, verify and reconcile provider payments and instalments.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| POST | `/payments/initialize` | Guest order proof, rate limited | 201 | reference, phone_number, amount, idempotency key → payment reference and provider checkout URL |
| POST | `/payments/verify` | Guest order proof, rate limited | 200 | order reference, phone, payment reference → safe verified status and balance |
| GET | `/admin/payments` | Staff: payments.read | 200 | Filters → permitted payment status records |
| GET | `/admin/payments/{id}` | Staff: payments.read | 200 | Payment status; reconciliation details owner-only |
| POST | `/admin/payments/{id}/verify` | Staff: payments.verify | 200 | Trigger server-side verification |
| POST | `/admin/payments/{id}/reconcile` | Owner: payments.reconcile | 200 | Verified outcome resolution, reason → audit; never invent provider receipt |

## Business rules

- One record per initialized attempt; expected, received and applied amounts have separate meanings.
- Never trust browser success; verify transaction reference, provider status, amount and currency server-side.
- Lock order and payment rows; apply valid money once, confirm deposit threshold and commit full in-stock reservation in same transaction.
- Unexpected receipts remain recorded but not automatically applied; no manual payment entry.
- Do not over-credit; prevent stale financial-version attempts and late payment auto-confirmation on expired orders.
- Use durable payment reference and reconcile ambiguous provider calls before retry; no external call inside long database lock.

## Illustrative journey

```mermaid
flowchart TD
A[POST payments initialize] --> B[Validate order and amount]
B --> C[Persist pending attempt]
C --> D[Initialize provider checkout]
D --> E[Customer pays]
E --> F[Webhook or POST verify]
F --> G[Server verifies provider transaction]
G --> H{Matches and applicable?}
H -->|Yes| I[Apply once and update order atomically]
H -->|No| J[Record actual receipt and flag review]
I --> K[Queue notification]
J --> L[Owner reconciliation or refund]
```

## Database dependencies

orders, order_items, payments, product_variants, refunds, order_rollovers, audit_logs, notifications

## Design notes / acceptance checks

M5 approval: one independent provider checkout per order; compatible installments and multiple resolved attempts may share an order. The unique `(order_id, idempotency_key)` payment initialization record stores the request fingerprint and result. Pending or uncertain attempts reconcile before another attempt. Owner reconciliation permits provider re-verification and recording review acknowledgement only; it cannot create credit without verified provider evidence. Actual received amount, currency, and reconciliation reason remain recorded. Guest initialization and verification have independent atomic database-backed IP limits, initially 10 attempts per 15 minutes each; exceeded limits return 429 with `Retry-After`. Rate-limit records contain no raw customer credentials and expired records are cleaned. Production requires explicit Paystack selection and valid credentials; local and automated tests default to mock. Paystack failure never falls back to mock. The `payments.read` and `payments.verify` permissions belong to owner and worker; `payments.reconcile` belongs to owner only. Financial reports stay owner-only.
