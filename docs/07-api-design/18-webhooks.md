# 18. Webhooks API

Version 0.3 · 2026-12-14 · Payment, refund and WhatsApp status webhook scopes approved by owner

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

M5 approval adds a durable payment webhook inbox. Persist authenticated events before acknowledgement; retries and concurrent processing must not duplicate financial effects. Prefer `Paystack-Signature` when present: verify HMAC-SHA512 of the timestamp, a period, and the original raw body with the dedicated webhook signing secret; allow multiple v1 signatures and rotated secrets, compare in constant time, and enforce ±300 seconds. Reject malformed, expired, or invalid modern signatures without legacy fallback. Accept legacy `x-paystack-signature` only when the modern header is absent, legacy verification is explicitly enabled, and a secret key is configured. Independently verify transactions with Paystack before applying any money. The M5 endpoint covers payment events; refund and WhatsApp event handling remain outside this milestone.

M7 owner approval (2026-12-14): handle refund events through the same durable inbox, matching the original refund attempt reference and independently checking provider refund status before applying financial effects. Unknown or uncertain outcomes remain subject to reconciliation.

M8 owner approval (2026-12-14): enable WhatsApp verification challenge and signed status callbacks. Verify Meta's `X-Hub-Signature-256` HMAC-SHA256 over the original raw request body with the configured app secret before applying delivery status. Apply matched statuses monotonically and idempotently; an unknown provider message must receive a retryable response. Inbound conversations remain outside M8.
