# Project overview

Version 0.2 | Revised planning baseline | 2026-12-10

## Business context

The business operates a stock-based retail and batch procurement
model, primarily through WhatsApp.

The owner advertises products through flyers and social media posts,
attracting customers to her WhatsApp group. Within the group, she
publishes products, available variants, prices, shipping fees and
preorder deadlines.

Customers can purchase available stock or participate in preorder
batches. Some products are offered through minimum order quantity
(MOQ) group purchases, allowing customers to benefit from lower
prices when collective purchasing requirements are met.

The business accepts full payments and instalments. Goods are
collected from suppliers and distributed to customers after arrival.

International procurement involves exchange rate fluctuations,
air and sea freight, and uncertain shipping expenses.

The proposed system will centralize these operations while preserving
the existing WhatsApp-based customer acquisition process.

## Problem register

| ID | Problem | Impact |
|---|---|---|
| P01 | Manual order recording | Missing or incorrect orders |
| P02 | Difficulty retrieving individual orders | Administrative workload |
| P03 | Multiple products and variants | Incorrect quantities or configurations |
| P04 | Exchange rate volatility | Unexpected costs and losses |
| P05 | Difficulty recovering increased costs | Reduced profit margins |
| P06 | Reliance on WhatsApp | Website adoption must not disrupt existing customers |
| P07 | Unstructured bulk/custom requests | Difficult to organize special requests |
| P08 | Outstanding customer balances | Delayed payments and tied-up capital |
| P09 | Manual procurement batch management | Difficulty tracking purchases and arrivals |
| P10 | Manual MOQ tracking | Difficulty determining purchasing eligibility |
| P11 | Uncertain international shipping costs | Unexpected expenses and reduced profits |
| P12 | Manual inventory tracking | Stock discrepancies and overselling risk |
| P13 | Conditional refunds | Difficulty tracking refund eligibility and execution |

## Objectives

- O01: Centralize customer and order records (P01–P02).
- O02: Capture exact product variants and quantities (P03).
- O03: Support exchange-rate-sensitive pricing with manual overrides
  and optional automatic updates (P04).
- O04: Preserve agreed prices and verified financial history (P04–P05).
- O05: Accept web, WhatsApp and staff-entered orders (P06).
- O06: Preserve existing WhatsApp operations while introducing a
  dedicated bot number (P06).
- O07: Provide a path for future structured custom requests (P07).
- O08: Track deposits, instalments and outstanding balances (P08).
- O09: Organize preorders into procurement batches (P09).
- O10: Track collective MOQ purchasing eligibility (P10).
- O11: Support manually configured international shipping fees (P11).
- O12: Track available inventory and incoming stock (P12).
- O13: Manage configurable refund policies and owner-approved
  refunds (P13).
- O14: Enforce full payment before customer fulfilment (P08).

## Stakeholders

| Stakeholder | Responsibilities and expectations |
|---|---|
| Business owner | Operational control, pricing, procurement, financial oversight, refunds and staff management |
| Workers | Catalogue, inventory, order administration and customer fulfilment |
| Customers | Convenient purchasing, transparent pricing, payment tracking and order tracking |
| Suppliers | Accurate purchasing quantities; no direct system access |
| Developer | Maintainable, reliable and secure software |

The MVP will support the owner and approximately 3–5 workers,
with provision for future expansion.

## Current workflow

```mermaid
flowchart TD
    A[Flyers and promotional posts] --> B[WhatsApp group]
    B --> C[Product announcements]
    C --> D[Customer places order]
    D --> E[Manual order recording]
    E --> F[Full or partial payment]
    F --> G{Purchase type}
    G -->|In stock| H[Available goods]
    G -->|Preorder| I[Procurement batch]
    I --> J[Purchase from suppliers]
    J --> K[International shipping]
    K --> H
    H --> L[Payment balance completion]
    L --> M[Customer distribution]
```

## Target workflow

```mermaid
flowchart TD
    A[Website] --> D[Central order service]
    B[Dedicated WhatsApp bot] --> D
    C[Staff entry] --> D

    D --> E[Validate and group purchases]
    E --> F[Customer selects orders]
    F --> G{Purchase type}

    G -->|In stock| H[Verified full payment]
    G -->|Regular preorder| I[Minimum 50 percent payment]
    G -->|MOQ preorder| J[Minimum 50 percent payment]

    J --> K{MOQ reached at campaign closure}
    K -->|Yes| L[Procurement batch]
    K -->|No| M[Offer rollover or full refund]

    I --> L
    M -->|Accepted rollover| N[Next campaign]
    M -->|Refund| O[Owner approval and refund]

    L --> P[Procurement and shipping]
    P --> Q[Batch arrival]
    Q --> R[Complete outstanding balance]

    H --> S[Available and fully paid]
    R --> S
    S --> T[Pickup or privately arranged delivery]
```

## Success criteria

The system is successful when the business can:

- Retrieve orders without searching through WhatsApp conversations.
- Identify exact products, variants and quantities.
- Track available inventory and expected incoming stock.
- Prevent concurrent orders from overselling available inventory.
- Organize preorders into procurement batches.
- Track MOQ targets and eligible customer commitments.
- Track deposits, subsequent payments and outstanding balances.
- Prevent collection or delivery before full payment.
- Configure exchange rates, selling prices and shipping fees.
- Preserve agreed customer prices when catalogue prices change.
- Manage owner-approved refunds and retain financial history.
- Track procurement and customer fulfilment.
- Continue serving existing WhatsApp customers.
- Support additional workers through controlled permissions.

Customers should be able to:

- Browse available and preorder products.
- View pricing, shipping methods and estimated arrival dates.
- Participate in regular and MOQ-based purchases.
- Review and select separate orders during mixed-batch checkout.
- Make payments and track outstanding balances.
- Privately track orders without creating an account.
- Receive important order and payment notifications.

Pricing and shipping controls should reduce financial uncertainty
without guaranteeing protection against every unexpected expense.

## Planning status

The initial planning baseline (Version 0.1) has been reviewed
following a consultation with the business owner.

Version 0.2 incorporates the revised business requirements.

Requirements, MVP scope, business rules, domain modelling and
database design are undergoing corresponding revisions.

Database consistency review will resume after the revised
database design is completed.

API design, system architecture and implementation planning
are not yet completed.

This remains a technical planning baseline, not a formally
client-signed specification.