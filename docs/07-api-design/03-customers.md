# 03. Customers API

Version 0.1 · 2026-12-11 · Reviewed in conversation; consolidated

[Master API reference](README.md)

## Purpose

Maintain customer records and purchasing history without guest registration.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/customers` | Staff: customers.read | 200 | search, pagination → customer list |
| GET | `/customers/{id}` | Staff: customers.read | 200 | Customer profile |
| PATCH | `/customers/{id}` | Staff: customers.update | 200 | full_name, phone_number, email → corrected profile |
| GET | `/customers/{id}/orders` | Staff: customers.orders.read | 200 | status, pagination → history |

## Business rules

- Checkout creates customers automatically using normalized unique phone; email required, not unique.
- Unverified checkout cannot overwrite customer profiles or reveal history.
- Contact changes do not rewrite order snapshots; phone changes require appropriate verification and clear stale verification state.
- No permanent deletion or public customer list.

## Illustrative journey

```mermaid
flowchart TD
A[Guest checkout] --> B[Find or create customer internally]
B --> C[Create order with contact snapshot]
D[Staff] --> E[GET /customers]
E --> F[GET /customers/id]
F --> G[GET /customers/id/orders]
F --> H[PATCH /customers/id]
H --> I[Validate uniqueness and audit]
```

## Database dependencies

customers, orders, audit_logs

## Design notes / acceptance checks

Retain reviewed route names without /admin; access is enforced independently of URL prefix.
