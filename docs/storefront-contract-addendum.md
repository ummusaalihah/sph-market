# Customer storefront contract addendum

The existing public endpoints remain at `/api/v1`. This addendum records customer storefront extensions to the approved catalogue and tracking contracts. Checkout, payment verification, and rollover consent still use their existing endpoints and server-side checks.

## `GET /products`

The existing `search`, `category`, `limit`, and `offset` parameters remain available. The following optional parameters are supported:

| Parameter | Values | Meaning |
|---|---|---|
| `purchase_type` | `in_stock`, `preorder`, `moq` | Include products with an eligible offer of this type. |
| `availability` | `available`, `unavailable` | Include products with or without an eligible offer after applying `purchase_type`. |
| `min_price`, `max_price` | Nonnegative NGN decimal, up to two places | Inclusive range on the product's lowest eligible selling price. Shipping is excluded. |
| `sort` | `newest`, `price_asc`, `price_desc` | Newest uses product creation time. Price sort uses the same lowest eligible price. Product ID breaks ties. |

An eligible offer must be active, have a positive selling price and an active variant. Stock offers require positive available stock. Preorder and MOQ offers require an open, unexpired batch; MOQ also requires an open matching campaign. The response shape remains `{items, total, limit, offset}`. Filtering and pagination happen in PostgreSQL. Checkout still performs authoritative validation and may reject an offer that changed after catalogue retrieval.

## `POST /orders/track`

Successful order reference and normalized phone verification still precedes any private response. The response now calculates `paid_amount` from accepted payment credit, successful refunds, and completed rollover allocations using the existing payment service. `outstanding_balance` is the order total minus that accepted credit. The new `rollover_available` boolean indicates a pending, unexpired proposal for this verified order; proposal details and consent remain behind the existing `/rollovers/lookup` flow. A payment reference is not required for tracking. Incorrect proof retains the existing generic not-found result.

## `GET /products/{slug}`

Each eligible offer in the existing product detail response also includes nullable `closes_at`, `estimated_arrival_at`, `shipping_method`, `moq_min_quantity`, and `moq_qualification_mode`. These fields come from its active procurement batch and campaign. The response does not expose supplier prices or costs. The customer still selects a variant and purchase option; checkout validates availability and quantity again.

## `POST /payments/mock/outcome` (development only)

This endpoint is available only when `APP_ENV=development`, `PAYMENT_PROVIDER=mock`, a persistent mock provider is active, and the request reaches FastAPI from loopback. It accepts the existing guest order reference, phone number and payment reference plus `outcome` (`successful`, `failed`, or `pending`). The payment must be a pending mock attempt belonging to the verified order. A successful choice installs simulated provider evidence for the payment's initialized amount; it does **not** itself apply payment credit. The browser must call the existing `/payments/verify` endpoint for authoritative application and balance. The route returns 404 outside the development gate. No real provider is contacted.

## Rollover consent financial snapshot

New proposals include `financial_snapshot` in the existing guest lookup response and in the proposal fingerprint. It contains the original and replacement order values, eligible transferable payment, outstanding balance after transfer, refundable excess, NGN currency, a pricing revision fingerprint based on the source order financial version and destination offer price revisions, and proposal expiry. Acceptance requires the exact proposal fingerprint and rechecks current purchase and financial terms. Completion rechecks them again under the existing order and offer locks. If the values change, a new proposal is required. Older proposals without a snapshot cannot be accepted under this contract; staff must cancel and re-propose them. The customer interface requires explicit consent after displaying the values.

Guest lookup also rechecks a pending proposal before returning its financial snapshot. If payment credit, destination pricing, or availability has changed, it returns the standard conflict response instead of displaying stale terms.
