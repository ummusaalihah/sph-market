# Domain model

Version 0.2 | 2026-12-10

## Domain responsibilities

### Identity and access

| Entity | Responsibility |
|---|---|
| User | Staff authentication and administrative identity |
| Role | Named group of permissions |
| Permission | Protected system action |
| Customer | Buyer identity independent of authentication credentials |

Customers remain guests in the MVP. Future customer authentication
may be linked to existing customer records without losing their
historical orders.

### Catalogue and inventory

| Entity | Responsibility |
|---|---|
| Category | Flat catalogue organization |
| Product | Shared catalogue information |
| ProductVariant | Specific product configuration, SKU and available inventory |
| ProductImage | General or variant-specific media reference |
| PurchaseOffer | Commercial purchasing conditions, selling price and applicable purchasing type |
| IncomingStock | Expected additional inventory and estimated availability |

Product variants describe the physical product configuration.

Purchase offers describe how a variant can be purchased under
specific commercial conditions.

A product variant may simultaneously support in-stock purchases,
regular preorders and MOQ group purchases.

### Pricing

| Entity | Responsibility |
|---|---|
| ExchangeRate | Historical currency conversion rate and source |
| CurrencySettings | Currency-specific automatic or manual exchange rate management |
| PricingSettings | Business-wide pricing calculation and publication policy |

Exchange rate management and selling price publication remain
independent responsibilities.

### Procurement

| Entity | Responsibility |
|---|---|
| ProcurementBatch | Purchasing commitments, closing conditions, shipping method and expected arrival |
| MOQCampaign | Collective purchasing threshold, qualification and campaign outcome |

A procurement batch may contain regular preorder offers and
multiple MOQ campaigns.

### Orders

| Entity | Responsibility |
|---|---|
| Order | Customer purchase agreement, procurement association and overall fulfilment status |
| OrderItem | Purchased variant, offer, quantity, historical commercial details and stock allocation |

Every preorder belongs to exactly one procurement batch at a time.

Orders are independently selectable during checkout and retain
independent references, balances and fulfilment statuses.

### Financial operations

| Entity | Responsibility |
|---|---|
| Payment | Individual provider payment attempt, verified outcome and application towards an order |
| Refund | Owner-authorized return of eligible previously received funds |
| RefundPolicy | Configurable standard cancellation refund percentage and conditions |

Multiple successful payments may contribute towards an order.

A refund may require one or more provider refund transactions
against the original successful payments.

The detailed representation of refund approval and provider
refund attempts will be finalized during database design.

### Supporting operations

| Entity | Responsibility |
|---|---|
| Notification | Durable outgoing customer message and delivery state |
| AuditLog | Append-only record of significant customer, staff and system activity |

## Conceptual relationships

The following diagrams describe domain relationships rather than
final database schemas.

### Identity and access

```mermaid
erDiagram
    ROLE ||--o{ USER : assigns
    ROLE ||--o{ ROLE_PERMISSION : grants
    PERMISSION ||--o{ ROLE_PERMISSION : joins

    USER o|--o| CUSTOMER : future_link
    CUSTOMER ||--o{ ORDER : places

    USER o|--o{ AUDIT_LOG : staff_actor
    CUSTOMER o|--o{ AUDIT_LOG : customer_actor
```

RolePermission represents the many-to-many relationship between
roles and permissions rather than an independent business concept.

System-generated audit records may have neither a staff actor
nor a customer actor.

### Catalogue and purchasing

```mermaid
erDiagram
    CATEGORY o|--o{ PRODUCT : groups
    PRODUCT ||--o{ PRODUCT_VARIANT : contains
    PRODUCT ||--o{ PRODUCT_IMAGE : displays
    PRODUCT_VARIANT o|--o{ PRODUCT_IMAGE : specializes

    PRODUCT_VARIANT ||--o{ PURCHASE_OFFER : offered_through
    PRODUCT_VARIANT ||--o{ INCOMING_STOCK : expected

    PROCUREMENT_BATCH o|--o{ PURCHASE_OFFER : contains
    MOQ_CAMPAIGN o|--o{ PURCHASE_OFFER : qualifies

    PRODUCT_VARIANT ||--o{ ORDER_ITEM : purchased_as
    PURCHASE_OFFER ||--o{ ORDER_ITEM : selected_offer
```

Published products require at least one active variant.

Purchasable variants require at least one applicable active offer.

Draft products and variants may exist without active offers.

An in-stock offer does not require a procurement batch.

A regular preorder offer requires a procurement batch but does
not require an MOQ campaign.

An MOQ offer requires an applicable procurement batch and
MOQ campaign.

### Procurement and incoming inventory

```mermaid
erDiagram
    PROCUREMENT_BATCH ||--o{ MOQ_CAMPAIGN : contains
    PROCUREMENT_BATCH ||--o{ INCOMING_STOCK : brings
    PROCUREMENT_BATCH o|--o{ ORDER : fulfils
    MOQ_CAMPAIGN o|--o{ PURCHASE_OFFER : governs

    PRODUCT_VARIANT ||--o{ INCOMING_STOCK : identifies
```

Orders for currently available stock do not require a
procurement batch.

Every preorder order must reference exactly one applicable
procurement batch.

IncomingStock represents expected inventory intended for future
stock availability rather than quantities already allocated to
customer preorder commitments.

A batch may contain both customer-allocated goods and additional
goods intended for available inventory.

### Pricing

```mermaid
erDiagram
    CURRENCY_SETTINGS ||--o{ EXCHANGE_RATE : manages
    EXCHANGE_RATE o|--o{ PURCHASE_OFFER : published_basis
    EXCHANGE_RATE o|--o{ ORDER_ITEM : historical_basis
```

PricingSettings configures pricing logic rather than representing
a mandatory foreign key relationship.

CurrencySettings determines whether a currency is managed
automatically or manually.

ExchangeRate records preserve historical conversion values.

Published and pending pricing calculations must retain their
applicable exchange rate provenance.

### Orders and financial operations

```mermaid
erDiagram
    CUSTOMER ||--o{ ORDER : places
    PROCUREMENT_BATCH o|--o{ ORDER : associated_batch

    ORDER ||--|{ ORDER_ITEM : contains
    PRODUCT_VARIANT ||--o{ ORDER_ITEM : references
    PURCHASE_OFFER ||--o{ ORDER_ITEM : originates_from

    ORDER ||--o{ PAYMENT : receives
    ORDER ||--o{ REFUND : requests
    ORDER ||--o{ NOTIFICATION : triggers
```

Payment records represent individual provider transactions.

Refunds represent authorized financial returns associated with
an order and its eligible successful payments.

The exact relationship between refund requests, provider refund
attempts and original payments requires further modelling.

Accepted orders preserve the agreed refund policy rather than
relying exclusively on the currently configured policy.

## Entity responsibilities and boundaries

### Product

A Product represents shared catalogue information, including:

- Product name.
- Description.
- Category.
- General product images.
- Publication status.

Product does not directly represent a customer's purchase.

### ProductVariant

A ProductVariant represents a specific physical configuration
of a product.

Examples:

- Black handbag.
- Brown handbag.
- Blue shoe, size 42.

Its responsibilities include:

- Unique SKU.
- Variant attributes.
- Variant-specific images.
- Available-to-sell inventory.
- Product configuration availability.

The variant is the physical inventory and procurement unit.

Different purchasing conditions must not require duplication
of the same physical variant.

### PurchaseOffer

A PurchaseOffer represents a commercial opportunity to purchase
a specific product variant.

Supported purchasing types:

- IN_STOCK
- PREORDER
- MOQ

Responsibilities include:

- Applicable product variant.
- Purchasing type.
- Published selling price.
- Fixed or dynamic pricing configuration.
- Minimum purchasing quantity where applicable.
- Applicable international shipping fee.
- Applicable procurement batch.
- Applicable MOQ campaign.
- Offer availability.
- Pricing calculation provenance.

Several offers may reference the same product variant.

The owner may configure different prices for in-stock purchases,
regular preorders and MOQ purchases.

Offers must be validated against their applicable inventory,
procurement batch and campaign conditions.

The precise division of shared pricing configuration between
ProductVariant and PurchaseOffer will be finalized during
database design.

### IncomingStock

IncomingStock represents goods expected to become available
for future in-stock purchases.

Responsibilities include:

- Applicable product variant.
- Expected incoming quantity.
- Associated procurement batch.
- Estimated availability information.
- Received quantity or receipt state.

IncomingStock does not represent currently available inventory.

Customer preorder quantities must not also be counted as
unallocated incoming inventory.

Only confirmed received and unallocated quantities may increase
available-to-sell inventory.

Receipt processing must prevent duplicate inventory additions.

### ProcurementBatch

A ProcurementBatch represents a coordinated procurement cycle.

Responsibilities include:

- Batch identity and name.
- Purchasing deadline.
- Applicable closing conditions.
- Assigned international shipping method.
- Estimated arrival information.
- Procurement lifecycle.
- Associated regular preorder offers.
- Associated MOQ campaigns.
- Customer purchasing commitments.
- Expected additional stock.

A batch may contain multiple product variants.

Every batch uses one assigned international shipping method.

Different shipping channels or procurement cycles require
separate batches where they have different arrival conditions.

Customer orders retain independent financial and fulfilment
records even when they belong to the same batch.

### MOQCampaign

An MOQCampaign represents a collective purchasing opportunity
within a procurement batch.

Responsibilities include:

- Applicable procurement batch.
- Applicable purchasing offers.
- Minimum collective purchasing quantity.
- Group purchasing conditions.
- Applicable campaign closing conditions.
- Collective eligible quantity.
- Qualification and campaign outcome.

The MOQ target is a minimum requirement, not a maximum capacity.

Only qualifying customer commitments contribute towards the
collective quantity.

Customers paying the required minimum deposit and customers
paying in full receive equal treatment.

Qualification does not automatically close a campaign.

Failure of one MOQ campaign must not invalidate unrelated
qualifying campaigns or regular preorders in the same batch.

The rules for combining different variants towards a shared
MOQ target must reflect the supplier's actual conditions.

### Order

An Order represents an independent customer purchase agreement.

Responsibilities include:

- Customer identity.
- Unique order reference.
- Order source.
- Purchasing and procurement association.
- Agreed commercial terms.
- Total payable amount.
- Minimum initial payment requirement.
- Applicable refund conditions.
- Financial progress.
- Overall fulfilment status.
- Pickup or local delivery preference.
- Cancellation and operational information.

Each preorder order belongs to exactly one procurement batch.

Products belonging to different batches must be separated into
independent order groups during checkout.

In-stock purchases must also be separated from preorders.

Orders containing incompatible MOQ qualification conditions
may require further grouping to preserve independent financial
and fulfilment behaviour.

The customer reviews and selects the generated order groups
before confirming the purchase.

### OrderItem

An OrderItem represents a specific purchased quantity of a
product variant under a selected purchase offer.

Responsibilities include:

- Original product variant identity.
- Original purchase offer identity.
- Purchased quantity.
- Historical product and variant names.
- Historical variant attributes.
- Agreed unit price.
- Agreed shipping fee.
- Applicable exchange rate provenance.
- Historical commercial information.
- Internal stock reservation and allocation information.

OrderItem records preserve the agreed commercial details
independently of subsequent catalogue or offer changes.

Internal inventory allocation states do not represent
customer-facing item-level fulfilment statuses.

### Payment

A Payment represents one payment attempt through the configured
online payment provider.

Responsibilities include:

- Applicable order.
- Unique payment reference.
- Provider transaction identity.
- Expected payment amount and currency.
- Verified transaction amount and currency.
- Payment outcome.
- Application towards the outstanding order balance.
- Checkout contact information.
- Associated financial version.
- Unexpected transaction reconciliation.

An order may have multiple payment attempts and multiple
accepted successful payments.

A payment must be applied towards an order balance at most once.

Total accepted payments must not exceed the amount legitimately
payable for the order.

Unexpected successful transactions must be preserved without
automatically applying them to the order balance.

The previous one-settlement-per-order restriction is no
longer applicable.

### RefundPolicy

RefundPolicy represents the configurable cancellation refund
conditions of the business.

Responsibilities include:

- Standard cancellation refund percentage.
- Applicable policy conditions.
- Administrative configuration.

The standard refund percentage initially defaults to 90%.

Unsuccessful MOQ campaigns qualify for a 100% refund when the
customer chooses a refund instead of rollover.

Accepted orders preserve the applicable agreed refund policy.

A dedicated database table is not necessarily required for
this configuration.

### Refund

A Refund represents an authorized return of eligible customer
funds.

Responsibilities include:

- Applicable order.
- Refund reason.
- Eligible previously received amount.
- Applicable refund percentage.
- Calculated refund amount.
- Owner approval.
- Provider refund processing.
- Verified refund outcome.
- Historical refund activity.

Refund approval and actual refund execution are separate
responsibilities.

The owner determines when applicable refund conditions have
been satisfied.

The system does not independently track whether cancelled goods
have been resold.

An order funded through several payments may require multiple
provider refund operations.

The refund representation must prevent returning more money
than the eligible amount received.

### Notification

A Notification represents a durable outgoing customer message.

Responsibilities include:

- Applicable order or business event.
- Recipient.
- Message template and payload.
- Delivery status.
- Retry information.
- Provider message identity.
- Duplicate prevention.

Notifications are created transactionally alongside applicable
business changes.

External delivery occurs after the database transaction commits.

### AuditLog

An AuditLog represents a significant historical system action.

Responsibilities include:

- Staff, customer or system actor.
- Action performed.
- Affected business entity.
- Previous and new applicable values.
- Timestamp.
- Relevant request context.

Audit records are append-only and may reference different
business entity types.

Sensitive credentials must never appear in audit records.

## Domain state independence

The following concepts must remain independent:

| Concept | Question answered |
|---|---|
| Order status | What is happening to this customer's purchase? |
| Payment progress | How much has the customer paid? |
| Batch status | Where is the procurement cycle currently? |
| MOQ qualification | Has the collective minimum quantity been satisfied? |
| MOQ campaign closure | Is the campaign still accepting orders? |
| Refund status | Has an eligible financial return been approved and completed? |
| Stock allocation | Is physical inventory available, reserved or committed? |
| Notification status | Has the customer message been delivered? |

A change in one concept may trigger a validated change in another,
but these states must not be treated as interchangeable.

Examples:

- A confirmed preorder may be partially paid.
- An arrived order may have an outstanding balance.
- An MOQ campaign may qualify while remaining open.
- An approved refund may not yet have been processed.
- A successful payment may require reconciliation.
- A failed notification does not invalidate an order.

## Key invariants

### Customer identity

- Customer UUID remains stable if contact information changes.
- Phone numbers are unique and normalized.
- Future verified account linking preserves previous orders.
- Guest checkout requires full name, phone number and email.

### Catalogue and pricing

- ProductVariant identifies the physical purchasable configuration.
- PurchaseOffer defines the applicable commercial conditions.
- Several offers may reference one variant.
- Historical order information must not depend on mutable
  catalogue prices.
- Manual exchange rate overrides persist until explicitly
  changed by the owner.

### Inventory

- Available inventory cannot become negative.
- Stock reservation and order creation must be atomic.
- Reservations must not be committed or released more than once.
- Incoming inventory is not currently available inventory.
- Customer-allocated goods must not also be counted as
  available stock.

### Procurement and MOQ

- Every preorder belongs to exactly one applicable batch at a time.
- Each batch has one assigned international shipping method.
- MOQ qualification and campaign closure are independent.
- Only qualifying customer commitments contribute to MOQ totals.
- Previously procured quantities must not be purchased again
  through duplicate system operations.

### Orders

- An order contains one or more order items.
- An order has one overall fulfilment status.
- Mixed-batch purchases are separated before customer confirmation.
- Accepted financial terms remain historically preserved.
- Full payment is mandatory before collection or delivery.

### Payments and refunds

- Every initialized payment attempt must be recorded.
- Financial transactions must not be permanently deleted.
- Multiple legitimate payments against an order are permitted.
- A payment must not be applied more than once.
- Unexpected receipts must remain recorded and reviewable.
- Refunds require owner approval.
- Cumulative refunds must not exceed eligible received funds.

### Reliability

- Critical local business operations must be atomic.
- Significant state transitions must be audited.
- External provider operations require verification and
  reconciliation where necessary.
- Notification delivery failure must not invalidate committed
  business operations.

## Concepts without independent entities in the MVP

The following concepts are not currently modelled as independent
business entities:

| Concept | Treatment |
|---|---|
| Shopping cart | Temporary customer-facing state |
| Custom orders | Privately negotiated with the business |
| Supplier | External participant |
| Supplier purchase order | Procurement aggregation and external purchasing |
| Warehouse | Single available inventory context |
| Stock reservation | Internal order item allocation |
| International freight provider | External service |
| Local delivery | Order preference and private arrangements |
| Customer wallet | Excluded |
| Customer account history | Deferred |
| Item-level fulfilment | Excluded |
| Resold cancelled goods | Owner-managed external activity |

WhatsApp conversation persistence remains an integration
design concern.

## Outstanding domain and database decisions

The following require further technical modelling:

1. Exact division of shared and offer-specific pricing information
   between ProductVariant and PurchaseOffer.

2. Representation of incoming inventory receipts and allocation
   to customer commitments.

3. Representation of MOQ qualification across multiple variants.

4. Checkout grouping where items share a batch but have
   different MOQ campaign eligibility conditions.

5. Whether one provider payment can cover multiple independent
   orders or whether each order receives separate payments.

6. Representation of refund requests, approvals and provider
   refund attempts across multiple payments.

7. Preservation of financial history during MOQ rollover,
   including transfer of previously accepted payment amounts.

8. Exact order, payment, refund, procurement and MOQ lifecycle
   states and permitted transitions.

9. Durable stock reservation expiry and payment reconciliation.

10. Procurement and MOQ administrative permissions.

11. Whether configurable refund policy requires a dedicated
    table or can be stored within business settings.

12. WhatsApp inbound event deduplication and conversation state.

These are technical design decisions rather than additional
approved business features.

They will be resolved during database design, API design and
system architecture planning.