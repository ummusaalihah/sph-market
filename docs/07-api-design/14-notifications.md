# 14. Notifications API

Version 0.2 · 2026-12-14 · M8 routes and permissions approved by owner

[Master API reference](README.md)

## Purpose

Persist, send and monitor customer messages without coupling external delivery to business transactions.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/notifications` | Staff: notifications.read | 200 | Order, event, status, pagination filters → records |
| GET | `/admin/notifications/{id}` | Staff: notifications.read | 200 | Message metadata, language, status, timestamps and sanitized errors |
| POST | `/admin/notifications/{id}/retry` | Staff: notifications.retry | 202 | Requeue a confirmed safely retryable failure |
| POST | `/admin/notifications/{id}/reconcile` | Owner: notifications.reconcile | 200 | Resolve uncertain provider outcome using evidence |

## Business rules

- Retain all notification records, template_language, read/delivered timestamps and retry metadata.
- Queue notification in business transaction; send only after commit with atomic job claims and processing leases.
- Unique event idempotency key; bounded retries, uncertain sends require reconciliation, not blind retry.
- Callbacks advance status monotonically; do not regress read to sent on out-of-order events.
- WhatsApp bot and template approval are later integration phase; no arbitrary public send endpoint; obtain required consent.

## Illustrative journey

```mermaid
flowchart TD
A[Business event commits] --> B[Insert pending notification]
B --> C[Worker claims record]
C --> D[Send approved WhatsApp template]
D --> E{Provider result}
E -->|Known success| F[Record sent and provider ID]
E -->|Known failure| G[Schedule bounded retry]
E -->|Uncertain| H[Flag review]
F --> I[Webhook delivery/read update]
G --> C
H --> J[Reconcile before retry]
```

## Database dependencies

notifications, orders, audit_logs

## Design notes / acceptance checks

No separate broker required initially. Provider approval, callback identity and template mapping must be validated. Notification payload access must be permission controlled.

## M8 owner approval (2026-12-14)

Queue only the eight events in the database design, within the business transaction. Automatic WhatsApp sending requires recorded customer consent, rechecked before delivery, and a configured approved utility template for the event. Missing consent, template or credentials creates a reviewable unsent record, with manual communication available. Manual follow-up is distinct from provider-confirmed delivery. Use mock delivery in development and tests; automated tests must not send customer messages.

Use at most five automatic attempts including the first, exponential backoff with jitter and applicable provider retry instructions. Workers use two-minute claims and must hold expired or ambiguous claims for owner review before another send. Reconciliation uses verified provider evidence or records manual follow-up; it must never invent delivery confirmation or blindly resend an uncertain attempt. A failed delivery must not reverse its originating business transaction. Owner and worker permissions in this module are approved and provisioned idempotently.
