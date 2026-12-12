# 13. MOQ rollovers API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

[Master API reference](README.md)

## Purpose

Offer a replacement order after failed MOQ while preserving accepted terms and original payment provenance.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/rollovers` | Staff: rollovers.read | 200 | Filter by source order, destination campaign, status |
| GET | `/admin/rollovers/{id}` | Staff: rollovers.read | 200 | Proposal and permitted allocation details |
| POST | `/admin/orders/{id}/rollovers` | Owner: rollovers.propose | 201 | destination_campaign_id, applicable offer mapping, expiry → proposal with old/new terms |
| POST | `/rollovers/lookup` | Guest order proof, rate limited | 200 | Source reference and phone → safe pending proposal |
| POST | `/rollovers/{id}/accept` | Guest order proof, rate limited | 200 | Source reference, phone, accepted proposal fingerprint → recorded consent |
| POST | `/rollovers/{id}/decline` | Guest order proof, rate limited | 200 | Source reference and phone → decline proposal |
| POST | `/admin/rollovers/{id}/complete` | Owner: rollovers.complete | 200 | Finalize accepted proposal and create destination order |
| POST | `/admin/rollovers/{id}/cancel` | Owner: rollovers.propose | 200 | reason → cancel incomplete proposal |

## Business rules

- Database V0.3 uses source and destination orders with JSONB payment_allocations merged into order_rollovers; preserve both previous and offered terms.
- Require informed consent, applicable open destination campaign and same customer; revalidate accepted proposal before completion.
- Lock source/destination-related records and original payments; check refund reservations and prior transfers, enforce no cycles or duplicate completed outgoing rollovers.
- Allocate original payment IDs and exact amounts; validate JSON shape and totals; original payments unchanged, source loses transferred credit, destination gains credit without new revenue.
- New order qualifies only after minimum deposit reached. If credit exceeds destination payable amount, block completion pending agreed policy.
- Expiry/decline does not silently trigger transfer; failed MOQ refund remains available through authorized workflow.

## Illustrative journey

```mermaid
flowchart TD
A[MOQ fails] --> B[POST rollover proposal]
B --> C[Guest lookup and review new terms]
C --> D{Customer consents?}
D -->|Decline| E[Refund option]
D -->|Accept| F[Record accepted terms]
F --> G[POST complete and lock funds]
G --> H{Credit and campaign valid?}
H -->|No| I[Reject or reconcile]
H -->|Yes| J[Create replacement order and allocations]
J --> K[Mark source rolled over and notify]
K --> L[Destination deposit or balance payment]
```

## Database dependencies

order_rollovers, orders, order_items, payments, refunds, refund_transactions, moq_campaigns, procurement_batches, purchase_offers, audit_logs, notifications

## Design notes / acceptance checks

Replacement-order semantics follow V0.3 consolidation, not the earlier same-order proposal. JSON allocations lack native nested foreign keys; validate transactionally. Excess-credit policy and exact consent/expiry mechanism remain open.
