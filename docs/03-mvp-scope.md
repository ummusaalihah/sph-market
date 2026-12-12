# MVP scope

Version 0.2 | 2026-12-10

## Must have

### Identity and access

- Staff authentication.
- Individual staff accounts.
- Owner and worker roles.
- Permission-based authorization.
- Support for the owner and approximately 3–5 workers.
- Staff account creation, password assignment and deactivation.
- Guest customer records with full name, phone number and email.

### Catalogue and inventory

- Product categories, products, variants and images.
- Fixed and dynamic product pricing.
- Available stock management.
- Stock reservation and concurrency protection.
- Expected incoming stock and estimated availability dates.
- Available stock and preorder purchasing options.
- Product activation and deactivation.

### Pricing and exchange rates

- Manually entered exchange rates.
- Optional automatic exchange rate retrieval.
- Currency-specific automatic and manual update modes.
- Persistent manual exchange rate overrides.
- Automatic or owner-approved price publication.
- Historical exchange rate records.
- Manually configured international shipping fees.
- Assigned air or sea shipping methods.
- Historical product price and shipping fee snapshots.

### Orders and checkout

- Guest checkout without customer registration.
- Web and staff-entered orders.
- Mixed-batch cart grouping during checkout.
- Independent order selection before confirmation.
- Separate order references and payment balances.
- Duplicate order protection.
- Private order tracking.
- Order search and filtering.
- Unpaid order modifications with audit history.
- Order-level fulfilment tracking.
- Individual and bulk order status updates.

### Payments

- Online payments through Paystack.
- Full payment for in-stock purchases.
- Minimum 50% initial payment for regular preorders.
- Minimum 50% initial payment for MOQ purchases.
- Support for subsequent payments and full upfront payment.
- Automatic payment verification.
- Outstanding balance tracking.
- Complete payment attempt history.
- Idempotent payment processing.
- Unexpected payment reconciliation.
- Full payment enforcement before collection or delivery.

### Procurement batches

- Persistent procurement batches.
- Preorder deadlines and batch closing conditions.
- Association of each preorder with exactly one batch.
- Assigned international shipping method.
- Estimated batch arrival dates.
- Procurement and shipment status tracking.
- Batch-level status updates.
- Aggregation of eligible purchasing quantities.
- Protection against duplicate procurement commitments.

### MOQ group purchasing

- MOQ campaign creation and management.
- Configurable minimum purchasing quantity.
- Group prices distinct from regular preorder prices.
- Customer-visible campaign progress and conditions.
- Equal treatment of qualifying partially paid and fully paid orders.
- Collective quantities exceeding the minimum target.
- Campaign qualification independent of campaign closure.
- Notification when an MOQ campaign fails.
- Full refund or customer-approved rollover to a subsequent batch.
- Disclosure and acceptance of updated rollover conditions.

### Cancellations and refunds

- Cancellation management through authorized staff.
- Full and partial refunds.
- Configurable standard refund percentage, defaulting to 90%.
- Full refunds for unsuccessful MOQ campaigns when requested.
- Owner-controlled refund approval.
- Refund calculation based on eligible amounts paid.
- Preservation of agreed refund conditions.
- Refund processing and verification through the payment provider.
- Refund and cancellation history.

### Customer fulfilment

- Customer selection of pickup or local delivery.
- Independent fulfilment of separate orders.
- Local delivery arrangements handled privately.
- Confirmation of goods availability before fulfilment.
- Full payment verification before goods are released.

### Audit and reliability

- Significant administrative action history.
- Inventory, pricing and procurement change history.
- Payment and refund state history.
- Atomic database operations for critical workflows.
- Idempotent processing of repeated requests and provider events.
- Database backups and recovery procedures.

## Should have (agreed MVP, phased)

The following features remain part of the MVP but may be delivered
after the core web and administrative workflows.

- Procurement list generation and aggregation.
- CSV/Excel exports.
- Sales and payment summaries.
- Outstanding balance summaries.
- Refund summaries.
- Automatic WhatsApp notifications.
- Reliable notification queuing and retries.
- Automated WhatsApp order collection through a dedicated bot number.
- Shareable product and order tracking links.

WhatsApp automation is not a prerequisite for releasing the
core web and administrative system.

Where WhatsApp integration is unavailable, staff can continue
using manual order entry and shareable website links.

## Could have

These features may be considered if time and resources permit.
They are not MVP commitments.

- Advanced financial and operational analytics.
- Historical shipping cost analysis.
- Advanced catalogue filtering.
- Promotional automation.
- Advanced inventory reporting.
- Improved procurement forecasting.

## Deferred / excluded

- Customer registration and login.
- Customer account dashboards and complete order history.
- Self-service voluntary order cancellation.
- Structured custom, occasion and souvenir order management.
- Payment on arrival.
- Manual cash or bank transfer payment recording.
- Customer wallets and store credit systems.
- Arbitrary financial modifications to paid orders.
- Supplier accounts and supplier management portals.
- Formal supplier purchase-order management.
- Automated supplier purchasing.
- Item-level customer fulfilment tracking.
- Warehouse and multi-location inventory management.
- Automated international freight calculation.
- Customer selection of air or sea shipping.
- Location-based local delivery fee calculation.
- Delivery zones and automated dispatch management.
- Delivery rider management.
- Email notifications.
- Self-service staff password recovery.
- Custom role management UI.
- Automated tracking of resold cancelled goods.
- Full accounting and bookkeeping systems.
- AI assistants.
- Automated posting to ordinary WhatsApp groups.

Customers may arrange custom orders and local delivery privately
with the business.

Customer email is required during checkout, but email notifications
remain outside the MVP.

International shipping fees form part of the order total. Local
delivery charges are arranged separately during the MVP.

Location-based local delivery charges may be incorporated into
checkout in a future release.

## Release milestones (proposed)

### Milestone 1: Core management

- Staff authentication and authorization.
- Customer records.
- Product catalogue and variants.
- Available inventory.
- Pricing and exchange rates.
- International shipping configuration.

### Milestone 2: Procurement and purchasing models

- Procurement batches.
- Regular preorder configuration.
- Expected incoming stock.
- MOQ campaigns.
- Purchasing conditions and batch closing rules.
- Procurement status management.

### Milestone 3: Orders and financial operations

- Order creation and validation.
- Mixed-batch order grouping.
- Stock reservations.
- Online payment initialization and verification.
- Deposits and subsequent payments.
- Outstanding balances.
- Cancellations and owner-approved refunds.
- MOQ qualification and unsuccessful campaign handling.

### Milestone 4: Web storefront

- Product browsing and variant selection.
- Stock and preorder availability.
- MOQ campaign visibility.
- Shopping cart.
- Independent order selection during checkout.
- Guest checkout and payment.
- Private order tracking.
- Outstanding balance payments.
- Pickup and local delivery selection.

### Milestone 5: Operational tools

- Procurement aggregation.
- Incoming stock management.
- Batch arrival and order fulfilment.
- Bulk status updates.
- Exports and financial summaries.
- Notification queue.
- Audit record visibility.

### Milestone 6: WhatsApp integration

- Dedicated WhatsApp bot number.
- Approved notification templates.
- Automatic customer notifications.
- Automated WhatsApp order collection.

WhatsApp integration remains dependent on provider access,
approval and successful integration testing.

The milestones describe implementation dependencies rather than
fixed delivery dates.

## Key decisions and rationale

| Decision | Rationale | Trade-off |
|---|---|---|
| Separate customer and authentication identities | Support guest orders and future customer accounts | Separate identity records |
| Permission-based RBAC with owner and worker roles | Support future staffing expansion | Additional authorization foundation |
| Order-level fulfilment | Reduce worker workload | No independent item-level collection tracking within an order |
| One procurement batch per preorder | Simplify procurement and fulfilment | Mixed-batch carts must be split into separate orders |
| Independently selectable orders during checkout | Allow customers to choose which batches to purchase from | Potentially multiple payment checkouts |
| Full payment for in-stock goods | Avoid tying up available inventory | Less payment flexibility for immediate purchases |
| Minimum 50% preorder deposit | Support the existing business payment model | Outstanding balances must be managed |
| Full payment before fulfilment | Prevent unpaid goods from being released | Customers with outstanding balances must wait |
| Persistent procurement batches | Support the owner's actual purchasing workflow | Additional batch lifecycle management |
| MOQ as a minimum threshold | Enable collective purchasing discounts | Campaign eligibility and closure require separate rules |
| Equal MOQ treatment after minimum deposit | Treat qualifying customers fairly | Outstanding balances remain independent |
| Currency-specific manual overrides | Protect business-specific exchange rates | Manual rates require owner maintenance |
| Manual international shipping fees | Avoid unreliable automated freight estimates | Owner remains responsible for fee accuracy |
| Business-assigned shipping method | Simplify procurement and shipment management | Customers cannot choose freight method |
| Snapshot accepted financial terms | Protect customers and preserve transaction history | Business bears applicable cost changes after acceptance |
| Configurable standard refund percentage | Reflect existing cancellation practices | Refund calculations must preserve agreed conditions |
| Owner-controlled refund approval | Allow the owner to verify refund eligibility | Refunds may require manual approval before processing |
| Customer-approved MOQ rollover | Preserve customer consent and transparency | Requires an additional customer decision |
| Privately arranged local delivery | Avoid premature logistics complexity | Local delivery fees are not included at checkout |
| Dedicated WhatsApp bot number | Preserve existing administrative WhatsApp operations | Separate business communication numbers |
| PostgreSQL notification outbox | Reliable notification processing without an external broker | Retry and reconciliation logic required |

## Boundaries

The system manages business records, customer purchases, payments,
inventory, procurement batches, MOQ campaigns, refunds and
fulfilment workflows.

It does not perform:

- Physical supplier purchasing.
- Foreign exchange transactions.
- International transportation.
- Local delivery dispatch.
- Physical inventory verification.
- Verification that cancelled goods have been resold.

The owner and authorized workers remain responsible for physical
business operations.

The system records and enforces the agreed business conditions
but cannot guarantee supplier availability, shipment arrival
dates or protection against all unexpected procurement expenses.

## Outstanding technical decisions

- Whether one online payment can cover multiple independent orders.
- Allocation of refunds across multiple successful payments.
- Durable MOQ rollover and payment credit handling.
- Stock reservation expiry and late payment reconciliation.
- Procurement batch and MOQ management permissions.
- Exact batch lifecycle and concurrency safeguards.
- Payment provider and WhatsApp integration validation.
- Infrastructure and deployment architecture.

These decisions will be addressed during database design,
API design and system architecture planning.

They do not represent additional MVP features.