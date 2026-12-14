# 13. MOQ rollovers API

Version 0.1 · 2026-12-11 · M7 routes and permissions approved by owner 2026-12-14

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

Replacement-order semantics and JSON allocations follow the M7 approved decisions below. JSON allocations lack native nested foreign keys and require transactional validation.

## M7 approved decisions · 2026-12-14

- A completed rollover creates a replacement order and retains original payment records. The rollover row stores validated original-payment allocations as JSONB. The customer accepts a proposal fingerprint through order reference and normalized phone proof; acceptance time records consent. Completion revalidates current purchase terms and destination eligibility.
- Allocate only up to the replacement order total. Any excess becomes a 100% refund obligation against original eligible payments, persisted atomically with the replacement order and allocations. Process the external refund asynchronously. No wallet or unspecified residual credit is created.
- Guest lookup, acceptance, and decline use the existing database-backed public rate limiter. Owner routes control proposals and completion; workers receive read access.
