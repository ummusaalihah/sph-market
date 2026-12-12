# Requirements

Version 0.2 | 2026-12-10

## Actors

- Customer (guest)
- Business owner
- Worker
- WhatsApp platform
- Online payment provider (Paystack)
- Exchange rate source

Suppliers, freight agents and local delivery providers remain
external to the system.

## Customer requirements

| ID | Requirement | Status |
|---|---|---|
| CFR01 | Browse active products | MVP |
| CFR02 | Select available variants and quantities | MVP |
| CFR03 | Add multiple products and variants to cart | MVP |
| CFR04 | Place orders without registration using full name, phone number and email | MVP |
| CFR05 | Pay the required initial amount online according to purchase type | MVP |
| CFR06 | Contact the business privately for custom orders | MVP |
| CFR07 | Privately track individual orders using order reference and phone number | MVP |
| CFR08 | View previous orders through a customer account | Deferred |
| CFR09 | Initiate voluntary cancellation through the storefront | Deferred |
| CFR10 | Receive successful order submission reference and payment confirmation | MVP |
| CFR11 | View available stock quantities | MVP |
| CFR12 | View incoming stock and estimated availability dates where available | MVP |
| CFR13 | Purchase available stock or participate in preorders | MVP |
| CFR14 | View preorder deadlines and estimated arrival dates | MVP |
| CFR15 | Participate in MOQ group purchases | MVP |
| CFR16 | View MOQ targets, progress, prices and purchasing conditions | MVP |
| CFR17 | View separate order groups during mixed-batch checkout | MVP |
| CFR18 | Select all, some or none of the generated order groups before confirmation | MVP |
| CFR19 | View verified payments and outstanding balances | MVP |
| CFR20 | Make subsequent payments towards outstanding balances | MVP |
| CFR21 | View assigned international shipping method and fee before checkout | MVP |
| CFR22 | Choose pickup or request local delivery | MVP |
| CFR23 | Receive important order, payment, procurement and refund notifications | MVP |
| CFR24 | Choose between joining a subsequent batch or receiving a full refund when an MOQ campaign fails | MVP |
| CFR25 | Review applicable payment, cancellation and refund conditions before confirming an order | MVP |
| CFR26 | Calculate local delivery fees based on customer location | Deferred |

## Administrative requirements

All administrative requirements below are included in the MVP,
subject to role-based permissions.

| ID | Requirement |
|---|---|
| AFR01 | Create, edit and deactivate products |
| AFR02 | Manage product variants and images |
| AFR03 | Manage selling prices, pricing configurations and exchange rates |
| AFR04 | View, search and filter orders |
| AFR05 | Manually create customer orders; standard orders require verified online payments |
| AFR06 | Modify unpaid orders with change history; financial details remain locked after initial payment |
| AFR07 | Update order-level statuses individually and in bulk |
| AFR08 | View payment attempts, verified payments, deposits and outstanding balances |
| AFR09 | View customer profiles and order history |
| AFR10 | Aggregate eligible orders by procurement batch and product variant |
| AFR11 | Export orders and procurement lists to CSV or Excel |
| AFR12 | View sales, payment, outstanding balance and refund summaries |
| AFR13 | Manage order cancellations and authorize applicable refunds according to permissions |
| AFR14 | Queue automatic customer notifications and retry eligible failures |
| AFR15 | Manage available inventory quantities |
| AFR16 | Manage expected incoming stock and estimated availability dates |
| AFR17 | Create, configure and manage procurement batches |
| AFR18 | Configure preorder deadlines and batch closing conditions |
| AFR19 | Update procurement and shipment statuses |
| AFR20 | Create and manage MOQ group purchase campaigns |
| AFR21 | Configure MOQ targets, group prices and purchasing conditions |
| AFR22 | Monitor eligible MOQ commitments and campaign progress |
| AFR23 | Identify unsuccessful MOQ campaigns and manage customer rollover or refund choices |
| AFR24 | Configure and update international shipping fees |
| AFR25 | Assign applicable international shipping methods |
| AFR26 | Configure the standard refund percentage |
| AFR27 | Review, approve and initiate customer refunds |
| AFR28 | Create, manage and deactivate staff accounts |
| AFR29 | View significant administrative, pricing and financial audit records |
| AFR30 | Manage customer pickup and privately arranged local delivery |
| AFR31 | Review unexpected or inconsistent payment transactions |

Manual payment recording remains outside the MVP.

## Payment requirements

| ID | Requirement |
|---|---|
| PFR01 | In-stock purchases require full payment |
| PFR02 | Regular preorders require a minimum initial payment of 50% |
| PFR03 | MOQ purchases require a minimum initial payment of 50% |
| PFR04 | Customers may pay more than the minimum required amount, including full payment |
| PFR05 | Support multiple verified payments against a single order |
| PFR06 | Track total amount paid and outstanding balance |
| PFR07 | Verify all payments with the payment provider |
| PFR08 | Prevent collection or delivery until the order is fully paid |
| PFR09 | Preserve successful, failed, abandoned and pending payment attempts |
| PFR10 | Prevent duplicate payment events from applying the same payment twice |
| PFR11 | Record unexpected successful payments and flag them for review |
| PFR12 | Prevent accepted payments from exceeding the outstanding balance |
| PFR13 | Preserve the expected amount, currency and actual verified transaction details |
| PFR14 | Keep payment status independent from order fulfilment status |
| PFR15 | Preserve the agreed financial terms after the initial payment |

## Procurement requirements

| ID | Requirement |
|---|---|
| BFR01 | Support persistent procurement batches |
| BFR02 | Associate every preorder with exactly one procurement batch |
| BFR03 | Support deadline-based and quantity-based batch closing conditions |
| BFR04 | Track procurement, international shipping and batch arrival |
| BFR05 | Aggregate qualifying orders into procurement lists |
| BFR06 | Preserve product variant identities and required quantities during aggregation |
| BFR07 | Support batch-level status updates affecting associated orders |
| BFR08 | Prevent duplicate procurement of the same committed quantities |
| BFR09 | Allow customers to view estimated arrival information |
| BFR10 | Maintain independent order fulfilment and collection records |
| BFR11 | Track expected incoming stock separately from currently available stock |

## MOQ requirements

| ID | Requirement |
|---|---|
| MFR01 | Configure a minimum collective purchasing quantity |
| MFR02 | Support group purchasing prices distinct from regular preorder prices |
| MFR03 | Count quantities only from orders meeting the minimum initial payment requirement |
| MFR04 | Treat partially paid and fully paid qualifying orders equally |
| MFR05 | Allow collective purchasing quantities to exceed the MOQ target |
| MFR06 | Keep MOQ qualification independent from campaign closure |
| MFR07 | Continue accepting qualifying orders until the applicable closing condition is met |
| MFR08 | Proceed with eligible procurement when the MOQ requirement is satisfied and the campaign closes |
| MFR09 | Notify affected customers when an MOQ campaign fails |
| MFR10 | Offer customers a full refund or participation in a subsequent batch |
| MFR11 | Require customer consent before transferring an order to a subsequent batch |
| MFR12 | Disclose applicable price, arrival date and payment conditions before rollover |
| MFR13 | Credit previously accepted payments towards an accepted rollover without double-counting funds |

MOQ represents a minimum purchasing threshold, not a maximum
campaign capacity.

## Inventory requirements

| ID | Requirement |
|---|---|
| IFR01 | Track available stock at product variant level |
| IFR02 | Prevent available inventory from becoming negative |
| IFR03 | Prevent concurrent customer orders from overselling available stock |
| IFR04 | Temporarily reserve available stock during pending checkout |
| IFR05 | Commit reserved stock after verified full payment |
| IFR06 | Safely release reservations belonging to expired or cancelled unpaid orders |
| IFR07 | Track expected incoming stock separately from available stock |
| IFR08 | Display available stock and expected arrival information to customers |
| IFR09 | Allow customers to purchase available quantities or choose a preorder when stock is insufficient |
| IFR10 | Preserve inventory changes through audit records |

Incoming quantities must not be treated as physically available
inventory before receipt.

## Pricing and shipping requirements

| ID | Requirement |
|---|---|
| PSFR01 | Support fixed and exchange-rate-sensitive product prices |
| PSFR02 | Support manually entered and automatically retrieved exchange rates |
| PSFR03 | Manage exchange rate update modes independently for each currency |
| PSFR04 | Switch a currency to manual mode when the owner overrides its rate |
| PSFR05 | Preserve manual mode until the owner explicitly restores automatic updates |
| PSFR06 | Support automatic price publication or owner-approved price publication |
| PSFR07 | Preserve historical exchange rates and pricing information |
| PSFR08 | Allow the owner to manually configure international shipping fees |
| PSFR09 | Support air and sea shipping methods assigned by the business |
| PSFR10 | Display international shipping fees and methods before checkout |
| PSFR11 | Prevent customers from changing the assigned shipping method |
| PSFR12 | Preserve agreed product prices and shipping fees in accepted orders |
| PSFR13 | Include international shipping fees in the payable order total |
| PSFR14 | Keep local delivery charges separate from international shipping charges |

Automated freight estimation and location-based local delivery
pricing are outside the MVP.

## Refund requirements

| ID | Requirement |
|---|---|
| RFR01 | Support full and partial refunds |
| RFR02 | Default standard cancellation refund percentage to 90% |
| RFR03 | Allow the owner to configure the standard refund percentage |
| RFR04 | Calculate standard refunds against eligible amounts actually paid |
| RFR05 | Provide a 100% refund when an MOQ campaign fails and the customer chooses a refund |
| RFR06 | Preserve the applicable refund policy agreed at checkout |
| RFR07 | Require owner approval before initiating a customer refund |
| RFR08 | Allow the owner to delay approval until applicable refund conditions are satisfied |
| RFR09 | Track pending, approved, processing, successful and failed refunds |
| RFR10 | Verify refund outcomes with the payment provider |
| RFR11 | Preserve refund history and associated financial records |
| RFR12 | Prevent cumulative refunds from exceeding the amount eligible for return |
| RFR13 | Notify customers when refunds are successfully processed |
| RFR14 | Require a reason for refund requests and administrative refund decisions |

The owner remains responsible for determining whether goods from
cancelled orders have been resold where this affects refund approval.

Explicit resale tracking is outside the MVP.

## Staff and access control requirements

| ID | Requirement |
|---|---|
| SFR01 | Support the owner and approximately 3–5 workers |
| SFR02 | Require individual staff accounts |
| SFR03 | Provide predefined owner and worker roles |
| SFR04 | Enforce permission-based authorization |
| SFR05 | Restrict pricing, exchange rate and shipping fee changes to authorized users |
| SFR06 | Restrict refund approval and refund policy configuration to the owner |
| SFR07 | Restrict staff account management to the owner |
| SFR08 | Allow workers to manage operational records according to permissions |
| SFR09 | Support staff account deactivation without deleting historical activity |
| SFR10 | Preserve administrative audit history |
| SFR11 | Support future expansion of staff roles and permissions |

Custom role configuration through the dashboard remains deferred.

## Cross-cutting functional requirements

- Use a common order service across web, WhatsApp and staff entry.
- Calculate and validate all financial amounts on the server.
- Validate product availability, quantities and purchasing conditions.
- Prevent duplicate submissions through idempotent operations.
- Warn about identical outstanding orders while permitting intentional repeats.
- Group mixed-batch purchases into independent orders before confirmation.
- Keep order-level fulfilment tracking.
- Track individual inventory allocations internally without requiring
  workers to manage item-level fulfilment statuses.
- Preserve accepted financial terms and historical transaction records.
- Enforce transactional integrity for critical database operations.
- Use a dedicated WhatsApp bot number.
- Preserve the owner's existing WhatsApp group and administrative number.
- Handle WhatsApp notification failures independently of order operations.
- Use approved WhatsApp utility templates for important customer updates.
- Support private order tracking without customer registration.
- Protect customer information from unauthorized access.
- Handle custom orders privately outside the structured ordering workflow.

Email collection is required for customer checkout, but email
notifications remain deferred.

## Non-functional requirements

The following are proposed technical targets rather than confirmed
production workload measurements.

| ID | Requirement |
|---|---|
| NFR01 | Ordinary API requests target less than 500 ms under normal load; exclude external provider latency |
| NFR02 | Initial provisional capacity target of 100 concurrent users; validate through load testing |
| NFR03 | Target 99% monthly uptime; not a formal SLA |
| NFR04 | HTTPS, authentication, authorization and secure secret storage |
| NFR05 | Database constraints, atomic transactions and idempotent financial operations |
| NFR06 | WhatsApp outages must not block web or staff ordering |
| NFR07 | Daily automated backups with tested restoration |
| NFR08 | Modular, documented and testable backend |
| NFR09 | Auditable significant staff, pricing, inventory, procurement and financial changes |
| NFR10 | Minimize infrastructure and operational costs |
| NFR11 | Protect customer contact details and financial records; limit access and retention |
| NFR12 | Prevent concurrent operations from overselling stock, duplicating procurement or applying financial transactions more than once |
| NFR13 | Support future expansion without unnecessarily complicating the MVP |

## Constraints and assumptions

| ID | Item | Status |
|---|---|---|
| A01 | Batch-based procurement | Confirmed |
| A02 | Owner and approximately 3–5 workers | Confirmed MVP scope |
| A03 | Business combines stocked goods, regular preorders and MOQ purchases | Confirmed |
| A04 | Custom orders negotiated privately | Accepted MVP boundary |
| A05 | Full payment for stocked goods; minimum 50% for preorders and MOQ purchases | Accepted |
| A06 | Dedicated WhatsApp bot number; existing WhatsApp operations preserved | Confirmed |
| A07 | Customer, order and catalogue volumes | Unknown |
| A08 | WhatsApp API eligibility and template approval | External dependency |
| A09 | Actual supplier FX rates, quote duration and automatic rate freshness thresholds | Partially resolved |
| A10 | Customer email collected during checkout for payment initialization | Accepted |
| A11 | International shipping fees manually entered by the owner | Confirmed |
| A12 | Air or sea shipping method assigned by the business | Confirmed |
| A13 | Local delivery arrangements and fees handled privately | Accepted MVP boundary |
| A14 | Standard refund rate defaults to 90% and is configurable | Confirmed |
| A15 | Failed MOQ campaigns qualify for full refunds | Confirmed |
| A16 | Owner determines when refund conditions have been met | Confirmed |
| A17 | Full payment required before collection or delivery | Confirmed |
| A18 | Mixed-batch purchases split into independently selectable orders | Confirmed |
| A19 | Single payment covering multiple independent orders | Technical decision pending |
| A20 | Payment provider support for partial refunds and refund allocation across instalments | Requires integration validation |

## Acceptance examples

- A customer purchases available stock and pays the full order amount.
- A customer pays a 50% preorder deposit and completes payment later.
- A customer cannot collect or receive goods while a balance remains.
- A customer can see expected incoming stock without that stock being
  treated as currently available.
- Concurrent customers cannot purchase more units than available stock.
- Products belonging to different procurement batches are separated
  into independently selectable orders during checkout.
- An order containing black and brown variants retains both quantities
  and original prices after catalogue edits.
- Repeating the same submission returns the original order rather
  than creating a duplicate.
- Multiple legitimate payments against an order are recorded separately.
- Duplicate payment events do not apply the same payment twice.
- A manually overridden exchange rate is not replaced by an
  automatic update.
- A shipping fee update does not change an accepted order total.
- An MOQ campaign with a target of 20 units accepts 25 qualifying units
  before campaign closure.
- Partially paid and fully paid qualifying MOQ orders contribute
  equally towards the collective quantity.
- An unsuccessful MOQ campaign offers customers a full refund or
  an explicitly accepted rollover.
- A standard cancellation refund applies the agreed refund percentage
  to the eligible amount paid.
- A refund cannot be initiated without owner approval.
- Procurement aggregation preserves variant identity and avoids
  duplicate purchasing commitments.
- Workers cannot approve refunds or change protected pricing settings.
- Private tracking exposes only authorized customer-safe information.
- WhatsApp delivery failure does not invalidate an order or payment.