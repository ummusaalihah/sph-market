# Database design

Version 0.3 | 2026-12-11 | Proposed logical schema

## 1. Technology

- PostgreSQL
- SQLAlchemy 2.0
- Alembic

## 2. Database conventions

- UUID primary keys unless otherwise specified.
- Plural snake_case table names.
- Snake_case column names.
- UTC timestamps using TIMESTAMPTZ.
- NUMERIC(14,2) for monetary amounts.
- NUMERIC(20,8) for exchange rates.
- NUMERIC(7,2) for percentages.
- Decimal arithmetic for financial calculations.
- Controlled enum or check constraint values.
- Explicit foreign key relationships.
- Index foreign keys used for lookups.
- All columns are required unless explicitly marked nullable.
- PK = primary key.
- FK = foreign key.
- UQ = unique constraint.
- Financial and historical records must not be permanently deleted.
- Critical database operations must be atomic.
- Significant state transitions must be audited.
- External provider operations require verification and reconciliation.

---

## 3. Identity and access

### 1. users

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| full_name | VARCHAR(150) | Required |
| username | VARCHAR(50) | Case-insensitive UQ |
| email | VARCHAR(254) | Case-insensitive UQ |
| password_hash | TEXT | Never exposed |
| role_id | UUID | FK roles |
| is_active | BOOLEAN | Default true |
| token_version | INTEGER | Default 1, greater than zero |
| last_login_at | TIMESTAMPTZ | Nullable |
| password_changed_at | TIMESTAMPTZ | Required |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

### 2. roles

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| name | VARCHAR(50) | UQ |
| description | TEXT | Nullable |
| is_system_role | BOOLEAN | Default false |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

### 3. permissions

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| code | VARCHAR(100) | UQ |
| description | TEXT | Nullable |

### 4. role_permissions

| Column | Type | Constraint |
|---|---|---|
| role_id | UUID | FK roles, composite PK |
| permission_id | UUID | FK permissions, composite PK |

### 5. refresh_tokens

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK users |
| token_hash | VARCHAR(64) | UQ, never exposed |
| session_id | UUID | Stable session identifier |
| replaced_by_id | UUID | FK refresh_tokens, nullable, UQ |
| user_agent | TEXT | Nullable |
| ip_address | INET | Nullable |
| expires_at | TIMESTAMPTZ | Required |
| revoked_at | TIMESTAMPTZ | Nullable |
| revocation_reason | VARCHAR(100) | Nullable |
| created_at | TIMESTAMPTZ | Required |

#### Session constraints

- Store SHA-256 hashes of high-entropy random refresh tokens, never raw tokens.
- Index user_id, session_id and expires_at; at most one unrevoked token per session (partial unique index).
- Each login creates a new session; rotation retains session_id and links the previous token to its replacement.
- Rotation and revocation are atomic; lock the user/session consistently to serialize rotation and account-wide revocation.
- Expired or revoked tokens cannot refresh; reuse of a rotated token revokes its session.
- Access tokens include user ID, session ID and token_version; protected requests check active user, matching version and active session.
- Logout revokes the current session; logout-all, password changes/resets and deactivation revoke all sessions and increment token_version.
- Retain rotated token hashes for reuse detection for at least the relevant session lifetime; cleanup policy remains to be finalized.
- IP and user agent are optional metadata, not authentication factors; restrict access and retention.

#### Identity and access constraints

- Seed owner and worker roles.
- Protect the single owner account.
- Support the owner and approximately 3–5 workers.
- Each staff member has an individual account.
- No public staff registration.
- Custom role management UI is deferred.
- Deactivated staff accounts retain historical records.
- Password changes and deactivation invalidate applicable sessions.
- Authorization is permission-based.

---

## 4. Customers

### 6. customers

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| user_id | UUID | FK users, UQ, nullable; future link |
| full_name | VARCHAR(150) | Required |
| phone_number | VARCHAR(16) | UQ, normalized E.164 |
| email | VARCHAR(254) | Required |
| phone_verified_at | TIMESTAMPTZ | Nullable |
| whatsapp_consent_at | TIMESTAMPTZ | Nullable; explicit messaging consent, clear on withdrawal |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Customer constraints

- Phone numbers are unique and normalized.
- Email addresses do not need to be unique.
- Customer records are independent of authentication accounts.
- Customer UUIDs remain stable.
- Unverified checkout must not overwrite existing customer profiles.
- Orders preserve submitted customer contact snapshots.
- Future customer account linking requires identity verification.

---

## 5. Catalogue

### 7. categories

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| name | VARCHAR(100) | UQ |
| slug | VARCHAR(120) | UQ |
| description | TEXT | Nullable |
| is_active | BOOLEAN | Default true |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

### 8. products

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| category_id | UUID | FK categories, nullable |
| name | VARCHAR(200) | Required |
| slug | VARCHAR(250) | UQ |
| description | TEXT | Nullable |
| is_active | BOOLEAN | Default false |
| created_by | UUID | FK users |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Constraints

- Index category_id.
- Published products require an active valid variant and offer.
- Referenced products must be archived rather than deleted.

### 9. product_variants

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| product_id | UUID | FK products |
| sku | VARCHAR(100) | UQ |
| name | VARCHAR(200) | Required |
| attributes | JSONB | Default {} |
| stock_quantity | INTEGER | Default 0, non-negative |
| is_active | BOOLEAN | Default true |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Constraints

- Index product_id.
- Unique normalized attribute combination per product.
- Products without selectable attributes use a default variant.
- stock_quantity represents available-to-sell inventory.
- Inventory cannot become negative.
- Purchasing conditions belong to purchase_offers.
- Incoming inventory is tracked separately.

### 10. product_images

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| product_id | UUID | FK products |
| variant_id | UUID | FK product_variants, nullable |
| image_url | TEXT | Required |
| storage_key | TEXT | Required |
| alt_text | VARCHAR(255) | Nullable |
| sort_order | INTEGER | Default 0, non-negative |
| created_at | TIMESTAMPTZ | Required |

#### Constraints

- Index product_id and variant_id.
- Variant-specific images must belong to the associated product.
- Image files are stored externally.

### 11. purchase_offers

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| variant_id | UUID | FK product_variants |
| purchase_type | ENUM | in_stock, preorder, moq |
| batch_id | UUID | FK procurement_batches, nullable |
| moq_campaign_id | UUID | FK moq_campaigns, nullable |
| selling_price | NUMERIC(14,2) | Non-negative |
| pricing_mode | ENUM | fixed, dynamic |
| supplier_price | NUMERIC(14,2) | Nullable, non-negative |
| supplier_currency | CHAR(3) | Nullable |
| estimated_expenses | NUMERIC(14,2) | Default 0, non-negative |
| markup_percentage | NUMERIC(7,2) | Nullable, non-negative |
| shipping_fee | NUMERIC(14,2) | Default 0, non-negative |
| exchange_rate_id | UUID | FK exchange_rates, nullable |
| pending_price | NUMERIC(14,2) | Nullable, non-negative |
| pending_exchange_rate_id | UUID | FK exchange_rates, nullable |
| pending_pricing_snapshot | JSONB | Nullable |
| min_order_quantity | INTEGER | Default 1, greater than zero |
| is_active | BOOLEAN | Default false |
| price_updated_at | TIMESTAMPTZ | Required |
| created_by | UUID | FK users |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Constraints

- Index variant_id, batch_id and moq_campaign_id.
- In-stock offers must not reference a procurement batch or MOQ campaign.
- Regular preorder offers require a procurement batch.
- Regular preorder offers must not reference an MOQ campaign.
- MOQ offers require both a procurement batch and an MOQ campaign.
- MOQ campaign and offer must belong to the same batch.
- Dynamic offers require valid supplier pricing information.
- Published dynamic prices must preserve their exchange rate provenance.
- Pending calculations must not overwrite published pricing information.
- Revalidate pending calculation inputs before approval.
- Inactive variants cannot have purchasable offers.
- Closed procurement batches cannot accept new commitments.
- Closed MOQ campaigns cannot accept new commitments.
- Shipping fees are manually configured per unit.
- In-stock offers have no additional international shipping fee.
- Historical order prices must not depend on mutable offer prices.

---

## 6. Pricing and business settings

### 12. exchange_rates

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| base_currency | CHAR(3) | FK currency_settings.currency_code |
| quote_currency | CHAR(3) | Default NGN |
| rate | NUMERIC(20,8) | Greater than zero |
| source | VARCHAR(100) | Required |
| source_type | ENUM | automatic, manual |
| is_active | BOOLEAN | Default true |
| effective_at | TIMESTAMPTZ | Required |
| created_by | UUID | FK users, nullable |
| created_at | TIMESTAMPTZ | Required |

#### Constraints

- Only one active exchange rate per currency pair.
- Enforce through a partial unique index.
- Preserve historical exchange rate records.
- Exchange rate values must not be overwritten.
- Deactivation and activation must be atomic.
- Manual rates require an authorized creator.
- Automatic rates may have no user creator.
- Selling currency is NGN.

### 13. currency_settings

| Column | Type | Constraint |
|---|---|---|
| currency_code | CHAR(3) | PK |
| update_mode | ENUM | automatic, manual; default manual |
| updated_by | UUID | FK users, nullable |
| updated_at | TIMESTAMPTZ | Required |

#### Constraints

- Manual overrides switch the applicable currency to manual mode.
- Manual mode persists until explicitly changed by the owner.
- Automatic jobs must not overwrite manually managed currencies.
- Switching back to automatic mode requires a fresh validated rate.
- Currency settings and associated rate changes must be atomic.

### 14. business_settings

| Column | Type | Constraint |
|---|---|---|
| id | INTEGER | PK, check id = 1 |
| price_update_mode | ENUM | automatic, approval |
| default_markup_percentage | NUMERIC(7,2) | Non-negative |
| exchange_rate_buffer_percentage | NUMERIC(7,2) | Default 0, non-negative |
| rate_refresh_interval_minutes | INTEGER | Greater than zero |
| rate_max_age_minutes | INTEGER | Greater than zero |
| standard_refund_percentage | NUMERIC(7,2) | Default 90, between 0 and 100 |
| preorder_deposit_percentage | NUMERIC(7,2) | Default 50, between 50 and 100 |
| quote_validity_minutes | INTEGER | Greater than zero |
| updated_by | UUID | FK users |
| updated_at | TIMESTAMPTZ | Required |

#### Constraints

- Seed and retain the singleton record; only authorized owner operations may modify protected settings.
- Exchange rate mode is managed through currency_settings; price publication mode is independent.
- Automatically managed stale rates block affected new checkouts.
- Manual rates remain applicable until changed; old manual rates generate administrative warnings.
- In-stock purchases require full payment; failed MOQ campaigns qualify for a full refund.
- Accepted orders snapshot applicable deposit and refund percentages; configuration changes do not retroactively change accepted orders.
- Audit configuration changes. Audit entity identifiers must support the integer singleton key as well as UUIDs.

---

## 7. Procurement

### 15. procurement_batches

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| reference | VARCHAR(50) | UQ |
| name | VARCHAR(150) | Required |
| description | TEXT | Nullable |
| shipping_method | ENUM | air, sea |
| status | ENUM | Default draft |
| opens_at | TIMESTAMPTZ | Nullable |
| closes_at | TIMESTAMPTZ | Required |
| estimated_arrival_at | TIMESTAMPTZ | Nullable |
| closed_at | TIMESTAMPTZ | Nullable |
| procured_at | TIMESTAMPTZ | Nullable |
| shipped_at | TIMESTAMPTZ | Nullable |
| arrived_at | TIMESTAMPTZ | Nullable |
| cancelled_at | TIMESTAMPTZ | Nullable |
| cancellation_reason | TEXT | Nullable |
| cancellation_initiator | VARCHAR(20) | Nullable; customer or business for M7 cancellations |
| internal_note | TEXT | Nullable |
| created_by | UUID | FK users |
| version | INTEGER | Default 1, greater than zero |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Procurement batch statuses

- draft
- open
- closed
- procured
- in_transit
- arrived
- cancelled

#### Constraints

- Each batch has one assigned international shipping method.
- Batch expiration is determined by closes_at; there is no maximum quantity.
- Closing time must be later than opening time.
- Only open batches accept new purchasing commitments.
- Expiration and closure must be transactional; reject new commitments after closes_at even if the status update is delayed.
- Batch closure and procurement completion are separate operations.
- MOQ qualification does not automatically close the batch.
- Batch status changes must be audited.
- Procurement transitions must prevent duplicate purchasing commitments.
- Batch arrival must not automatically mark associated orders fully paid.

### 16. moq_campaigns

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| batch_id | UUID | FK procurement_batches |
| name | VARCHAR(150) | Required |
| description | TEXT | Nullable |
| terms | TEXT | Nullable |
| min_quantity | INTEGER | Greater than zero |
| status | ENUM | Default draft |
| closed_at | TIMESTAMPTZ | Nullable |
| finalized_quantity | INTEGER | Nullable, non-negative |
| created_by | UUID | FK users |
| version | INTEGER | Default 1 |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### MOQ campaign statuses

- draft
- open
- successful
- unsuccessful
- cancelled

#### Constraints

- Index batch_id and status.
- Each campaign belongs to one procurement batch and inherits its opening and expiration times; campaign status still controls participation.
- Campaign offers must belong to the same batch.
- Minimum quantity is not a maximum capacity.
- Eligible quantity is derived from qualifying customer orders.
- Only orders satisfying their initial payment requirement count.
- Cancelled and ineligible commitments must not count.
- Partially and fully paid qualifying orders receive equal treatment.
- Reaching the MOQ target does not close the campaign.
- Campaign qualification may change while the campaign is open.
- Final qualification is evaluated transactionally at closure.
- Campaign closure must not occur after its parent batch is closed
  without resolving the campaign in the same operation.
- finalized_quantity records the eligible quantity at closure.
- Failed campaigns offer customers a full refund or rollover.
- Failure of one campaign must not invalidate unrelated campaigns.

---

## 8. Incoming inventory

### 17. incoming_stock

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| variant_id | UUID | FK product_variants |
| batch_id | UUID | FK procurement_batches |
| expected_quantity | INTEGER | Greater than zero |
| received_quantity | INTEGER | Default 0, non-negative |
| status | ENUM | Default expected |
| received_at | TIMESTAMPTZ | Nullable |
| created_by | UUID | FK users |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Incoming stock statuses

- expected
- partially_received
- received
- cancelled

#### Constraints

- Index variant_id and batch_id.
- Unique variant_id and batch_id combination.
- Incoming stock represents additional unallocated inventory.
- Customer-allocated preorder quantities are excluded.
- Incoming quantities do not increase available stock before receipt.
- Expected availability inherits the batch arrival estimate.
- Confirmed receipt and inventory increase must be atomic: lock the record and apply only the increase in cumulative received_quantity.
- Repeated receipt operations must not increase inventory twice.
- Received quantity differences must be explicitly recorded and audited.

---

## 9. Orders

### 18. orders

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| reference | VARCHAR(32) | UQ, unpredictable |
| customer_id | UUID | FK customers |
| batch_id | UUID | FK procurement_batches, nullable |
| moq_campaign_id | UUID | FK moq_campaigns, nullable |
| purchase_type | ENUM | in_stock, preorder, moq |
| source | ENUM | web, whatsapp, manual |
| status | ENUM | Default pending |
| fulfilment_method | ENUM | pickup, delivery |
| currency | CHAR(3) | Default NGN |
| subtotal | NUMERIC(14,2) | Non-negative |
| shipping_total | NUMERIC(14,2) | Default 0, non-negative |
| total_amount | NUMERIC(14,2) | Non-negative |
| required_deposit_percentage | NUMERIC(7,2) | Between 0 and 100 |
| refund_percentage | NUMERIC(7,2) | Between 0 and 100 |
| refund_terms_snapshot | TEXT | Nullable |
| customer_name | VARCHAR(150) | Required |
| customer_phone | VARCHAR(16) | Required |
| customer_email | VARCHAR(254) | Required |
| customer_note | TEXT | Nullable |
| internal_note | TEXT | Nullable |
| idempotency_key | VARCHAR(100) | Required |
| idempotency_scope | VARCHAR(150) | Required |
| request_fingerprint | VARCHAR(64) | Required |
| quote_expires_at | TIMESTAMPTZ | Required |
| expired_at | TIMESTAMPTZ | Nullable |
| confirmed_at | TIMESTAMPTZ | Nullable |
| completed_at | TIMESTAMPTZ | Nullable |
| cancelled_at | TIMESTAMPTZ | Nullable |
| cancellation_reason | TEXT | Nullable |
| created_by | UUID | FK users, nullable |
| version | INTEGER | Default 1 |
| financial_version | INTEGER | Default 1 |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Order statuses

- pending
- confirmed
- procured
- in_transit
- ready
- completed
- cancelled
- expired
- awaiting_moq_resolution
- rolled_over

#### Constraints

- Index customer_id, batch_id and moq_campaign_id.
- Index status and created_at.
- Unique idempotency_scope and idempotency_key combination.
- Repeated idempotency keys must match the original request fingerprint.
- References must provide at least 128 bits of random entropy.
- In-stock orders must not reference a batch or campaign.
- Regular preorders must reference exactly one batch.
- Regular preorders must not reference an MOQ campaign.
- MOQ orders must reference an applicable batch and campaign.
- Campaign and order must belong to the same batch.
- Each order contains at least one order item.
- Every item must satisfy the order's purchasing and batch conditions.
- In-stock and preorder purchases are grouped separately.
- Different procurement batches produce separate orders.
- Different MOQ campaigns produce separate orders.
- Customers select applicable order groups before creation.
- total_amount equals subtotal plus shipping_total.
- Local delivery fees are excluded from the MVP order total.
- In-stock orders require a 100% initial payment.
- Preorders require at least 50% initial payment. Derive required deposit from total_amount and snapshotted percentage; round up to the nearest kobo (proposed).
- Financial terms are locked after an accepted initial payment.
- financial_version changes only when financial terms change.
- version supports general optimistic concurrency control.
- Order completion requires available goods and full payment.
- Payment progress is derived from financial records.
- Quote expiry must safely reconcile unresolved payment attempts.
- Cancelled and expired orders cannot be automatically confirmed
  by late payments.

### 19. order_items

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| order_id | UUID | FK orders |
| variant_id | UUID | FK product_variants |
| offer_id | UUID | FK purchase_offers |
| product_name | VARCHAR(200) | Historical snapshot |
| variant_name | VARCHAR(200) | Historical snapshot |
| variant_attributes | JSONB | Historical snapshot |
| sku | VARCHAR(100) | Historical snapshot |
| quantity | INTEGER | Greater than zero |
| unit_price | NUMERIC(14,2) | Non-negative |
| unit_shipping_fee | NUMERIC(14,2) | Default 0, non-negative |
| exchange_rate_id | UUID | FK exchange_rates, nullable |
| estimated_unit_cost | NUMERIC(14,2) | Nullable, non-negative |
| reservation_status | ENUM | Default not_required |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Reservation statuses

- not_required
- reserved
- committed
- released

#### Constraints

- Index order_id, variant_id and offer_id.
- Unique order_id and offer_id combination.
- Offer and variant must reference the same product variant.
- Reservation applies to the entire item quantity or none; no partial reservation.
- In-stock orders reserve applicable physical quantities.
- Preorder items do not reserve available physical stock.
- Stock is deducted once when reserved.
- Successful full payment commits reservations without another deduction.
- Released reservations restore stock exactly once.
- Reservation operations must be atomic.
- Paid cancellations require explicit inventory disposition.
- Historical item prices and attributes must not be overwritten.
- No customer-facing item-level fulfilment status.

---

## 10. Payments

### 20. payments

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| order_id | UUID | FK orders |
| reference | VARCHAR(100) | UQ |
| provider | VARCHAR(50) | Default paystack |
| provider_transaction_id | VARCHAR(100) | UQ, nullable |
| amount | NUMERIC(14,2) | Expected amount, greater than zero |
| currency | CHAR(3) | Default NGN |
| actual_received_amount | NUMERIC(14,2) | Nullable, non-negative |
| actual_received_currency | CHAR(3) | Nullable |
| applied_amount | NUMERIC(14,2) | Default 0, non-negative |
| applied_at | TIMESTAMPTZ | Nullable |
| requires_review | BOOLEAN | Default false |
| reconciliation_reason | TEXT | Nullable |
| financial_version | INTEGER | Required |
| checkout_email | VARCHAR(254) | Required |
| status | ENUM | Default pending |
| payment_channel | VARCHAR(50) | Nullable |
| failure_reason | TEXT | Nullable |
| paid_at | TIMESTAMPTZ | Nullable |
| verified_at | TIMESTAMPTZ | Nullable |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Payment statuses

- pending
- successful
- failed
- abandoned

#### Constraints

- Index order_id and status.
- Unique payment reference.
- Unique provider transaction ID.
- Create one record per initialized payment attempt.
- Preserve all payment attempts.
- Multiple accepted successful payments per order are permitted.
- The previous one-settlement-per-order restriction is removed.
- Only verified successful payments may have a positive applied_amount.
- Applied amounts must not exceed actual received amounts.
- Ordinary accepted payments must match expected amount and currency.
- A payment must not be applied more than once.
- Total credited payments must not exceed the payable order amount.
- Balance validation requires transactional locking of the order.
- Unexpected receipts must remain recorded and reviewable; reconciliation actor and timestamp are preserved in atomic audit records.
- Payment application and order confirmation must be atomic.
- All payment state transitions must be audited.
- Payment records must not be permanently deleted.

---

## 11. Refunds

### 21. refunds

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| order_id | UUID | FK orders |
| reference | VARCHAR(100) | UQ |
| refund_type | ENUM | cancellation, moq_failure, duplicate_payment, other |
| eligible_amount | NUMERIC(14,2) | Non-negative |
| refund_percentage | NUMERIC(7,2) | Between 0 and 100 |
| refund_amount | NUMERIC(14,2) | Greater than zero |
| policy_snapshot | JSONB | M7 calculation and accepted policy evidence |
| status | ENUM | Default pending |
| reason | TEXT | Required |
| requested_by | UUID | FK users, nullable |
| approved_by | UUID | FK users, nullable |
| approved_at | TIMESTAMPTZ | Nullable |
| rejection_reason | TEXT | Nullable |
| completed_at | TIMESTAMPTZ | Nullable |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Refund statuses

- pending
- approved
- processing
- partially_processed
- successful
- failed
- rejected

#### Constraints

- Index order_id and status.
- Refund approval is restricted to the owner.
- Refund amount cannot exceed eligible received funds.
- Standard cancellation uses the agreed refund percentage.
- Failed MOQ refunds use 100% of eligible amounts paid.
- Refund approval does not establish provider success.
- A refund request may require several provider transactions.
- Only verified successful transactions contribute to completed refunds.
- Refund totals must prevent duplicate returns.
- Owner approval and refund execution are separate operations.
- Refund history must be preserved, including rejection time in the audit log.

### 22. refund_transactions

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| refund_id | UUID | FK refunds |
| payment_id | UUID | FK payments |
| retry_of_id | UUID | Nullable, unique FK refund_transactions; confirmed failed prior attempt |
| reference | VARCHAR(100) | UQ |
| provider_refund_id | VARCHAR(100) | UQ, nullable |
| amount | NUMERIC(14,2) | Greater than zero |
| status | ENUM | Default pending |
| failure_reason | TEXT | Nullable |
| requires_review | BOOLEAN | Default false |
| processed_at | TIMESTAMPTZ | Nullable |
| verified_at | TIMESTAMPTZ | Nullable |
| next_reconcile_at | TIMESTAMPTZ | Nullable, durable worker schedule |
| lease_until | TIMESTAMPTZ | Nullable, worker claim recovery |
| reconcile_attempts | INTEGER | Non-negative |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Refund transaction statuses

- pending
- processing
- successful
- failed

#### Constraints

- Index refund_id and payment_id.
- Each provider refund references an original successful payment.
- Allocated refunds must not exceed the refundable original payment.
- Active and successful refund allocations must not collectively
  exceed the approved refund amount.
- Failed attempts are retained.
- Uncertain provider outcomes require reconciliation before retrying.
- Provider refund success must be verified.
- Refund records must not be permanently deleted.

---

## 12. MOQ rollover

### 23. order_rollovers

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| source_order_id | UUID | FK orders |
| destination_order_id | UUID | FK orders, nullable |
| destination_campaign_id | UUID | FK moq_campaigns |
| previous_total_amount | NUMERIC(14,2) | Non-negative |
| previous_terms_snapshot | JSONB | Required |
| offered_total_amount | NUMERIC(14,2) | Non-negative |
| offered_terms_snapshot | JSONB | Required |
| credit_amount | NUMERIC(14,2) | Non-negative |
| payment_allocations | JSONB | Default [], original payment IDs, amounts and allocation timestamps |
| proposal_fingerprint | CHAR(64) | Customer consent binds to offered terms |
| status | ENUM | Default pending |
| expires_at | TIMESTAMPTZ | Required |
| accepted_at | TIMESTAMPTZ | Nullable |
| completed_at | TIMESTAMPTZ | Nullable |
| cancellation_reason | TEXT | Nullable |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Rollover statuses

- pending
- accepted
- completed
- declined
- expired
- cancelled

#### Constraints

- Source order must belong to an unsuccessful MOQ campaign; destination campaign must be applicable and open.
- Customer consent is required; preserve previous and offered item prices, shipping, deposit, refund and arrival terms.
- Proposed merged representation: one row per rollover, with payment_allocations as an array of objects containing payment_id (UUID), amount (decimal string) and allocated_at (UTC timestamp).
- Validate JSON shape, positive amounts, unique payment IDs within each array and original payment existence in the transactional service (or database trigger); JSON entries do not have native foreign keys.
- Index source_order_id, destination_order_id and destination_campaign_id; consider GIN indexing for payment allocation lookup.
- Only one completed outgoing rollover per source order (partial unique index); source and destination must differ, belong to the same customer, and never form a cycle.
- Completed rollover requires a destination order, accepted_at, completed_at and allocations summing exactly to credit_amount.
- Preserve original payment records; transferred funds are no longer available to source and become credit on destination, not new revenue.
- Lock affected orders and original payment rows in a consistent order; validate available funds against refunds, pending refund reservations and prior completed transfers before committing.
- Subsequent rollovers retain original provider payment provenance; refunds reference original payments.
- No refund and transfer of the same funds; completed allocation data and accepted snapshots are immutable.
- Destination MOQ qualification requires its minimum initial payment.
- This is not a general customer wallet. M7 excess credit handling follows the owner approval below.
- Replacement-order semantics and JSON allocation representation were approved for M7 as recorded below.

M7 owner approval (2026-12-14): use a replacement order and validated JSONB allocations of original payment IDs. Store a proposal fingerprint and customer acceptance timestamp as consent evidence. Transfer only up to the replacement order total; create a 100% refund obligation for any excess atomically with the replacement order and allocation. Provider execution is asynchronous. Original payment provenance is retained through subsequent rollovers.

---

## 13. Notifications and audit logs

### 24. notifications

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| order_id | UUID | FK orders |
| recipient_phone | VARCHAR(16) | Required |
| event_type | ENUM | Required |
| template_name | VARCHAR(150) | Required |
| template_language | VARCHAR(10) | Required |
| payload | JSONB | Required |
| status | ENUM | Default pending |
| provider_message_id | VARCHAR(255) | UQ, nullable |
| idempotency_key | VARCHAR(150) | UQ |
| attempt_count | INTEGER | Default 0, non-negative |
| last_error | TEXT | Nullable |
| next_retry_at | TIMESTAMPTZ | Nullable |
| processing_lease_until | TIMESTAMPTZ | Nullable |
| requires_review | BOOLEAN | Default false |
| sent_at | TIMESTAMPTZ | Nullable |
| delivered_at | TIMESTAMPTZ | Nullable |
| read_at | TIMESTAMPTZ | Nullable |
| created_at | TIMESTAMPTZ | Required |
| updated_at | TIMESTAMPTZ | Required |

#### Notification events

- order_received
- payment_confirmed
- balance_payment_confirmed
- order_ready
- order_cancelled
- refund_confirmed
- moq_unsuccessful
- moq_rollover_confirmed

#### Notification statuses

- pending
- processing
- sent
- delivered
- read
- failed

#### Constraints

- Index order_id.
- Composite index on status and next_retry_at.
- Unique idempotency key.
- Unique provider message ID.
- Notifications are queued alongside business transactions.

M8 owner approval (2026-12-14): the `whatsapp_consent_at` addition records customer opt-in and is rechecked before automatic sending. Only the eight events above are queued. Claims use a two-minute lease, at most five attempts, and reviewable uncertain outcomes. Missing consent, approved templates or provider configuration does not trigger automatic retries. Financial reports remain derived from existing transactions, with currency-separated period activity and current balances; they introduce no reporting tables.
- External message sending occurs after commit.
- Workers claim notification jobs atomically.
- Processing leases support recovery of stuck jobs.
- Retries must be bounded.
- Uncertain send outcomes require reconciliation before retrying.
- Notification failure must not invalidate successful business operations.

### 25. audit_logs

| Column | Type | Constraint |
|---|---|---|
| id | UUID | PK |
| actor_id | UUID | FK users, nullable |
| customer_actor_id | UUID | FK customers, nullable |
| actor_type | ENUM | user, customer, system |
| action | VARCHAR(100) | Required |
| entity_type | VARCHAR(50) | Required |
| entity_id | VARCHAR(64) | Required; UUID or singleton key |
| old_values | JSONB | Nullable |
| new_values | JSONB | Nullable |
| description | TEXT | Nullable |
| request_id | VARCHAR(100) | Nullable |
| created_at | TIMESTAMPTZ | Required |

#### Constraints

- Index actor_id.
- Index customer_actor_id.
- Composite index on entity_type and entity_id.
- Index created_at.
- User actors require actor_id and no customer_actor_id.
- Customer actors require customer_actor_id and no actor_id.
- System actors must not reference a user or customer actor.
- Audit logs are append-only.
- Sensitive credentials must never be recorded.
- Significant business changes and associated audit records
  must be committed atomically.

---

## 14. Database relationships

```mermaid
erDiagram
    roles ||--o{ users : assigns
    users ||--o{ refresh_tokens : maintains
    refresh_tokens o|--o| refresh_tokens : replaced_by
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : joins

    users o|--o| customers : future_link

    categories o|--o{ products : groups
    products ||--o{ product_variants : contains
    products ||--o{ product_images : displays
    product_variants o|--o{ product_images : specializes

    product_variants ||--o{ purchase_offers : offers
    product_variants ||--o{ incoming_stock : expects

    currency_settings ||--o{ exchange_rates : manages
    exchange_rates o|--o{ purchase_offers : price_basis

    procurement_batches ||--o{ moq_campaigns : contains
    procurement_batches ||--o{ incoming_stock : receives
    procurement_batches o|--o{ purchase_offers : includes
    procurement_batches o|--o{ orders : fulfils

    moq_campaigns o|--o{ purchase_offers : qualifies
    moq_campaigns o|--o{ orders : qualifies

    customers ||--o{ orders : places
    orders ||--|{ order_items : contains
    product_variants ||--o{ order_items : identifies
    purchase_offers ||--o{ order_items : purchased_through
    exchange_rates o|--o{ order_items : historical_basis

    orders ||--o{ payments : receives
    orders ||--o{ refunds : requests

    refunds ||--o{ refund_transactions : executes
    payments ||--o{ refund_transactions : refunded_through

    orders ||--o{ order_rollovers : source
    orders o|--o{ order_rollovers : destination
    moq_campaigns ||--o{ order_rollovers : destination_campaign

    payments }o..o{ order_rollovers : logical_JSON_allocations

    orders ||--o{ notifications : triggers

    users o|--o{ audit_logs : staff_actor
    customers o|--o{ audit_logs : customer_actor
```

---

## 15. Derived financial information

The following values should initially be derived from verified
financial records rather than independently editable columns.

### Total order amount

subtotal =
    sum(order_item.quantity × order_item.unit_price)

shipping_total =
    sum(order_item.quantity × order_item.unit_shipping_fee)

total_amount =
    subtotal + shipping_total

### Accepted payment credit

accepted_credit =
    sum(verified applied payment amounts)
    + completed incoming rollover credit (sum of allocations)
    - completed outgoing rollover credit (sum of allocations)

### Outstanding balance

For an active order:

outstanding_balance =
    total_amount - net applicable payment credit

Net applicable payment credit must account for any successful
refunds against that order's allocated funds.

Cancelled and rolled-over orders do not present outstanding
balances as collectible customer debt.

### Payment progress

- UNPAID: No applicable accepted payment credit.
- PARTIALLY_PAID: Accepted payment credit below total amount.
- PAID: Accepted payment credit satisfies total amount.

Refund progress is evaluated independently.

### Standard refund

refund_amount =
    eligible refundable amount × agreed refund percentage / 100

### Unsuccessful MOQ refund

refund_amount =
    100% of the remaining eligible refundable funds

### Financial integrity

- Never count rollover credits as newly received revenue.
- Never count failed payments as collected funds.
- Never count pending refunds as successfully returned funds.
- Reserve approved or active refund amounts against available funds
  to prevent duplicate refunds.
- Unexpected successful receipts remain visible for reconciliation.
- Financial reports must distinguish cash collected, order value,
  outstanding balances and refunds.

---

## 16. Critical transactional operations

The following operations require ACID transactions and appropriate
concurrency controls:

0. Staff session rotation and account-wide revocation.
1. Order creation and inventory reservation.
2. Stock reservation commitment and release.
3. Payment verification and application.
4. Order confirmation.
5. Exchange rate activation and manual mode changes.
6. Publication of approved prices.
7. Procurement batch closure.
8. MOQ campaign qualification and finalization.
9. Procurement commitment finalization.
10. Incoming stock receipt and inventory increase.
11. Refund approval and allocation.
12. Verified refund completion.
13. MOQ rollover and payment credit allocation.
14. Customer fulfilment completion.
15. Business updates and associated audit records.
16. Business updates and notification queue insertion.

External API calls cannot participate in PostgreSQL atomic
transactions.

Payment, refund and notification operations therefore require
idempotency, durable local state and reconciliation.

---

## 17. Consistency review

| ID | Gap | Proposed resolution |
|---|---|---|
| DBR01 | Duplicate, late or incorrect payments | Actual received amounts, applied amounts, reconciliation fields and financial version |
| DBR02 | Stock reservation lifecycle | Full item quantity and reservation_status on order_items |
| DBR03 | Expired quotes and unresolved payments | Quote expiry fields, expired state and provider reconciliation |
| DBR04 | Idempotency payload mismatches | Scoped idempotency keys and request fingerprint |
| DBR05 | Published versus pending FX provenance | Separate published and pending exchange rate references and calculation snapshot |
| DBR06 | Notifications stuck in processing | Processing leases, bounded retries and review marker |
| DBR07 | Customer audit actor identification | customer_actor_id and actor-type constraints |
| DBR08 | WhatsApp inbound event deduplication | Deferred to integration design |
| DBR09 | Payment checkout contact requirements | Required customer email and checkout_email snapshot |
| DBR10 | Guest tracking privacy | Random reference entropy, phone matching, rate limiting and credential redaction |
| DBR11 | Password and session invalidation | refresh_tokens, token rotation, session validation and users.token_version; owner recovery pending |
| DBR12 | Duplicate procurement commitments | Persistent batches, controlled lifecycle and atomic finalization |
| DBR13 | Manual exchange rate overrides | Currency-specific update modes |
| DBR14 | Multiple prices for the same variant | purchase_offers |
| DBR15 | Incoming stock and customer allocations | Separate incoming_stock records |
| DBR16 | Mixed-batch and incompatible MOQ purchases | Independent order groups |
| DBR17 | Multiple legitimate instalments | Multiple accepted payments with transactional balance validation |
| DBR18 | Refunds spanning multiple payments | refunds and refund_transactions |
| DBR19 | MOQ rollover financial history | Merged order_rollovers with immutable payment allocation JSON and financial snapshots |
| DBR20 | Mutable refund policies | Business settings and accepted order snapshots |
| DBR21 | Concurrent MOQ qualification | Transactional campaign closure and eligible quantity validation |

---

## 18. Outstanding technical decisions

- Exact database enum and check constraint implementation.
- Exact row-locking order for concurrent operations.
- Staff permissions for procurement and MOQ administration.
- Reconciliation of pending payments at batch expiration.
- Supplier conditions for combining multiple variants towards an MOQ.
- Handling of supplier shortages and incomplete batch receipts.
- M7 resolutions: business-initiated cancellation returns 100% of eligible accepted funds; excess rollover credit creates a 100% refund obligation; original payments are allocated by receipt time and payment ID; uncertain provider attempts are reconciled before retry, and only confirmed terminal failures receive a new attempt reference.
- Paystack integration testing.
- WhatsApp API eligibility and template approval.
- WhatsApp inbound event and conversation persistence.
- Staff session retention, concurrent refresh handling and owner recovery.
- Validate merged rollover JSON allocations and locking, including chained transfers.
- Database backup and deployment architecture.

---

## 19. Table summary

| Module | Tables | Count |
|---|---|---|
| Identity and access | users, roles, permissions, role_permissions, refresh_tokens | 5 |
| Customers | customers | 1 |
| Catalogue | categories, products, product_variants, product_images, purchase_offers | 5 |
| Pricing and settings | exchange_rates, currency_settings, business_settings | 3 |
| Procurement | procurement_batches, moq_campaigns | 2 |
| Incoming inventory | incoming_stock | 1 |
| Orders | orders, order_items | 2 |
| Payments | payments | 1 |
| Refunds | refunds, refund_transactions | 2 |
| MOQ rollover | order_rollovers | 1 |
| Supporting operations | notifications, audit_logs | 2 |
| TOTAL | | 25 |

This schema is a proposed logical design.

Database migrations, constraints, state transitions, external
integrations, financial allocation rules and performance have
not yet been implemented or tested.
## 20. V0.3 consolidation notes

- Includes the agreed settings merge, deadline-only batches, simplified incoming inventory, order and payment fields, merged rollover history, and full notification/audit records.
- MOQ time inheritance and removal of qualified_at follow the walkthrough recommendation; refund rejection timestamps and payment reconciliation actors remain in audit records.
- Proposed implementation choices: JSON allocations on rollovers (weaker native referential integrity than a join table), replacement order semantics, deposit rounding up, and string audit entity IDs for the integer settings singleton. These require validation.
- The unresolved business rules remain open rather than silently assumed. No migrations or integration tests have been executed.

## M6 approved implementation additions (2026-12-14)

The owner approved `moq_campaigns.qualification_mode` with `pooled` and `single_buyer` values, default `pooled`. It is immutable after campaign opening, as is `min_quantity`. `orders.procurement_qualified_at` records inclusion in a finalized procurement commitment. `procurement_lines` freezes eligible quantities by batch, campaign, offer and variant at closure. `procurement_receipts` records cumulative customer-allocated supplier receipts by batch and variant, with required and received quantities and shortage review state. These receipts never increase general available inventory; `incoming_stock` remains for additional unallocated goods. The M6 migration implements these additions without changing historical order prices or payment records.
