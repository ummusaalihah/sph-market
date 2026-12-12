# 18. Webhooks API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

[Master API reference](README.md)

## Purpose

Receive verified external provider events and reconcile durable records.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| POST | `/webhooks/paystack` | Provider signature | 200 | Signed payment/refund event → verify and process or durably accept |
| GET | `/webhooks/whatsapp` | Provider verification challenge | 200 | Validate configured verification token and return challenge |
| POST | `/webhooks/whatsapp` | Provider signature | 200 | Signed delivery/read event → update notification state |

## Business rules

- Authenticate provider events using documented signature over required raw request bytes; reject invalid signatures before effects.
- Payment callbacks trigger server-side verification and shared payment service; deduplicate by provider references and atomic state transitions.
- Refund callbacks update only verified original transaction outcomes; uncertain events reconcile before retries.
- WhatsApp delivery callbacks update matched provider_message_id; unknown or out-of-order events must not corrupt state.
- Acknowledge only after durable local handling or durable enqueue; transient failure returns retryable error.
- Never expose secrets in logs; inbound WhatsApp conversation handling deferred, not implied by delivery webhook.

## Illustrative journey

```mermaid
flowchart TD
A[Provider callback] --> B[Validate signature and parse]
B --> C{Authentic?}
C -->|No| D[Reject]
C -->|Yes| E{Event type}
E -->|Payment or refund| F[Verify provider outcome]
E -->|Message status| G[Match notification ID]
F --> H[Apply idempotent transaction]
G --> H
H --> I[Commit and acknowledge]
H -->|Transient failure| J[Return retryable error]
```

## Database dependencies

payments, refunds, refund_transactions, orders, order_items, notifications, audit_logs

## Design notes / acceptance checks

Provider-specific event names, signature formats, retry expectations and durable unknown-event handling require integration verification. No webhook inbox table added by this proposal; inbound message deduplication deferred.
