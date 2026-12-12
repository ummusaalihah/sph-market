# 04. Catalogue API

Version 0.1 · 2026-12-11 · Reviewed in conversation; consolidated

[Master API reference](README.md)

## Purpose

Expose published products and manage categories, variants and images.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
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

## Business rules

- Draft by default; publishing requires active variant and valid offer.
- Unique slugs/SKUs and normalized variant attributes; default variant for products without options.
- Archive referenced products/variants; protect historical snapshots.
- Workers cannot update costs or stock using catalogue fields; public output excludes internal data.

## Illustrative journey

```mermaid
flowchart TD
A[POST /admin/categories] --> B[POST /admin/products]
B --> C[POST product variants]
C --> D[POST product images]
C --> E[Create and price purchase offer]
D --> F[PATCH product status]
E --> F
F --> G{Valid for publication?}
G -->|Yes| H[GET /products and product detail]
G -->|No| I[Reject publication]
```

## Database dependencies

categories, products, product_variants, product_images, purchase_offers, audit_logs

## Design notes / acceptance checks

External image storage failure needs cleanup/reconciliation; file size and MIME limits to be defined.
