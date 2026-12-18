# SPH Market | Master API design

Version 0.1 · 2026-12-11 · Logical REST API specification

## Scope and status

This directory consolidates the seven modules reviewed in conversation. Pricing (module 08) was approved for M3. Checkout and Orders (modules 09–10) were approved for M4 on 2026-12-13. Payments (module 11) and the payment portion of Webhooks (module 18) were approved for M5 on 2026-12-13. The Procurement lifecycle (module 07) and M6 fulfilment routes in Orders (module 10) were approved on 2026-12-14. Refunds and Rollovers (modules 12–13) were approved for M7. Notifications and Reporting (modules 14–15), and WhatsApp status webhooks in module 18, were approved for M8 on 2026-12-14. Modules 16–17 remain proposed. Database Design V0.3 and Authentication API V0.1 are the baseline, with approved M4–M8 persistence additions. Earlier planning documents contain superseded rules; V0.3 and the latest approved decisions take precedence.

## Common conventions

- Base URL path: `/api/v1`; every route below is relative to it. JSON unless stated otherwise; HTTPS in production.
- UUID resource IDs unless specified (public product slug, currency code, secure order references). Monetary values are decimal strings in NGN, not floating point; timestamps ISO 8601 UTC.
- Staff: bearer access JWT, valid active session and database-backed permissions. Refresh token in Secure HttpOnly cookie with origin/CSRF checks. Owner-only permissions are explicitly marked.
- Guests: no accounts; order-specific proof is unpredictable reference plus normalized phone. Rate-limit guest tracking and payment/rollover requests; use generic failure messages. Never place proof in URL query strings or logs.
- External callbacks: verify provider authentication and use shared services; never trust frontend payment success.
- Lists: `limit` and `offset`, bounded server-side; proposed response `{items, total, limit, offset}`. Stable ordering and safe filters. Default 20, maximum 100 (proposed).
- Mutation endpoints validate allowed fields, state and permissions; reject extra protected fields. Use optimistic version checks or transactional row locks as applicable. Record audit and enqueue notifications in the same local transaction where required.
- Idempotency for checkout, payment initialization, stock receipts and financial operations: stable request identity plus payload validation; preserve existing references on safe retries. Exact storage for payment initialization and some administrative mutations still needs design.
- Public data excludes supplier costs, internal notes, other customer history and protected financial details. Staff responses are permission-filtered, including exports.
- Reviewed staff identity/customer routes retain their existing `/users`, `/roles`, `/permissions`, `/customers` paths; subsequent operational routes use `/admin`. Prefix is organizational, never authorization. A later naming cleanup is optional.
- Register static routes before conflicting dynamic routes. No direct generic CRUD for financial state transitions.

### Response and errors

Successful responses use the resource or documented result directly; 204 has no body. 202 indicates accepted asynchronous work, not provider success. Proposed common error envelope:

```json
{"error":{"code":"ORDER_CONFLICT","message":"Order is no longer available for this operation","request_id":"request-id"}}
```

| Status | Meaning |
|---|---|
| 400 | Invalid business operation |
| 401 | Invalid or missing authentication |
| 403 | Insufficient permission or failed origin/CSRF check |
| 404 | Resource not found or generic guest proof failure |
| 409 | State, version, uniqueness, price or idempotency conflict |
| 422 | Invalid request fields |
| 429 | Rate limit |
| 502 / 503 | Provider or transient dependency failure |

## Module index

| # | Module | Status | Endpoints |
|---|---|---|---:|
| 01 | [Authentication](01-authentication.md) | Reviewed | 6 |
| 02 | [Users and RBAC](02-users-rbac.md) | Reviewed | 10 |
| 03 | [Customers](03-customers.md) | Reviewed | 4 |
| 04 | [Catalogue](04-catalogue.md) | Reviewed | 17 |
| 05 | [Purchase offers](05-purchase-offers.md) | Reviewed | 6 |
| 06 | [Inventory](06-inventory.md) | Reviewed | 8 |
| 07 | [Procurement](07-procurement.md) | M6 lifecycle approved | 19 |
| 08 | [Pricing](08-pricing.md) | Approved for M3 | 10 |
| 09 | [Checkout](09-checkout.md) | Approved for M4 | 2 |
| 10 | [Orders](10-orders.md) | M4, M6 fulfilment, and M7 cancellation approved | 10 |
| 11 | [Payments](11-payments.md) | Approved for M5 | 6 |
| 12 | [Refunds](12-refunds.md) | Approved for M7 | 8 |
| 13 | [MOQ rollovers](13-rollovers.md) | Approved for M7 | 8 |
| 14 | [Notifications](14-notifications.md) | Approved for M8 | 4 |
| 15 | [Dashboard and reporting](15-dashboard.md) | Approved for M8 | 8 |
| 16 | [Business settings](16-settings.md) | Proposed | 3 |
| 17 | [Audit](17-audit.md) | Proposed | 2 |
| 18 | [Webhooks](18-webhooks.md) | Payment M5, refund M7 and WhatsApp M8 portions approved | 3 |
| | **Total** | | **134** |

## Overall business journey

```mermaid
flowchart TD
    A[Staff authentication and RBAC] --> B[Catalogue and purchase offers]
    C[Pricing and FX] --> B
    D[Inventory and procurement setup] --> B
    B --> E[Public catalogue]
    E --> F[Quote and grouped checkout]
    F --> G[Customer and order creation]
    G --> H[Payment initialization]
    H --> I[Verified payment or webhook]
    I --> J[Confirmed order]
    J --> K{Purchase type}
    K -->|In stock| L[Ready]
    K -->|Preorder or MOQ| M[Batch expiration and qualification]
    M -->|Eligible| N[Procure ship arrive]
    N --> L
    M -->|MOQ fails| O[Refund or rollover]
    O -->|Accepted rollover| G
    O -->|Refund| P[Verified refund transactions]
    L --> Q{Fully paid?}
    Q -->|No| H
    Q -->|Yes| R[Complete fulfilment]
    I --> S[Notifications and audit]
    R --> S
    P --> S
    S --> T[Reporting and operational review]
```

## Complete endpoint reference

### 01. [Authentication](01-authentication.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/auth/login` | Public, rate limited | 200 | identifier, password → access token and refresh cookie |
| POST | `/auth/refresh` | Refresh cookie | 200 | Rotate refresh token; return new token pair |
| POST | `/auth/logout` | Refresh cookie when available | 204 | Revoke identified session and clear cookie |
| POST | `/auth/logout-all` | Staff session | 204 | Revoke all sessions |
| GET | `/auth/me` | Staff session | 200 | Profile, role and permissions |
| POST | `/auth/change-password` | Staff session | 204 | current_password, new_password → revoke sessions |

### 02. [Users and RBAC](02-users-rbac.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/users` | Owner: users.create | 201 | full_name, username, email, password, role_id → profile |
| GET | `/users` | Owner: users.read | 200 | search, role_id, is_active, limit, offset → list |
| GET | `/users/{id}` | Owner: users.read | 200 | Staff profile |
| PATCH | `/users/{id}` | Owner: users.update | 200 | full_name, username, email → profile |
| PATCH | `/users/{id}/role` | Owner: users.change_role | 200 | role_id → updated profile |
| PATCH | `/users/{id}/status` | Owner: users.change_status | 200 | is_active, reason on deactivation → profile |
| POST | `/users/{id}/reset-password` | Owner: users.reset_password | 204 | new_password → invalidate sessions |
| GET | `/roles` | Owner: roles.read | 200 | List seeded roles |
| GET | `/roles/{id}` | Owner: roles.read | 200 | Role and permissions |
| GET | `/permissions` | Owner: permissions.read | 200 | Permission codes and descriptions |

### 03. [Customers](03-customers.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/customers` | Staff: customers.read | 200 | search, pagination → customer list |
| GET | `/customers/{id}` | Staff: customers.read | 200 | Customer profile |
| PATCH | `/customers/{id}` | Staff: customers.update | 200 | full_name, phone_number, email → corrected profile |
| GET | `/customers/{id}/orders` | Staff: customers.orders.read | 200 | status, pagination → history |

### 04. [Catalogue](04-catalogue.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/categories` | Public | 200 | Active categories |
| GET | `/admin/categories` | Staff: categories.manage | 200 | All categories |
| POST | `/admin/categories` | Staff: categories.manage | 201 | name, slug, description → category |
| PATCH | `/admin/categories/{id}` | Staff: categories.manage | 200 | Metadata or active state |
| GET | `/products` | Public | 200 | search, category, pagination → published products |
| GET | `/products/{slug}` | Public | 200 | Product, variants, images, eligible offers |
| GET | `/admin/products` | Staff: products.read | 200 | Include drafts, filters |
| GET | `/admin/products/{id}` | Staff: products.read | 200 | Administrative product details, redact protected costs |
| POST | `/admin/products` | Staff: products.create | 201 | name, slug, category_id, description → draft |
| PATCH | `/admin/products/{id}` | Staff: products.update | 200 | Non-financial product fields |
| PATCH | `/admin/products/{id}/status` | Staff: products.publish | 200 | is_active → publish or deactivate |
| POST | `/admin/products/{id}/variants` | Staff: variants.manage | 201 | sku, name, attributes → variant |
| GET | `/admin/products/{id}/variants` | Staff: variants.manage | 200 | Variants |
| PATCH | `/admin/variants/{id}` | Staff: variants.manage | 200 | Non-stock variant metadata or active state |
| POST | `/admin/products/{id}/images` | Staff: product_images.manage | 201 | Multipart image, optional variant_id, alt_text, sort_order |
| PATCH | `/admin/images/{id}` | Staff: product_images.manage | 200 | Metadata or display order |
| DELETE | `/admin/images/{id}` | Staff: product_images.manage | 204 | Remove image reference; reconcile external storage |

### 05. [Purchase offers](05-purchase-offers.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/variants/{id}/offers` | Public | 200 | Available customer-safe offers |
| GET | `/admin/offers` | Staff: offers.read | 200 | Filters and pagination |
| GET | `/admin/offers/{id}` | Staff: offers.read | 200 | Offer details; financial fields owner-only |
| POST | `/admin/offers` | Staff: offers.create | 201 | variant_id, purchase_type, batch_id, moq_campaign_id, min_order_quantity → inactive offer |
| PATCH | `/admin/offers/{id}` | Staff: offers.update | 200 | Allowed non-pricing fields |
| PATCH | `/admin/offers/{id}/status` | Staff: offers.activate or offers.deactivate | 200 | is_active → updated offer |

### 06. [Inventory](06-inventory.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/inventory` | Staff: inventory.read | 200 | Variant filters → inventory list |
| GET | `/admin/inventory/{variant_id}` | Staff: inventory.read | 200 | Available, reserved, incoming quantities |
| POST | `/admin/inventory/{variant_id}/adjustments` | Staff: inventory.adjust | 200 | quantity_change, reason, idempotency key → quantity |
| GET | `/admin/inventory/incoming` | Staff: inventory.read | 200 | Expected stock list |
| POST | `/admin/inventory/incoming` | Staff: incoming_stock.create | 201 | variant_id, batch_id, expected_quantity |
| PATCH | `/admin/inventory/incoming/{id}` | Staff: incoming_stock.update | 200 | Allowed expected-stock changes |
| POST | `/admin/inventory/incoming/{id}/receive` | Staff: incoming_stock.receive | 200 | Cumulative received quantity, receipt finalization flag → inventory |
| POST | `/admin/inventory/incoming/{id}/cancel` | Staff: incoming_stock.cancel | 200 | reason → cancel remaining expected stock |

### 07. [Procurement](07-procurement.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/batches` | Staff: batches.read | 200 | Filters → batches |
| GET | `/admin/batches/{id}` | Staff: batches.read | 200 | Batch detail and summary |
| POST | `/admin/batches` | Staff: batches.create | 201 | name, reference, shipping_method, closes_at, estimated_arrival_at → draft |
| PATCH | `/admin/batches/{id}` | Staff: batches.update | 200 | Allowed metadata and timing fields |
| POST | `/admin/batches/{id}/open` | Staff: batches.open | 200 | Open draft |
| POST | `/admin/batches/{id}/close` | Staff: batches.close | 200 | Finalize expired batch only |
| POST | `/admin/batches/{id}/procure` | Staff: batches.procure | 200 | Confirm actual purchase |
| POST | `/admin/batches/{id}/ship` | Staff: batches.ship | 200 | Confirm shipment |
| POST | `/admin/batches/{id}/arrive` | Staff: batches.arrive | 200 | Confirm arrival |
| POST | `/admin/batches/{id}/cancel` | Owner: batches.cancel | 200 | reason → cancel under policy |
| GET | `/admin/batches/{id}/orders` | Staff: batches.read | 200 | Associated orders |
| GET | `/admin/batches/{id}/items` | Staff: batches.read | 200 | Aggregate eligible quantities by variant |
| GET | `/admin/moq-campaigns` | Staff: moq_campaigns.read | 200 | List campaigns |
| GET | `/admin/moq-campaigns/{id}` | Staff: moq_campaigns.read | 200 | Details and progress |
| POST | `/admin/moq-campaigns` | Staff: moq_campaigns.manage | 201 | batch_id, name, terms, min_quantity |
| PATCH | `/admin/moq-campaigns/{id}` | Staff: moq_campaigns.manage | 200 | Allowed campaign updates |
| POST | `/admin/moq-campaigns/{id}/open` | Staff: moq_campaigns.manage | 200 | Open campaign |
| POST | `/admin/moq-campaigns/{id}/cancel` | Owner: moq_campaigns.cancel | 200 | reason → cancel |
| GET | `/admin/moq-campaigns/{id}/orders` | Staff: moq_campaigns.read | 200 | Participating orders |

### 08. [Pricing](08-pricing.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/exchange-rates` | Owner: exchange_rates.read | 200 | Currency, active, date filters → rate history |
| POST | `/admin/exchange-rates/manual` | Owner: exchange_rates.update | 201 | base_currency, rate, source → active rate and manual mode |
| GET | `/admin/currencies` | Owner: exchange_rates.read | 200 | Currency modes and current rate status |
| PATCH | `/admin/currencies/{code}/mode` | Owner: exchange_rates.update | 200 | update_mode → validated mode and rate |
| POST | `/admin/currencies/{code}/refresh` | Owner: exchange_rates.update | 200 | Retrieve fresh automatic rate; refuse manual mode |
| GET | `/admin/pricing/pending` | Owner: pricing.approve | 200 | Offers with pending price proposals |
| POST | `/admin/offers/{id}/price-preview` | Owner: pricing.update | 200 | Proposed inputs → calculation without publication |
| PATCH | `/admin/offers/{id}/pricing` | Owner: pricing.update | 200 | Fixed or dynamic inputs, shipping_fee → published or pending price |
| POST | `/admin/offers/{id}/pricing/approve` | Owner: pricing.approve | 200 | Expected proposal fingerprint → publish validated proposal |
| POST | `/admin/offers/{id}/pricing/reject` | Owner: pricing.approve | 200 | reason → clear pending proposal with audit |

### 09. [Checkout](09-checkout.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/checkout/quote` | Public, rate limited | 200 | Items with offer_id and quantity, fulfilment choice → grouped quote, totals, minimum deposit, expiry |
| POST | `/checkout/orders` | Public, rate limited | 201 | Selected groups, customer name/phone/email, accepted quote, idempotency key → order references and payment requirements |

### 10. [Orders](10-orders.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/orders/track` | Public, rate limited | 200 | reference, phone_number → safe order detail, balances and status |
| GET | `/admin/orders` | Staff: orders.read | 200 | Search, status, batch, pagination → operational list |
| GET | `/admin/orders/{id}` | Staff: orders.read | 200 | Order and items, permitted payment summaries |
| PATCH | `/admin/orders/{id}/notes` | Staff: orders.update | 200 | internal_note → updated note |
| PATCH | `/admin/orders/{id}/fulfilment` | Staff: orders.update | 200 | fulfilment_method → allowed pickup/delivery change |
| POST | `/admin/orders/{id}/ready` | Staff: orders.fulfil | 200 | Confirm complete goods ready |
| POST | `/admin/orders/{id}/complete` | Staff: orders.fulfil | 200 | Confirm pickup/delivery after full payment |
| POST | `/admin/orders/bulk-status` | Staff: orders.fulfil | 200 | order IDs, target status, versions → per-order results |
| POST | `/admin/orders/{id}/cancel` | Staff for unpaid; owner for paid | 200 | reason, expected version → cancellation and applicable refund workflow |
| POST | `/admin/orders` | Staff: orders.create | 201 | Same validated checkout contract for assisted order; no manual payment entry |

### 11. [Payments](11-payments.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/payments/initialize` | Guest order proof, rate limited | 201 | reference, phone_number, amount, idempotency key → payment reference and provider checkout URL |
| POST | `/payments/verify` | Guest order proof, rate limited | 200 | order reference, phone, payment reference → safe verified status and balance |
| GET | `/admin/payments` | Staff: payments.read | 200 | Filters → permitted payment status records |
| GET | `/admin/payments/{id}` | Staff: payments.read | 200 | Payment status; reconciliation details owner-only |
| POST | `/admin/payments/{id}/verify` | Staff: payments.verify | 200 | Trigger server-side verification |
| POST | `/admin/payments/{id}/reconcile` | Owner: payments.reconcile | 200 | Verified outcome resolution, reason → audit; never invent provider receipt |

### 12. [Refunds](12-refunds.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/refunds` | Staff: refunds.read | 200 | Operational refund status list; protected details redacted |
| GET | `/admin/refunds/{id}` | Staff: refunds.read | 200 | Request and transaction status |
| POST | `/admin/orders/{id}/refunds` | Staff: refunds.request | 201 | refund_type, reason → server-calculated request |
| POST | `/admin/refunds/{id}/approve` | Owner: refunds.approve | 200 | Expected version/amount → approved funds reservation |
| POST | `/admin/refunds/{id}/reject` | Owner: refunds.approve | 200 | reason → reject request |
| POST | `/admin/refunds/{id}/process` | Owner: refunds.process | 202 | Queue approved refund execution |
| POST | `/admin/refund-transactions/{id}/verify` | Owner: refunds.process | 200 | Reconcile provider outcome |
| POST | `/admin/refund-transactions/{id}/retry` | Owner: refunds.process | 202 | Retry confirmed failed amount only |

### 13. [MOQ rollovers](13-rollovers.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/rollovers` | Staff: rollovers.read | 200 | Filter by source order, destination campaign, status |
| GET | `/admin/rollovers/{id}` | Staff: rollovers.read | 200 | Proposal and permitted allocation details |
| POST | `/admin/orders/{id}/rollovers` | Owner: rollovers.propose | 201 | destination_campaign_id, applicable offer mapping, expiry → proposal with old/new terms |
| POST | `/rollovers/lookup` | Guest order proof, rate limited | 200 | Source reference and phone → safe pending proposal |
| POST | `/rollovers/{id}/accept` | Guest order proof, rate limited | 200 | Source reference, phone, accepted proposal fingerprint → recorded consent |
| POST | `/rollovers/{id}/decline` | Guest order proof, rate limited | 200 | Source reference and phone → decline proposal |
| POST | `/admin/rollovers/{id}/complete` | Owner: rollovers.complete | 200 | Finalize accepted proposal and create destination order |
| POST | `/admin/rollovers/{id}/cancel` | Owner: rollovers.propose | 200 | reason → cancel incomplete proposal |

### 14. [Notifications](14-notifications.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/notifications` | Staff: notifications.read | 200 | Order, event, status, pagination filters → records |
| GET | `/admin/notifications/{id}` | Staff: notifications.read | 200 | Message metadata, language, status, timestamps and sanitized errors |
| POST | `/admin/notifications/{id}/retry` | Staff: notifications.retry | 202 | Requeue a confirmed safely retryable failure |
| POST | `/admin/notifications/{id}/reconcile` | Owner: notifications.reconcile | 200 | Resolve uncertain provider outcome using evidence |

### 15. [Dashboard and reporting](15-dashboard.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/dashboard/overview` | Staff: dashboard.read | 200 | Date/batch filters → counts, pending work, ready orders, stock alerts |
| GET | `/admin/reports/orders` | Staff: reports.orders.read | 200 | Date, status, batch filters → order aggregates |
| GET | `/admin/reports/procurement` | Staff: reports.procurement.read | 200 | Batch filters → operational quantities and status |
| GET | `/admin/reports/financial` | Owner: financial_reports.read | 200 | Date filters → cash collected, refunds, order value, balances, estimated profitability |
| GET | `/admin/reports/orders/export` | Staff: reports.orders.read | 200 | Filtered safe CSV export |
| GET | `/admin/reports/financial/export` | Owner: financial_reports.read | 200 | Filtered financial CSV export |

### 16. [Business settings](16-settings.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/settings/checkout` | Public | 200 | Safe policy summary: deposit, refund conditions and available fulfilment methods |
| GET | `/admin/settings` | Owner: settings.read | 200 | Complete business settings |
| PATCH | `/admin/settings` | Owner: settings.update | 200 | Allowed price mode, markup, buffer, FX refresh/max age, refund/deposit, quote validity |

### 17. [Audit](17-audit.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| GET | `/admin/audit-logs` | Owner: audit_logs.read | 200 | actor, action, entity_type, entity_id, date, request_id, pagination → sanitized records |
| GET | `/admin/audit-logs/{id}` | Owner: audit_logs.read | 200 | Single audit record |

### 18. [Webhooks](18-webhooks.md)

| Method | Path | Access / permission | Success | Responsibility |
|---|---|---|---|---|
| POST | `/webhooks/paystack` | Provider signature | 200 | Signed payment/refund event → verify and process or durably accept |
| GET | `/webhooks/whatsapp` | Provider verification challenge | 200 | Validate configured verification token and return challenge |
| POST | `/webhooks/whatsapp` | Provider signature | 200 | Signed delivery/read event → update notification state |

## Internal processes (not public endpoints)

Scheduled FX refresh, batch deadline finalization, quote expiry/reconciliation, stock reservation release, payment verification sweeps, refund execution/reconciliation, rollover expiry and notification dispatch/recovery. Use durable database state; avoid introducing a separate broker until necessary. All use the same domain services as administrative endpoints.

## Open decisions and implementation blockers

- Rollover uses V0.3 replacement orders and merged JSONB original payment allocations. Validate nested references transactionally; excess credit policy unresolved.
- MOQ pooling across variants, supplier shortages, business-initiated cancellation refunds and late payment at batch expiry remain unresolved. Do not guess these policies in production.
- Quote representation, payment initialization idempotency storage, stock receipt semantics, publication readiness for draft offers, bulk update behavior, staff password onboarding and owner recovery need final contracts.
- Provider capabilities/signatures/refund behavior, WhatsApp eligibility and templates require verification and integration tests. Inbound messaging is deferred.
- M3 through M8 permissions were approved for their respective module scopes. Permissions in modules 16–17 remain proposed.
- M4 adds durable checkout and public rate-limit records; M5 adds payment initialization and webhook inbox records. Database V0.3 is not a migration.

## Review and testing

For each endpoint test success, invalid input, unauthorized access, forbidden roles, missing resources, state conflicts and retry safety. Test concurrent last-stock checkout, multiple instalments, duplicate/late provider events, approval-mode FX, independent MOQ failure, chained rollovers and refunds, notification failure and session revocation. Contract details should be converted to OpenAPI and integration tests after review.
