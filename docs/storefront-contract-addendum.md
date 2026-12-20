# Customer storefront contract addendum

The existing public endpoints remain at `/api/v1`. This addendum records customer storefront extensions to the approved catalogue and tracking contracts. The guest routes below reuse existing checkout, verification and tracking services. Existing routes remain available.

## `GET /products`

The existing `search`, `category`, `limit`, and `offset` parameters remain available. The following optional parameters are supported:

| Parameter | Values | Meaning |
|---|---|---|
| `purchase_type` | `in_stock`, `preorder`, `moq` | Include products with an eligible offer of this type. |
| `availability` | `available`, `unavailable` | Include products with or without an eligible offer after applying `purchase_type`. |
| `min_price`, `max_price` | Nonnegative NGN decimal, up to two places | Inclusive range applied to each matching eligible offer before choosing the lowest price. Shipping is excluded. |
| `qualification_mode` | `pooled`, `single_buyer` | Restrict matching offers to the corresponding MOQ campaign mode. |
| `sort` | `newest`, `price_asc`, `price_desc` | Newest uses product creation time. Price sort uses the same lowest eligible price. Product ID breaks ties. |

An eligible offer must be active, have a positive selling price and an active variant. Stock must meet the offer minimum. Preorder and MOQ offers require an open, unexpired batch; MOQ also requires an open matching campaign. The response shape remains `{items, total, limit, offset}`. Filtering and pagination happen in PostgreSQL. Checkout still performs authoritative validation and may reject an offer that changed after catalogue retrieval.

## `POST /orders/track`

Successful order reference and normalized phone verification still precedes any private response. The response now calculates `paid_amount` from accepted payment credit, successful refunds, and completed rollover allocations using the existing payment service. `outstanding_balance` is the order total minus that accepted credit. The new `rollover_available` boolean indicates a pending, unexpired proposal for this verified order; proposal details and consent remain behind the existing `/rollovers/lookup` flow. A payment reference is not required for tracking. Incorrect proof retains the existing generic not-found result.

## `GET /products/{slug}`

Each eligible offer in the existing product detail response also includes nullable `closes_at`, `estimated_arrival_at`, `shipping_method`, `moq_min_quantity`, and `moq_qualification_mode`. The quantity limit is returned as `max_order_quantity`, capped at 10,000. For campaigns, `progress.threshold_met` uses the M6 verified deadline rules. Only pooled campaigns include `qualified_quantity`. Individual campaigns never expose a buyer’s quantity. The response does not expose supplier prices or costs. The customer still selects a variant and purchase option; checkout validates availability and quantity again.

## `POST /payments/mock/outcome` (development only)

This endpoint is available only when `APP_ENV=development`, `PAYMENT_PROVIDER=mock`, a persistent mock provider is active, and the request reaches FastAPI from loopback. It accepts the existing guest order reference, phone number and payment reference plus `outcome` (`successful`, `failed`, or `pending`). The payment must be a pending mock attempt belonging to the verified order. A successful choice installs simulated provider evidence for the payment's initialized amount; it does **not** itself apply payment credit. The browser must call the existing `/payments/verify` endpoint for authoritative application and balance. The route returns 404 outside the development gate. No real provider is contacted.

## Rollover consent financial snapshot

New proposals include `financial_snapshot` in the existing guest lookup response and in the proposal fingerprint. It contains the original and replacement order values, eligible transferable payment, outstanding balance after transfer, refundable excess, NGN currency, a pricing revision fingerprint based on the source order financial version and destination offer price revisions, and proposal expiry. Acceptance requires the exact proposal fingerprint and rechecks current purchase and financial terms. Completion rechecks them again under the existing order and offer locks. If the values change, a new proposal is required. Older proposals without a snapshot cannot be accepted under this contract; staff must cancel and re-propose them. The customer interface requires explicit consent after displaying the values.

Guest lookup also rechecks a pending proposal before returning its financial snapshot. If payment credit, destination pricing, or availability has changed, it returns the standard conflict response instead of displaying stale terms.

## Guest checkout and recovery

Run `uv run alembic upgrade head` from the backend before serving this version. Revision `efa230af15cb` follows `daa323c83735`. It adds nullable order device digest and messaging choice, a digest index, and nullable payment balance-at-issue and provider fee. Existing orders require individual proof. Old payments without an issuance snapshot show that it is unavailable. Downgrade removes the new facts and links. Preserve backups before rollback.

All routes below are POST under `/api/v1/guest`. Use JSON, the exact trusted browser Origin and `X-SPH-Guest: 1`. Successful responses are private, no-store and noindex. Forward cookies and Origin through the same-origin rewrite. Do not log request bodies, query strings on the callback, cookies or provider checkout URLs. The session cookie uses HttpOnly, SameSite=Lax, path `/api/v1/guest`, Secure in production, no persistent Max-Age, and a signed 24-hour expiry. Use a random JWT_SECRET of at least 32 bytes. A dedicated audience binds the random device ID. Only its digest is associated with orders. The chosen 24-hour lifetime is a maximum, subject to browser session expiry.

| Path | Input and effect |
|---|---|
| `/session` | Empty object. Issue or reuse the session before creating orders. |
| `/checkout` | Same body and result as `/checkout/orders`. Link only newly created orders in the transaction. Include the device in the replay fingerprint. Quote groups include nullable `closes_at`. Created orders return `group_key` so their amounts can be matched regardless of response order. |
| `/recover` | Send the original opaque checkout `key`. Serialize with creation. Return `created` and the selected offer IDs only to the creating device. |
| `/orders` | Optional `tab` of all, awaiting, processing, completed or closed and `offset`. Returns total and up to six device summaries, newest first. |
| `/forget` | Empty object. Remove device associations and clear the browser cookie. No order, receipt or audit record is deleted. |
| `/track` | Send `order_reference` with device cookie or matching `phone_number`. Manual proof never links history. |
| `/pay` | Supply the same proof plus decimal-string `amount` and `idempotency_key`. For combined payments send the device cookie and `allocations` with 2–100 unique `order_reference` and decimal-string `amount` pairs. Include the top-level order in that list. All orders must belong to the same customer on this device and the shares must sum to the requested amount. Reuse payment limits and initialization. A pending or uncertain attempt must be reconciled before a replacement. |
| `/verify` | Send `payment_reference` with the linked device or both manual proof fields. Verify against the recorded provider. The callback reference alone gives no access. A linked device also receives the per-order requested and credited amounts for a combined checkout. |
| `/receipt` | Same proof as verification. A verified applied payment returns a private PDF. No public object storage. |
| `/mock` | Same proof plus successful, pending or failed `outcome`. Existing development, loopback and mock-provider restrictions apply. |

The device history and track/verify responses contain order snapshots, timestamped milestones, optional current public thumbnails, a payment deadline for pending orders, and a list of attempts. Each attempt separates requested amount, review status, applied credit, verified paid amount for receipts, stable receipt ID, issue time, historical balance and any resumable checkout. Browser redirects allow only the exact HTTPS Paystack checkout origin in production. The normal return checks at most four times automatically. The existing signed inbox and payment reconciliation worker continue independently. Use `uv run python -m app.worker` with the same provider and database settings. No cross-device history or OTP provider has been approved.

Cash is the sum of applied payments. Net credit adds incoming completed transfers and subtracts outgoing completed transfers and successful refund allocations. Outstanding is the order total less net credit. Collectible excludes closed and expired obligations. Pending and held transactions block new payment actions. A completed rollover is never new cash. Current adjustments are separate from historical installment facts. Receipts require DejaVu Sans in the Debian or Arch system font path. Use the protected HTML receipt from My Orders or manual tracking and POST to download.

## SF-038 release check

The local HTTP transport simulation asserts a 420000-kobo NGN request without fee overrides. A simulated success of 436549 kobo records ₦4,365.49 received, zero applied and an amount mismatch. It leaves the ₦4,200.00 reservation pending review. A separate local mock checkout for the exact amount credited ₦4,200 once. No provider payload was obtained from the reported transaction. The ₦165.49 difference is unresolved. Do not enable a tolerance or infer a fee from subtraction.

Follow [Paystack verification](https://paystack.com/docs/payments/verify-payments/) and [transaction fee settings](https://support.paystack.com/en/articles/2130306). Before release, obtain the TEST dashboard setting for passing fees to customers, the redacted initialization amount, currency and fee overrides, and the matching verification data including status, reference, ID, domain, amount, currency, requested_amount if present, fees, fees_split if present, channel and paid_at. Correlate consistently anonymized IDs with the webhook event, reconciliation reason, actual receipt, credit, and settlement statement. Remove customer data, authorization details, tokens, signatures and keys. A reported provider fee is informational. Who bears it must be independently established. The storefront warns customers to stop on a different final charge.

## Transactional WhatsApp

Keep `WHATSAPP_AMOUNT_TEMPLATES=[]` unless the owner confirms that the corresponding approved templates use the following body slots and a fixed HTTPS action to the proof-protected `/orders/track` page. Configure each approved event in `WHATSAPP_TEMPLATES` using the existing matching template name and language. With opt-in, order_received uses order reference, minimum due, total. payment_confirmed and balance_payment_confirmed use order reference, credited amount, remaining balance. Amounts are NGN decimal strings recorded at the event. A positive remaining balance indicates a partial payment. The action must contain no private URL parameters. Older reference-only templates remain the default. Incompatible queued payloads are held for review.

Queue creation and every applied payment within their own transactions. The durable worker requires customer consent, a matching recipient, order permission, credentials and a configured template. An anonymous checkout cannot undo a stored opt-out. The mock provider checks parameter delivery locally. No live Meta sends, reminder events or marketing were added. An approved template with a tracking button, provider credentials and delivery confirmation are outstanding deployment checks.

See the [follow-up release notes](storefront-followup.md) for policy acceptance, verified WhatsApp subscriptions, document headers, replay protection and canonical private receipt storage.
