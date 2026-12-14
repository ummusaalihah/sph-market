# Business rules and workflows

Version 0.2 | 2026-12-10

## BR01 — Customers and duplicates

- Every order belongs to a customer identified by an immutable UUID.
- Full name, normalized phone number and valid email are required.
- Customer phone numbers must be unique.
- Customer email addresses do not need to be unique.
- Customer records may be modified by authorized staff.
- Unverified guest requests must not expose existing customer
  information or overwrite an existing customer profile.
- Future customer accounts may be linked to verified customer records.
- Customer authentication is outside the MVP.
- Repeating the same submission with the same idempotency key and
  payload must return the original result.
- Reusing an idempotency key with a different payload must be rejected.
- Identical outstanding orders should trigger a warning.
- Intentional repeat purchases are permitted after confirmation.
- Duplicate provider events must not produce duplicate financial
  or operational effects.

## BR02 — Catalogue and stock

### Catalogue

- Every published product must have at least one active valid variant.
- Products without selectable options use a default variant.
- Product variant attributes must be normalized.
- Attribute combinations must be unique within a product.
- Every variant must have a unique SKU.
- Inactive products and variants cannot be purchased.
- Previously ordered products and variants must be archived rather
  than permanently deleted.
- Catalogue modifications must not affect historical order snapshots.

### Purchasing options

A product variant may support one or more purchasing options:

- In-stock purchase.
- Regular preorder.
- MOQ group purchase.

Each purchasing option may have a different price, purchasing
condition and availability.

A variant may be available in stock while simultaneously being
offered for preorder.

### Available inventory

- Available stock represents quantities currently available to sell.
- Available stock must never become negative.
- Stock availability must be validated during checkout.
- Concurrent orders must not oversell available inventory.
- Minimum purchasing quantities must be enforced.
- Customers requesting more than the available stock must be shown
  available quantities and applicable incoming stock or preorder options.
- The system must not silently convert an in-stock purchase into
  a preorder.

### Stock reservations

- Available stock is temporarily reserved when an eligible in-stock
  order is created.
- Stock reservation and order creation must be atomic.
- Available stock is deducted when the reservation is created.
- Successful full payment commits the reservation without deducting
  stock a second time.
- Expired or cancelled unpaid reservations are released exactly once.
- Pending payment attempts must be reconciled before stock is
  released where their outcome remains uncertain.
- Preorders do not reserve currently available physical inventory.

### Incoming stock

- Expected incoming stock must be recorded separately from available
  physical inventory.
- Customers may view expected quantities and estimated availability
  dates where information is available.
- Incoming quantities must not automatically increase available stock.
- Only confirmed received quantities may increase available inventory.
- Goods already allocated to customer preorders must not also be
  counted as available stock.
- Significant inventory changes must be audited.

## BR03 — Pricing

### Pricing modes

- Product prices may be fixed or exchange-rate-sensitive.
- Fixed prices are unaffected by exchange rate updates.
- In-stock, regular preorder and MOQ purchasing prices may differ.

### Dynamic pricing

The dynamic pricing formula is:

Buffered converted supplier cost =
    supplier price × exchange rate × (1 + FX buffer / 100)

Estimated product cost =
    buffered converted supplier cost + estimated product expenses

Product selling price =
    estimated product cost × (1 + markup / 100)

International shipping fees are added separately.

International shipping expenses must not be included twice through
both estimated product expenses and shipping fees.

Markup is not the same as profit margin or realized profit.

Financial calculations must use Decimal arithmetic and consistent
rounding to NGN minor units.

### Exchange rate management

- Support manual and automatic exchange rates.
- Manual exchange rate management is the initial preferred mode
  because the business primarily uses unofficial purchasing rates.
- Automatic updates remain available where a suitable source exists.
- Exchange rate update modes are currency-specific.
- An owner override switches the affected currency to manual mode.
- Manual mode persists until the owner explicitly restores
  automatic updates.
- Automatic jobs must not overwrite manually managed rates.
- Switching back to automatic mode requires a fresh validated rate.
- Historical exchange rates and their sources must be preserved.
- Failed retrieval must not overwrite a valid exchange rate.
- Stale automatic rates must block affected new checkouts until
  the pricing issue is resolved.
- Manual rates remain applicable until changed by the owner.
- Old manual rates should produce administrative age warnings.

### Price publication

- The owner may select automatic or owner-approved price publication.
- Exchange rate update mode and price publication mode are independent.
- Pending prices must not be displayed as published customer prices.
- Pending price approvals must use validated current calculation inputs.
- If calculation inputs change, present the recalculated amount
  before approval.
- Preserve the exchange rate associated with each published price.
- Significant pricing and exchange rate changes must be audited.

### Price locking

- Unpaid quotations have a defined validity period.
- Customers must accept revised prices when an expired quotation
  can no longer be honored.
- Accepted initial payments lock the agreed financial terms.
- Subsequent exchange rate, catalogue and shipping fee changes must
  not silently modify an accepted order.
- Financial changes to paid orders require an explicitly authorized
  workflow.
- MOQ rollover is an exception requiring customer consent to the
  applicable new terms.

Quote duration, automatic rate freshness thresholds, markup and
buffer values remain configurable technical or business settings.

## BR04 — Orders and tracking

### Order creation

- Supported order sources are WEB, WHATSAPP and MANUAL.
- All sources must use common order validation and business logic.
- The backend must validate customer details, variant availability,
  purchasing options, quantities, prices and applicable conditions.
- Order totals must be calculated on the server.
- Every order must have a unique unpredictable reference.
- Historical product names, variant attributes, quantities,
  agreed prices and shipping fees must be preserved.
- Identical compatible order lines may be merged.

### Mixed-batch checkout

- Customers may add products belonging to different procurement
  batches to one shopping cart.
- During checkout, the system separates purchases into independent
  order groups according to their fulfilment source and batch.
- In-stock purchases must be separated from preorder purchases.
- Every preorder belongs to exactly one procurement batch.
- Customers must see the generated order groups before confirmation.
- Customers may proceed with all, some or none of the groups.
- Unselected groups remain in the cart.
- Confirmed orders have independent references, financial balances,
  fulfilment statuses and refund histories.
- Each order must independently satisfy its payment requirements.

### Order lifecycle

Conceptual order statuses:

- PENDING
- CONFIRMED
- PROCURED
- IN_TRANSIT
- READY
- COMPLETED
- CANCELLED

PENDING denotes an order awaiting sufficient initial payment
or applicable validation.

CONFIRMED denotes an order that has met its initial payment
requirement and passed the necessary validation.

For MOQ purchases, confirmation does not independently guarantee
procurement. The campaign must also qualify.

READY denotes goods available for customer fulfilment. It does not
necessarily mean the order is fully paid.

COMPLETED denotes successful customer collection or delivery.

### Order modifications

- Unpaid orders may be modified by authorized users.
- Active payment attempts must be reconciled before modifying
  associated financial terms.
- Accepted initial payments lock the order's financial details.
- Arbitrary financial modifications to paid orders are prohibited.
- Authorized cancellation and replacement may be used where needed.
- MOQ rollover follows its own customer-approved workflow.
- Internal administrative notes are permitted.
- Workers do not manage separate fulfilment statuses for every item.
- Significant changes must be audited.
- Concurrent modifications must not silently overwrite one another.

### Private order tracking

- Guest tracking requires an unpredictable order reference and
  matching customer phone number.
- Order references must provide sufficient random entropy.
- Tracking requests must be rate-limited.
- Invalid tracking credentials must produce generic errors.
- Tracking credentials must not appear in application logs.
- Customers may view customer-safe order details, payment progress,
  applicable batch information and estimated arrival dates.
- Supplier costs, confidential financial data, internal notes and
  unrelated customer orders must not be exposed.
- Order submission confirmation must be distinguished from
  payment confirmation.

## BR05 — Payments

### Initial payment requirements

| Purchase type | Minimum initial payment |
|---|---|
| In-stock purchase | 100% |
| Regular preorder | 50% |
| MOQ group purchase | 50% |

- Customers may pay more than the minimum initial requirement.
- Customers may pay the entire order amount upfront.
- Standard online orders use the configured payment provider.
- Manual cash and bank transfer recording remain outside the MVP.
- Custom order payments remain privately managed.
- Payment on arrival is not supported.

### Instalments

- Preorders may receive multiple valid payments.
- Each accepted payment reduces the outstanding balance.
- The first accepted payment must satisfy the applicable minimum
  initial payment requirement.
- Subsequent accepted payments must not exceed the outstanding balance.
- Customers may complete payment before or after goods arrive.
- Full payment is mandatory before collection or delivery.
- Financial balances must be calculated using verified financial
  records, not editable customer-supplied values.

### Payment attempts

- Create one payment record for every initialized attempt.
- Each attempt must have a unique provider reference.
- Preserve pending, failed, abandoned and successful attempts.
- Update the existing attempt when its verified outcome becomes known.
- Record payment state transitions in audit history.
- A retry creates a new payment attempt and reference.
- Browser closure does not establish payment failure.
- Unresolved payment attempts must be reconciled with the provider.

### Payment verification

The backend must verify:

- Provider authenticity.
- Transaction reference.
- Transaction status.
- Expected amount.
- Actual received amount.
- Currency.
- Applicable order and financial version.

Frontend success messages are not proof of payment.

### Unexpected payments

- Every actual successful transaction must be recorded.
- Duplicate provider events must not apply the same payment twice.
- Multiple legitimate instalments against an order are permitted.
- Unexpected, excessive, late or otherwise inconsistent payments
  must be flagged for administrative review.
- Unexpected receipts must not automatically confirm invalid orders
  or reduce balances below zero.
- Duplicate accidental payments remain part of the financial record.
- Financial transaction records must not be permanently deleted.

### Transactional integrity

Critical local payment operations must be atomic:

- Record the verified payment outcome.
- Apply the accepted payment exactly once.
- Recalculate the outstanding balance.
- Confirm the order when applicable.
- Commit reserved stock when applicable.
- Update MOQ eligibility when applicable.
- Record the audit event.
- Queue the applicable notification.

External provider operations cannot be rolled back by a database
transaction. Local failures after provider success require
reconciliation and safe retries.

### Payment status

Payment status remains independent from fulfilment status.

Conceptual payment states include:

- UNPAID
- PARTIALLY_PAID
- PAID
- REFUND_PENDING
- PARTIALLY_REFUNDED
- REFUNDED

Reconciliation exceptions must be visible independently of
ordinary payment status.

The final representation of payment and refund states will be
settled during database design.

## BR06 — Procurement

### Procurement batches

- Preorders must belong to a persistent procurement batch.
- A procurement batch groups customer purchasing commitments.
- Every preorder belongs to one batch at a time.
- Each batch has applicable purchasing conditions, closing
  information and estimated arrival information.
- International shipping method is assigned by the business.
- Batch eligibility and batch closure are separate concepts.
- Batches may close according to configured deadlines, quantity
  conditions or authorized administrative decisions.
- Closed batches must reject new purchasing commitments unless
  explicitly reopened through an authorized workflow.

### Procurement eligibility

An order is eligible for procurement when:

- It is confirmed.
- Its minimum initial payment requirement has been satisfied.
- It belongs to the applicable procurement batch.
- It has not been cancelled.
- Its MOQ requirement has been satisfied, where applicable.
- Its quantities have not already been procured.

Partially paid and fully paid qualifying preorders are treated
equally for procurement eligibility.

### Procurement aggregation

- Aggregate eligible purchasing quantities by product variant
  within the appropriate batch.
- Procurement exports must preserve variant identity and quantity.
- Already available stocked goods must not be procured again
  merely because they appear in customer orders.
- Already purchased quantities must not be counted again.
- Generating a procurement list does not establish that goods
  have actually been purchased.
- Procurement completion must be explicitly recorded by an
  authorized user.
- Concurrent administrative operations must not create duplicate
  purchasing commitments.

### Batch arrival

- Procurement and shipment updates may affect all applicable
  orders within the batch.
- Customer orders retain independent financial records.
- Batch arrival does not automatically establish full payment.
- Orders become ready when their applicable goods are available.
- Expected inventory becomes available stock only after receipt
  and exclusion of quantities already allocated to customers.

Supplier management portals and automated supplier purchasing
remain outside the MVP.

## BR07 — Fulfilment

- Fulfilment tracking is maintained at order level.
- Individual and bulk status updates are supported.
- Customers choose pickup or local delivery during checkout.
- Local delivery fees and arrangements are handled privately.
- Local delivery charges are not included in the MVP checkout total.
- Orders belonging to different batches may be fulfilled independently.
- Customers may collect available orders separately or wait for
  their remaining orders.
- Partial collection of items within the same order is not
  supported by the structured MVP workflow.

### Fulfilment eligibility

Goods may only be released when:

- The goods are available.
- The order has no outstanding balance.
- The order is not cancelled.
- No unresolved condition prevents authorized fulfilment.

Neither the owner nor workers may bypass the full payment
requirement.

### Completion

- Authorized staff mark an order completed only after successful
  collection or delivery.
- Payment completion alone does not mark an order completed.
- Batch arrival alone does not mark an order completed.
- Significant fulfilment transitions must record the actor and time.
- Stocked orders may skip international procurement and shipment
  stages.

## BR08 — Cancellation and refunds

### Cancellation

- Customers contact the business to request voluntary cancellation.
- Self-service voluntary cancellation is outside the MVP.
- Authorized workers may cancel unpaid orders.
- Paid order cancellations require owner authorization.
- Completed orders are not normally cancellable.
- Cancellation reasons must be recorded.
- Cancellation and refund processing are separate operations.

### Refund calculation

The standard cancellation refund percentage defaults to 90%.

The owner may configure this percentage within valid percentage
limits.

Standard refund amount =
    eligible amount paid × agreed refund percentage / 100

Refund calculations must use eligible amounts actually paid,
not the unpaid portion of the order total.

Example:

Order total: NGN 40,000
Amount paid: NGN 20,000
Refund percentage: 90%

Refund amount: NGN 18,000
Amount retained: NGN 2,000

### Refund policy

| Scenario | Refund treatment |
|---|---|
| Voluntary customer cancellation | Agreed standard refund percentage |
| Unsuccessful MOQ campaign | 100% of applicable amount paid |
| Unpaid order cancellation | No refund necessary |
| Duplicate accidental receipt | Return applicable excess payment |

Refund treatment for other business-initiated cancellation scenarios
was approved for M7 on 2026-12-14: return 100% of eligible accepted funds. Record the cancellation initiator explicitly so a business cancellation cannot be treated as a voluntary customer cancellation.

- The applicable refund percentage and conditions must be disclosed
  before checkout.
- Accepted orders preserve their agreed refund policy.
- Later policy changes must not retroactively alter accepted terms.
- Refunds may be full or partial.
- Cumulative refunds must not exceed the eligible refundable amount.

### Owner approval

- Only the owner may approve customer refunds.
- The system calculates the eligible refund amount.
- The owner determines when applicable refund conditions have
  been satisfied.
- Where cancelled goods must first be resold, the owner decides
  when approval is appropriate.
- The system does not independently verify or track the resale
  of cancelled goods.
- Refund initiation occurs only after owner approval.

### Refund processing

Conceptual refund states:

- PENDING
- APPROVED
- PROCESSING
- SUCCESSFUL
- FAILED

- Owner approval does not establish that money has been returned.
- Refund success must be verified with the payment provider.
- Preserve refund attempts and their state history.
- Failed or uncertain refund operations require safe reconciliation
  before retrying.
- Prevent duplicate active refunds against the same refundable amount.
- Refunds may require allocation across multiple original payments.
- All refund operations must be audited.

### Inventory after cancellation

- Release unpaid stock reservations exactly once.
- Paid cancellation must not automatically return goods to
  available inventory.
- Actual goods availability and disposition must be confirmed
  before restoring stock.

## BR09 — Notifications

### Communication channels

- Use a dedicated WhatsApp bot number.
- Preserve the owner's existing WhatsApp group and administrative
  communication practices.
- Email collection is required for checkout.
- Email notifications remain deferred.
- Obtain required customer messaging consent and comply with
  applicable messaging platform policies.

### Notification events

Proposed notification events include:

- order_received
- payment_confirmed
- balance_payment_confirmed
- order_ready
- order_cancelled
- refund_confirmed
- moq_unsuccessful
- moq_rollover_confirmed

Intermediate procurement and shipment information remains
available through order tracking.

Final WhatsApp template definitions depend on provider approval
and integration validation.

### Notification reliability

- Queue notifications automatically on relevant committed changes.
- Business updates and corresponding notification queue records
  must be committed atomically where applicable.
- Support bulk operational updates without duplicate notifications.
- Track notification delivery status and known failures.
- Retry eligible failures with bounded retry behaviour.
- Recover notifications stuck in processing.
- Uncertain send outcomes require reconciliation before retrying.
- Notification delivery failure must not invalidate successful
  orders, payments or refunds.
- WhatsApp unavailability must not block web or staff-entered
  ordering.

## BR10 — Authorization and accountability

### Staff accounts

- Support one protected owner account.
- Support approximately 3–5 workers in the MVP.
- Each worker must have an individual account.
- The owner manages staff account creation, password assignment,
  password resets and deactivation.
- Public staff registration is prohibited.
- Self-service password recovery is deferred.
- Passwords must be securely hashed.
- Existing passwords must never be retrievable.
- Password changes and account deactivation must invalidate
  applicable active sessions.

### Roles and permissions

- Authorization must be permission-based.
- Seed predefined owner and worker roles.
- Custom role management UI is deferred.
- Staff access must be restricted according to assigned permissions.

| Operation | Owner | Worker |
|---|---|---|
| Manage catalogue, variants and images | Yes | Yes |
| Manage available and incoming inventory | Yes | Yes |
| Change selling prices | Yes | No |
| Manage exchange rates and price approval | Yes | No |
| Change international shipping fees | Yes | No |
| Manage customers and orders | Yes | Yes |
| Modify unpaid orders | Yes | Yes |
| View payment status and balances | Yes | Yes |
| Cancel unpaid orders | Yes | Yes |
| Authorize paid order cancellations | Yes | No |
| View refund requests | Yes | Yes |
| Approve refunds | Yes | No |
| Configure refund policy | Yes | No |
| Generate procurement lists | Yes | Yes |
| Manage customer fulfilment | Yes | Yes |
| Perform bulk operational updates | Yes | Yes |
| Retry eligible notifications | Yes | Yes |
| View operational exports | Yes | Yes |
| View financial reports and confidential costs | Yes | No |
| Manage staff accounts and permissions | Yes | No |
| View administrative audit history | Yes | No |

Detailed permissions for procurement batch and MOQ campaign
creation, modification, closure and reopening remain to be finalized.

### Audit requirements

Significant operations must record:

- Actor identity or system origin.
- Action performed.
- Affected entity.
- Previous and new applicable values.
- Timestamp.
- Relevant request context.

Audit records must be append-only.

Passwords, access tokens and other secrets must not appear in
audit records.

Deactivated staff accounts must retain their historical activity.

Worker-facing screens and exports must not expose restricted
supplier costs or financial information.

## BR11 — MOQ group purchasing

### Campaign configuration

- MOQ campaigns represent collective purchasing opportunities.
- Each campaign belongs to an applicable procurement batch.
- Campaigns define minimum collective purchasing quantities,
  applicable products or variants, group prices and conditions.
- Group purchasing prices may differ from regular preorder prices.
- Customers must understand the applicable conditions before
  participating.

### Quantity qualification

- The MOQ is a minimum purchasing threshold, not a maximum capacity.
- Only quantities from confirmed eligible orders count towards
  the MOQ target.
- Customers who have paid the required minimum 50% qualify.
- Customers paying 50% and customers paying 100% receive equal
  treatment.
- Unpaid orders do not contribute towards the qualifying quantity.
- Cancelled or otherwise ineligible commitments must not contribute.
- A campaign may accept quantities exceeding its MOQ target.

### Campaign closure

- Meeting the MOQ target makes the campaign eligible for procurement.
- Reaching the target does not automatically close the campaign.
- Customers may continue participating until the applicable
  campaign or batch closing condition is reached.
- Qualification must be evaluated against eligible commitments
  at the relevant procurement decision.
- Successful campaigns proceed to procurement.

### Unsuccessful campaigns

When a campaign closes without reaching its minimum target:

- Affected customers must be notified.
- Customers may request a full refund of applicable amounts paid.
- Customers may instead choose to participate in a subsequent batch.
- Refund processing remains subject to owner authorization.

### Rollover

- Rollover requires explicit customer consent.
- Customers must see the applicable new price, shipping fee,
  estimated arrival date and purchasing conditions.
- Existing accepted payments are credited towards the new
  purchasing commitment.
- Previously received money must not be counted twice.
- Any applicable additional payment requirement must be disclosed
  before rollover confirmation.
- The destination campaign's minimum payment requirement must
  be satisfied before its quantities qualify.
- The original financial transaction history must remain intact.

The technical representation of rollover and transferred payment
credits remains to be finalized.

A general customer wallet or store credit system is outside
the MVP.

## BR12 — Shipping

### International shipping

- The business assigns the international shipping method.
- Supported methods are AIR and SEA.
- Customers cannot select or change the assigned method.
- Customers must see the applicable shipping method before
  checkout.
- The owner manually configures international shipping fees
  for products or applicable variants.
- Shipping fees may be updated by the owner.
- The applicable shipping fee must be included in the payable
  order total.
- Accepted orders must preserve their original shipping fee.
- Subsequent shipping fee changes must not silently affect
  accepted orders.
- Estimated arrival dates are informational estimates rather
  than guaranteed delivery dates.

Automated weight-based or volume-based freight calculations
remain outside the MVP.

### Local delivery

- Local delivery is distinct from international shipping.
- Customers may choose pickup or local delivery.
- Local delivery fees and arrangements are negotiated privately.
- Local delivery pricing is not calculated during MVP checkout.
- Goods must be fully paid before local delivery or collection.
- Location-based local delivery pricing may be introduced in
  a future release.

## Conceptual order state flow

```mermaid
stateDiagram-v2
    [*] --> PENDING

    PENDING --> CONFIRMED: Minimum initial payment verified
    PENDING --> CANCELLED: Unpaid cancellation or safe expiry

    CONFIRMED --> PROCURED: Procurement conditions satisfied
    CONFIRMED --> READY: In-stock purchase

    PROCURED --> IN_TRANSIT
    PROCURED --> READY
    IN_TRANSIT --> READY

    READY --> COMPLETED: Goods released and fully paid

    CONFIRMED --> CANCELLED: Owner authorization
    PROCURED --> CANCELLED: Owner authorization
    IN_TRANSIT --> CANCELLED: Owner authorization
    READY --> CANCELLED: Owner authorization
```

Order status alone does not determine procurement eligibility,
payment completion or refund eligibility.

MOQ qualification, batch state, payment state and fulfilment
conditions must also be evaluated.

This diagram is conceptual. Expiry, unsuccessful MOQ campaigns
and rollover transitions require detailed technical modelling.

## Conceptual MOQ workflow

```mermaid
flowchart TD
    A[Open MOQ campaign] --> B[Customer places order]
    B --> C{Minimum deposit verified}

    C -->|No| D[Await payment]
    D --> C

    C -->|Yes| E[Count eligible quantity]
    E --> F{Campaign closed}

    F -->|No| A
    F -->|Yes| G{MOQ target satisfied}

    G -->|Yes| H[Proceed to procurement]
    G -->|No| I[Notify affected customers]

    I --> J{Customer choice}
    J -->|Refund| K[Full refund awaiting owner approval]
    J -->|Next batch| L[Review new purchasing terms]

    L --> M[Customer accepts rollover]
    M --> N[Credit eligible existing payment]
    N --> O[Validate destination payment requirement]
```

## Outstanding technical decisions

- Exact order, payment, refund, procurement batch and MOQ
  state representations.
- Pricing offer representation for simultaneous stock, regular
  preorder and MOQ purchasing options.
- International shipping fee calculation basis per product
  or unit.
- Precise incoming stock and customer allocation representation.
- Quote expiry and payment reservation reconciliation.
- Single payment versus separate payments for independent orders.
- Refund allocation across multiple payment transactions.
- Durable MOQ rollover and payment credit representation.
- Procurement and MOQ administrative permissions.
- Payment provider and WhatsApp integration validation.
- Refund conditions for business-initiated cancellations.

These decisions must be resolved during domain modelling,
database design, API design and system architecture planning.

They must not introduce new business features without approval.
