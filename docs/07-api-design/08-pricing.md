# 08. Pricing API

Version 0.1 · 2026-12-11 · Owner-approved for M3 implementation

[Master API reference](README.md)

## Purpose

Manage FX rates, pricing calculations and publication.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/exchange-rates` | Owner: exchange_rates.read | 200 | Currency, active, date filters → rate history |
| POST | `/admin/exchange-rates/manual` | Owner: exchange_rates.update | 201 | base_currency, rate, source → active rate and manual mode |
| GET | `/admin/currencies` | Owner: exchange_rates.read | 200 | Currency modes and current rate status |
| PATCH | `/admin/currencies/{code}/mode` | Owner: exchange_rates.update | 200 | update_mode → validated mode and rate |
| POST | `/admin/currencies/{code}/refresh` | Owner: exchange_rates.update | 200 | Retrieve fresh automatic rate; refuse manual mode |
| GET | `/admin/pricing/pending` | Owner: pricing.approve | 200 | Offers with pending price proposals |
| POST | `/admin/offers/{id}/price-preview` | Owner: pricing.update | 200 | Proposed inputs → calculation without publication |
| PATCH | `/admin/offers/{id}/pricing` | Owner: pricing.update | 200 | Fixed or dynamic inputs, shipping_fee → published or pending price |
| POST | `/admin/offers/{id}/pricing/approve` | Owner: pricing.approve | 200 | Expected proposal fingerprint → publish validated proposal |
| POST | `/admin/offers/{id}/pricing/reject` | Owner: pricing.approve | 200 | reason → clear pending proposal with audit |

## Business rules

- Manual FX override persists until explicitly changed; automatic updates cannot overwrite manual rates.
- Switch to automatic only with fresh validated rate; old manual rates warn, stale automatic rates block affected new checkouts.
- Dynamic formula: supplier_price × FX × (1 + buffer/100) + estimated expenses; apply markup to resulting estimated cost. Round monetary values consistently; shipping separately per unit.
- Fixed prices unaffected by FX. Approval mode keeps pending inputs separate from published terms; revalidate before publication.
- Preserve order prices and rate provenance; audit old/new pricing values and rejected proposals.

## Illustrative journey

```mermaid
flowchart TD
A[Manual rate or scheduled automatic refresh] --> B[Validate and activate rate]
B --> C[Calculate affected dynamic prices]
D[PATCH offer pricing] --> C
C --> E{Publication mode}
E -->|Automatic| F[Publish atomically]
E -->|Approval| G[Store pending proposal]
G --> H[GET pending]
H --> I{Owner decision}
I -->|Approve| J[Revalidate inputs]
J --> F
I -->|Reject| K[Audit and clear proposal]
F --> L[New checkout uses published price]
```

## Database dependencies

exchange_rates, currency_settings, business_settings, purchase_offers, audit_logs

## Design notes / acceptance checks

FX provider, freshness policy for pending prices, approval fingerprint and exact calculation inputs need implementation validation. No separate price revision table proposed.

## M3 implementation decision (owner-approved)

The proposed Pricing API endpoints are approved for M3. Pending proposals carry a deterministic SHA-256 fingerprint over a canonical, sorted snapshot of all price-affecting offer inputs, applicable business settings, exchange-rate identity/value/time/mode, and calculated price. Approval locks the offer and revalidates current inputs and automatic FX freshness in the same transaction; changed inputs require recalculation. Money uses Decimal and explicit NGN minor-unit rounding. Structured audit records preserve prior and new prices, calculation inputs, FX provenance, markup, actor, and timestamp as the MVP revision history. Price changes and audit records commit atomically. Manual FX overrides remain active until explicitly replaced. The automatic provider connection remains deferred until a source is configured; no fabricated rates are used.
