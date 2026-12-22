# 05. Purchase offers API

Version 0.1 · 2026-12-11 · Reviewed in conversation; consolidated

[Master API reference](README.md)

## Purpose

Manage purchasable commercial options separately from protected price changes.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/variants/{id}/offers` | Public | 200 | Available customer-safe offers |
| GET | `/admin/offers` | Staff: offers.read | 200 | Optional product_id, variant_id, purchase_type and is_active filters with limit and offset |
| GET | `/admin/offers/{id}` | Staff: offers.read | 200 | Offer details; financial fields owner-only |
| POST | `/admin/offers` | Staff: offers.create | 201 | variant_id, purchase_type, batch_id, moq_campaign_id, min_order_quantity → inactive offer |
| PATCH | `/admin/offers/{id}` | Staff: offers.update | 200 | Allowed non-pricing fields |
| PATCH | `/admin/offers/{id}/status` | Staff: offers.activate or offers.deactivate | 200 | is_active → updated offer |

## Business rules

- In-stock offers have no batch or campaign; regular preorders require batch; MOQ requires matching batch and campaign.
- Inactive variants and expired batches are not purchasable; activation requires valid published prices.
- Protect identity/batch/type fields on historically referenced offers; create new offer for incompatible changes.
- Pricing and shipping changes use owner-only Pricing API.

## Illustrative journey

```mermaid
flowchart TD
A[POST /admin/offers] --> B[Validate variant and batch conditions]
B --> C[Create inactive offer]
C --> D[Owner configures price]
D --> E[PATCH offer status]
E --> F{Valid and active?}
F -->|Yes| G[GET /variants/id/offers]
F -->|No| H[Reject activation]
G --> I[Checkout revalidates]
```

## Database dependencies

purchase_offers, product_variants, procurement_batches, moq_campaigns, audit_logs

## Design notes / acceptance checks

Draft price initialization must be aligned with non-null selling_price; proposed placeholder zero must never be treated as a configured price.
