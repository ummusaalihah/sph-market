# 16. Business settings API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

[Master API reference](README.md)

## Purpose

Manage the singleton business configuration and safe public checkout policy.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/settings/checkout` | Public | 200 | Safe policy summary: deposit, refund conditions and available fulfilment methods |
| GET | `/admin/settings` | Owner: settings.read | 200 | Complete business settings |
| PATCH | `/admin/settings` | Owner: settings.update | 200 | Allowed price mode, markup, buffer, FX refresh/max age, refund/deposit, quote validity |

## Business rules

- Use one business_settings record (id=1); no separate pricing settings table.
- Only authorized owner may change protected settings; audit previous/new values.
- Validate percentages and positive time intervals; preorder deposit at least 50%, in-stock full payment.
- Changes do not retroactively alter accepted orders; failed MOQ refund remains 100% of eligible amount.
- Currency-specific update modes remain in currency_settings and Pricing API.

## Illustrative journey

```mermaid
flowchart TD
A[Owner GET settings] --> B[PATCH settings]
B --> C[Authorize and validate]
C --> D[Lock singleton and audit]
D --> E[Commit changes]
E --> F[New quotes use applicable policies]
E --> G[Pricing service uses updated configuration]
H[GET public checkout settings] --> I[Return safe policy only]
```

## Database dependencies

business_settings, currency_settings, audit_logs, orders

## Design notes / acceptance checks

Public policy endpoint and settings.read permission proposed. Actual default values and effect of configuration changes on outstanding quotes require confirmation.
