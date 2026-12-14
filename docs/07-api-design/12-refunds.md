# 12. Refunds API

Version 0.1 · 2026-12-11 · M7 routes and permissions approved by owner 2026-12-14

[Master API reference](README.md)

## Purpose

Approve and execute refunds against original provider payments.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/refunds` | Staff: refunds.read | 200 | Operational refund status list; protected details redacted |
| GET | `/admin/refunds/{id}` | Staff: refunds.read | 200 | Request and transaction status |
| POST | `/admin/orders/{id}/refunds` | Staff: refunds.request | 201 | refund_type, reason → server-calculated request |
| POST | `/admin/refunds/{id}/approve` | Owner: refunds.approve | 200 | Expected version/amount → approved funds reservation |
| POST | `/admin/refunds/{id}/reject` | Owner: refunds.approve | 200 | reason → reject request |
| POST | `/admin/refunds/{id}/process` | Owner: refunds.process | 202 | Queue approved refund execution |
| POST | `/admin/refund-transactions/{id}/verify` | Owner: refunds.process | 200 | Reconcile provider outcome |
| POST | `/admin/refund-transactions/{id}/retry` | Owner: refunds.process | 202 | Retry confirmed failed amount only |

## Business rules

- Default standard cancellation refund uses accepted percentage (90%); failed MOQ refunds use 100% of remaining eligible funds.
- Approval is separate from provider success; reserve approved funds against duplicate refunds and rollovers.
- One request may split across multiple original payments; preserve transaction attempts and original payment provenance through rollover chains.
- Partial success remains partially_processed; retry only confirmed failures, never ambiguous outcomes.
- Refund records immutable historically; no deletion; verify actual outcome before completion.

## Illustrative journey

```mermaid
flowchart TD
A[POST order refund request] --> B[Calculate eligible amount]
B --> C{Owner approval?}
C -->|Reject| D[Record reason]
C -->|Approve| E[Reserve funds and allocate transactions]
E --> F[POST process or worker]
F --> G[Submit provider refunds]
G --> H[Verify each transaction]
H --> I{All successful?}
I -->|Yes| J[Mark refund successful and notify]
I -->|No| K[Partial progress or review]
K --> L[Verify or safely retry]
```

## Database dependencies

orders, payments, refunds, refund_transactions, order_rollovers, audit_logs, notifications

## Design notes / acceptance checks

Provider capabilities and retry behavior follow the M7 approved decisions below. Process jobs use durable refund transaction rows without a new queue table.

## M7 approved decisions · 2026-12-14

- Business-initiated paid cancellation refunds 100% of eligible accepted funds; voluntary customer cancellation uses the order's agreed percentage; unsuccessful MOQ refunds 100% of remaining eligible funds. Cancellation initiator is recorded explicitly.
- Allocate eligible original payments by provider-confirmed receipt time, then payment ID. Reserve approved refunds against rollover allocations. Every provider attempt has a durable unique reference. Ambiguous attempts are reconciled by that reference; only provider-confirmed terminal failures can receive a new attempt reference.
- Provider refund initiation is not success. Verify provider status and amount/currency against the original transaction, preserve unresolved records, and keep financial review separate from payment credit. Use Paystack's documented `POST /refund` and reference lookup; provider calls occur after committing durable request state.
- A completed rollover with excess credit creates an owner-approved 100% refund obligation for the excess in the same database transaction. The worker executes it asynchronously.
