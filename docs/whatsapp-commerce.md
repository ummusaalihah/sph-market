# SPH Market WhatsApp commerce

## Operating boundaries

Keep live messaging off during development. Use only disposable synthetic data. The simulator creates real rows and actual reservations in its configured development database. Never point it at a shared customer database. No new service, broker or long-lived browser connection is needed.

### Product removal and policies

The owner approved the current checkout policies. The local configuration and example use 2026-12-21, the approval date, for publication. The wording is unchanged, including the privacy section’s review note. A later change to content or effective date changes the document version. The server requires fresh acceptance when versions change. Set the approved date explicitly in each target environment. Production still blocks checkout without an effective date.

After migration and permission provisioning, open Products and categories, choose Delete product and confirm. DELETE /api/v1/admin/products/{id} requires products.delete, granted to the owner by default. The service locks the product, marks it deleted, unpublishes it and records the actor and previous values in the audit log. A deleted product cannot be republished through status changes. Its slug, SKUs, variants, images, inventory records and historical references remain reserved. This follows the archive requirement in the database specification.

### Local startup

Create a separate local development database. The Compose database listens on loopback port 5433. Use the existing root environment with POSTGRES_PASSWORD and CONTAINER_DATABASE_URL set for Compose interpolation. For a fresh cluster only, run from the repository root.

```sh
docker compose up -d db
docker compose exec db createdb -U postgres sph_whatsapp_dev
docker compose exec db createuser -U postgres -P sph_market_test_user
docker compose exec db createdb -U postgres -O sph_market_test_user sph_market_test
```

Set these in backend/.env using local credentials, URL-encoded where necessary. Use different randomly generated values for each secret. Leave Meta, Paystack and R2 credentials empty. The JWT key must contain at least 32 bytes.

```dotenv
APP_ENV=development
DATABASE_URL=postgresql+asyncpg://postgres:<local-password>@127.0.0.1:5433/sph_whatsapp_dev
TEST_DATABASE_URL=postgresql+asyncpg://sph_market_test_user:<test-password>@127.0.0.1:5433/sph_market_test
JWT_SECRET=<random-local-key>
TRUSTED_ORIGINS=["http://localhost:3000"]
STOREFRONT_ORIGIN=http://localhost:3000
PAYSTACK_CALLBACK_URL=http://localhost:3000/payment/return
PAYMENT_PROVIDER=mock
NOTIFICATION_PROVIDER=mock
FX_PROVIDER=disabled
POLICY_EFFECTIVE_DATE=2026-12-21
WHATSAPP_RETENTION_ENABLED=false
WHATSAPP_SIMULATOR_ENABLED=true
WHATSAPP_BOT_ENABLED=false
WHATSAPP_TEMPLATES={}
WHATSAPP_AMOUNT_TEMPLATES=[]
WHATSAPP_DOCUMENT_TEMPLATES=[]
REVIEW_CHECKOUT_TERMS=true
RUN_EMBEDDED_WORKER=true
WORKER_IDLE_INTERVAL_SECONDS=2
```

Run in backend/. Bootstrap once only. Re-run provisioning after upgrades. The seed requires a development database ending in _dev. Install DejaVu Sans for local PDF generation.

```sh
uv sync
uv run alembic upgrade head
uv run alembic check
uv run python -m scripts.bootstrap_owner --full-name "Demo Owner" --username demo-owner --email owner@example.test
uv run python -m scripts.provision_permissions
uv run python -m scripts.seed_storefront_dev
uv run uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log
```

For standalone processing, set RUN_EMBEDDED_WORKER=false and run `uv run python -m app.worker` in another backend terminal. Both use the same operations. In frontend/.env.local set API_ORIGIN=http://127.0.0.1:8000, NEXT_PUBLIC_STOREFRONT_URL=http://localhost:3000 and NEXT_PUBLIC_WHATSAPP_SIMULATOR=true. Run `npm ci` then `npm run dev` in frontend/. Sign in as the synthetic owner at [Login](http://localhost:3000/login), then open the [simulator](http://localhost:3000/dev/whatsapp) and [inbox](http://localhost:3000/conversations). The simulator page returns 404 in production builds. The API requires a non-production environment, explicit enablement, both providers in mock mode and owner access.

### Components and data

The whatsapp package contains provider-independent Pydantic contracts in schemas, mappings in models, queue helpers in service, navigation in conversation, discovery in catalogue, handoff in cart, ownership checks in tracking, staff actions in inbox, Cloud API transport in meta, HTTP endpoints in router and durable execution in worker. Existing notifications handle approved templates, verified payment events and receipt uploads. Existing guest routes own checkout, payment, order actions and PDF authorization.

```mermaid
flowchart LR
 Simulator --> API[FastAPI] --> DB[(PostgreSQL)]
 Meta --> Webhook --> DB
 DB --> Worker --> Conversation --> Catalogue
 Conversation --> Quotes
 Conversation --> DB
 Worker --> Mock
 Worker --> Meta
 Inbox --> API
```

* fcd3dba44f4f creates whatsapp_conversations and whatsapp_messages. Conversation uniqueness covers provider, business identity and sender. Message uniqueness covers provider, business identity and external ID. Queue, history and activity indexes support bounded reads. The assigned user is a foreign key. Sender and recipient follow from the conversation and direction. No greeting creates a commercial customer.
* db5295e544e9 creates whatsapp_handoffs with digest primary key, conversation index and foreign key, device digest, cart snapshot, expiry and unique checkout key.
* d18f6236c461 adds business_settings.messaging JSONB for the owner’s automation switch, display name, welcome, handover, support hours and FAQ text. Existing settings permissions and audit records apply. Staff assignment, takeover, notes, replies and resolutions use the existing audit log.
* a327cea52224 adds a nullable order foreign key to handoffs and private binary data and media type to messages. History queries defer the binary column.
* d197d89f9d50 adds products.deleted_at for catalogue removal. Run migrations in sequence and refresh owner permissions before deploying the UI. Back up the database first. Downgrading loses archive markers and private attachments.

```mermaid
sequenceDiagram
 participant Source
 participant API
 participant DB
 participant Worker
 Source->>API: Synthetic request or signed event
 API->>DB: Lock conversation and insert unique message
 DB-->>API: Commit
 API-->>Source: Acknowledge
 Worker->>DB: Lock eligible conversation and earliest pending input
 Worker->>DB: Persist context, transition and replies together
```

Inputs include text, button and list IDs, images, documents and unsupported messages. Replies carry text, images, documents or menus. Menu IDs combine a persisted revision and option number. Text numbers select the current choices. Menu, Back, Cancel, Restart, Cart, Search, Track and Admin are available without buttons. Old interactive IDs are rejected. Only a confirmed removal, confirmed clear, simulator reset or completed purchase removes cart items.

```mermaid
stateDiagram-v2
 [*] --> Main
 Main --> Shop
 Main --> Track
 Main --> Help
 Shop --> Products
 Products --> Variants
 Variants --> Offers
 Offers --> Quantity
 Quantity --> Cart
 Cart --> Checkout
 Help --> Human
 Human --> Main: Resume
 Track --> Order: Proof accepted
```

```mermaid
flowchart LR
 Filter --> PublicCatalogue --> ActiveProduct --> Variant --> EligibleOffer
 EligibleOffer --> Quantity --> CalculateGroups
 CalculateGroups --> Cart
 CalculateGroups --> Retry
```

Stock, preorders and both group modes use public product reads and the order service. The initial fulfilment method is pickup, matching the storefront. Cart entries are offer IDs and quantities. Quotes and final locked validation stay in orders. No inventory is reserved by browsing or by claiming a link.

```mermaid
sequenceDiagram
 participant Chat
 participant Browser
 participant Guest
 participant Orders
 Chat->>Browser: Ten-minute opaque fragment
 Browser->>Guest: Explicit Review cart and guest cookie
 Guest->>Orders: Requote stored items
 Browser->>Guest: Consent, selected groups, token and idempotency key
 Guest->>Orders: Lock transfer and validate quote
 Orders->>Orders: Create, reserve, consume and remove selected lines atomically
 Orders-->>Browser: Existing payment flow
```

The link is a bearer capability until claimed. It has 32 random bytes and is sent in the URL fragment. GET cannot consume it. The first explicit claim binds it to the HttpOnly guest device. A fresh link supersedes the prior link. The token digest is stored on the transfer, while the delivery transcript contains the link. Staff history redacts generated checkout links. Live checkout additionally matches the sender phone. Web idempotency scope is preserved for lost-response recovery, and the order records whatsapp as source. An expired or changed cart requires a fresh review. The browser cart remains separate.

```mermaid
flowchart LR
 Checkout --> Payment --> Verification --> Reconciliation
 Reconciliation --> NotificationOutbox --> Consent --> ApprovedTemplate
 Reconciliation --> Receipt --> PrivateGuestDownload
```

Track requires the full order reference. Meta also requires the signed sender to match the order phone. Synthetic chats require a matching consumed transfer and checkout result. Historical orders are never listed by phone. Up to five recently verified references are selectable for 15 minutes, with ownership checked again. When appropriate, a one-use link to /orders/track expires after ten minutes. It requires explicit review on the checkout device and a valid guest cookie. Opening a link alone cannot start a payment. Payment amount and eligibility are checked again through the existing payment service. My Orders uses the existing 24-hour device proof. Other devices require reference and phone. Additional payments, receipts and eligible rollover actions use these protected pages. The bot has no refund approval or payment-credit operation. A screenshot is an attachment only. A verified payment may precede PDF generation, so retry receipt download from My Orders.

```mermaid
flowchart LR
 Request --> Human --> Assignment --> Takeover --> Reply
 Human --> Notes[Private notes]
 Reply --> Resume --> Bot
 Reply --> Resolve
```

The human mode pauses automation and suppresses queued bot work. A request already accepted by a provider cannot be recalled. Notes never enter the outbound queue. Custom requests collect free-form optional specifications and follow-up reference attachments. Staff decide whether to use existing manual ordering. Settings can pause automation without disabling transactional notifications. The owner can also pause individual notification events. Paused sends go to review with paused_by_owner and require deliberate retry after re-enabling. Consent and template checks still apply. FAQ topics include ordering, availability, preorders, group purchases, minimum payments, payment methods, pickup, refunds, batch changes, custom requests and support.

### HTTP surface

All paths below follow /api/v1. Use JSON except for the challenge and private files. The application OpenAPI schema is available locally at /docs. Staff requests use bearer authentication. Owner and worker receive conversations.read and conversations.respond. Owner also receives conversations.assign and conversations.simulate. Staff writes and simulator controls share 60 requests per user per minute. Conversation JSON requests are limited to 32 KiB. Raw simulator files are limited to 5 MiB. API errors include 401, 403, 404, 409, 413, 422 and 429. A 409 during staff reply can indicate an expired window or competing assignment.

| Method and path | Request and response |
|---|---|
| GET /dev/whatsapp/conversations | offset, 20 summaries with ID, name, mode, state, assigned, reason, flags and activity |
| POST /dev/whatsapp/attachments/{sender}/{key} | Raw JPEG, PNG or PDF with matching content type and a UUID idempotency key. Returns conversation ID |
| GET /dev/whatsapp/conversations/{id}/media/{mid} | Authorized private simulator download within seven days |
| POST /guest/whatsapp/order | Single-use token in JSON, existing guest origin and device proof. Returns a fresh order summary |
| POST /dev/whatsapp/messages | sender matching demo- plus alphanumerics, underscores or hyphens, UUID key, content with kind and text, optional delay 0–120 seconds and fail flag. Returns conversation ID. Reuse the key to simulate duplicates |
| GET /dev/whatsapp/conversations/{id} | Optional before message ID. Returns summary and up to 50 chronological messages with content, status, transition, IDs, timestamp, attempts and error |
| POST /dev/whatsapp/conversations/{id}/{action} | expire, outage, read, retry or reset. Returns updated summary. Reset retains history |
| GET /admin/conversations | offset, search and view of all, mine, unread, waiting, active or resolved. Returns up to 20 summaries with latest inbound preview |
| GET /admin/conversations/agents | Owner assignment choices, up to 100 active responders |
| GET /admin/conversations/{id} | Same history shape plus internal notes |
| GET /admin/conversations/{id}/media/{mid} | Authorized private inbound Meta attachment, no-store, up to 5 MiB |
| POST /admin/conversations/{id} | action of read, takeover, assign, reply, note, resume or resolve. Optional assigned UUID or null, required text for note and reply. Returns summary |
| POST /guest/whatsapp | Existing origin, X-SPH-Guest and device protection, token body. Returns current storefront cart lines. Uses guest rate limits |
| POST /guest/whatsapp/checkout | transfer containing token and payload containing existing OrderRequest. Returns the standard created orders |
| GET or POST /webhooks/whatsapp | Subscribe challenge or HMAC-signed raw JSON, 64 KiB maximum. Returns plain challenge or accepted true. Unknown status IDs return 503 for retry |

### Reliability and privacy

```mermaid
flowchart LR
 Pending --> Claim
 Claim --> Transaction
 Transaction --> Commit
 Transaction --> Rollback --> Pending
 Claim --> Sending
 Sending --> Accepted --> Delivered --> Read
 Sending --> RateLimit --> Backoff --> Pending
 Sending --> Uncertain[Ambiguous or expired send lease] --> Review
```

Each worker iteration processes one chat job. A transaction lock protects input processing. Outbound claims commit before HTTP. The two-minute sending lease recovers to ambiguous review, never an automatic resend. Definite connection failures and rate limits use bounded backoff up to five attempts. The notification worker retains its own recovery policy. Never manually resend an ambiguous message without checking provider evidence. Logs include internal message IDs and states. Use protected history and worker logs for failures. Render suspension can delay callbacks, wake-up, retries and responses. A sleeping instance cannot guarantee timely availability. Do not add keep-alive traffic.

Do not log webhook query strings, credentials, links, private media, reference numbers or full messages. Keep access logs off or redact the verification query at every proxy. Customer media is requested on demand by provider ID through a fixed Graph host and checked download host, without redirects. No public bucket or automatic customer URL fetching is used. Treat all attachments as untrusted. Proposed operational retention is 30 days for resolved conversation content, seven days for attachment access and expiry plus one day for unused transfers. Apply the owner's approved retention and legal holds before enabling production. WHATSAPP_RETENTION_ENABLED defaults to false. When enabled the worker clears expired link content, removes private media and redacts resolved messages in batches of up to 100, and removes up to 100 expired non-checkout grants per pass. It does not delete chat identities or consumed checkout records. Media access expires even when automated cleanup is off. The provider controls its own media retention. Retain deduplication keys, audit, order and payment evidence independently.

The owner can inspect GET /api/v1/admin/conversations/diagnostics with audit_logs.read plus inbox access for queue depth, oldest pending timestamp, review count, unassigned requests, configured channel and embedded worker state. This reports configuration, not a connectivity probe. Check standalone process logs separately.

## Meta onboarding and deployment

1. Obtain owner approval for a dedicated business sender. Do not connect the existing group or primary personal number. Confirm business portfolio ownership, developer app, WhatsApp product, WABA ID, supported number, display name, verification status and any account-specific coexistence constraints directly with Meta.
2. Set up a least-privileged system user for the correct assets. Verify whatsapp_business_messaging for sending and whatsapp_business_management where needed for asset or template administration. Keep WHATSAPP_ACCESS_TOKEN, WHATSAPP_APP_SECRET and an independent high-entropy WHATSAPP_VERIFY_TOKEN in the backend secret store. Set WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_BUSINESS_ACCOUNT_ID, WHATSAPP_API_VERSION and an HTTPS STOREFRONT_ORIGIN. Check that the configured Graph version is supported for this app. The repository version is inherited, not certified by this implementation.
3. Keep WHATSAPP_BOT_ENABLED=false, WHATSAPP_SIMULATOR_ENABLED=false and NOTIFICATION_PROVIDER=disabled during staging setup. Never use the mock provider in production. Build the frontend without NEXT_PUBLIC_WHATSAPP_SIMULATOR. Set API_ORIGIN to the intended backend. Use APP_ENV=production, trusted origins, secure cookies, private receipt storage, reviewed checkout policies and the application's approved production payment configuration.
4. Run migrations and provision permissions once before deploying the corresponding API and worker code. On Render use the existing backend container and either embedded processing or the existing standalone command. On Vercel build frontend/ with the same-origin API rewrite. Confirm HTTPS, secrets redaction, request limits, database backups, monitoring, rollback and worker readiness.
5. Register the HTTPS callback ending in /api/v1/webhooks/whatsapp and matching verify token. Subscribe the correct app and WABA to messages, including statuses. Verify the challenge, raw-body X-Hub-Signature-256, business account and phone identity. Confirm provider retry behavior on unknown status IDs. The off switch disables conversational ingestion. Existing M8 consent and delivery webhooks remain independent.
6. Obtain approval for each utility template and language (default en_US). For reference-only templates use order_received, order_ready, order_cancelled, refund_confirmed, moq_unsuccessful and moq_rollover_confirmed. These cover order creation, pickup, cancellation, refund, failed group qualification and confirmed rollover respectively. batch_schedule_changed takes order reference, new closing time and estimated arrival. payment_confirmed and balance_payment_confirmed take the order reference, with credited amount and balance at issue for approved amount variants. The optional PDF header uses the same receipt as the guest API. Map only confirmed event names to matching approved names in WHATSAPP_TEMPLATES. Set WHATSAPP_AMOUNT_TEMPLATES and WHATSAPP_DOCUMENT_TEMPLATES only for the corresponding approved payment variants. Configuration alone is no evidence of approval.
7. Verify opt-in records, STOP and START SPH UPDATES behavior, privacy notices, permitted recipients, template language and 24-hour service-window restrictions. Free-form messages outside that window are suppressed. Only the consent-checked transactional outbox can use templates. Never auto-resubmit disputed payments or ambiguous sends.
8. With separate authorization, verify a Meta test recipient and provider connectivity using isolated staging, NOTIFICATION_PROVIDER=meta and WHATSAPP_BOT_ENABLED=true. Confirm text, reply buttons, lists, media, statuses, timing, opt-out, callbacks and signatures. Check live limits against current Cloud API documentation before rollout. Provisional validation caps text at 4096 characters, interactive body at 1024, three reply buttons with 20-character captions, ten list entries with 24-character titles and 72-character descriptions. Check [Meta webhook documentation](https://developers.facebook.com/docs/graph-api/webhooks/getting-started/) and [WhatsApp Business Platform documentation](https://developers.facebook.com/documentation/business-messaging/whatsapp/). The [official Cloud API collection](https://www.postman.com/meta/whatsapp-business-platform/documentation/wlk6lh4/whatsapp-cloud-api) and [legacy interactive guide](https://developers.facebook.com/docs/whatsapp/guides/interactive-messages) are reference material. Current Cloud interactive-limit pages were unavailable during verification. Recheck the limits before activation.
9. Enable production only after owner approval, verified monitoring and successful staging. Monitor oldest queued work, delivery failures, rate limits, webhook latency, worker errors and handover backlog. Disable the conversational switch and restart workers to halt sends. Disable notification delivery separately if needed. Do not discard pending jobs during rollback.

## Test procedure

Run `uv run pytest -q`, `uv run ruff check .` and `uv run ruff format --check .` from backend/. Keep the fixture database empty and separate from the migrated development database. Run `npm test`, `npm run typecheck`, `npm run lint` and `npm run build` from frontend/. Run `git diff --check` and `git status --short` at the root.

For each browser journey select New, send Hi, choose Browse products and use a fresh synthetic customer. In checkout, use only fake details, review policies after any change in payment selection, and choose successful on the local mock page. Stop if a live payment page appears.

| Journey | Steps and expected result |
|---|---|
| A | Available now → Demo Everyday Tote → Olive → Available now → 1 → View cart → Review checkout. Open the link, press Review cart, consent and pay. Open View receipt and download PDF. Type Track and paste the order reference in the same conversation. Check the amount remaining. |
| B | Choose Preorders → Demo Travel Flask → Standard → Preorder. Check deadline, estimate and deposit. Pay the minimum, open the receipt, then Pay balance. Verify two receipts and the updated balance. |
| C | Choose Group purchases → Demo Desk Organizer → Compact → Group purchase. Review the target, pay and track. Verify qualification using procurement records. A single contribution does not establish group success. |
| D | Add a tote, Continue shopping and add two preorder flasks. Review two groups, deselect the next batch, agree again and pay for stock. Type Cart to verify both flasks remain. |
| E | Help → Request a product. Send specifications and attach Image from Diagnostics. In Conversations select the same identity, assign the owner and take over. Send a private note and reply. Check the simulator sees only the reply. Resume or resolve and send Hi. |
| F | Use Duplicate, Delay 20s, Fail reply and outage. Restart the API or standalone worker before delayed work is due. Restore connectivity, retry failed mock replies and reopen the chat. Inspect IDs and the cart for duplicates. |
| G | Request Admin, take over and use expire in Diagnostics. A staff reply must be refused. Check missing consent/template in Notifications. With a consenting synthetic buyer and mock template configured, review an eligible verified payment update. Send a fresh customer message and confirm replies resume. |

## Implementation report

The implementation uses the existing async FastAPI modular monolith, PostgreSQL, Alembic and SQLAlchemy. It adds a conversation worker operation and optional retention job, reuses the Next.js staff session and storefront checkout, and keeps Paystack reconciliation and R2 receipt handling in their original modules. The storefront cart is local to the browser, so a separate server-side chat cart and a device-bound transfer record are necessary. Render and Vercel are deployment targets from the brief. Their active infrastructure and secrets were not inspected.

| Milestone | Status | Evidence and limitations |
|---|---|---|
| W1 | Complete | Persistent simulator, isolated sender namespace, validated uploads, private downloads, history, PDF preview and diagnostics. |
| W2 | Complete | Persistent revisioned choices, command navigation, rejection of stale IDs, deduplication, transactional concurrency, handover and messaging window checks. |
| W3 | Complete | Public catalogue queries, active categories, name search, eligible variants and offers, photos, pagination and quantity validation. The existing search is limited to product names. |
| W4 | Complete | Cart edits, confirmed deletion, quote refresh, grouped pickup checkout, explicit device claim, source attribution and replay protection. The existing checkout supplies the detailed amount due later and split selection. |
| W5 | Complete | Verified recent orders, device-protected single-use review links, additional payments, refund and rollover information, receipt preview and download. |
| W6 | Complete | Permissioned inbox, assignment, notes, takeover, support, custom requests, audit, related order links for users with orders.read and owner reply preferences. FAQ menu, provider status and notification preferences are available. Template mapping remains deployment configuration. |
| W7 | Offline work complete | Signed ingestion, Cloud transport, monotonic statuses, protected media retrieval, timeout and retry classification tested with mocks. PDF upload and templates reuse M8. No live recipient, provider-side limit certification, group connection, template approval or production deployment. |

### File inventory

Paths are relative to the repository root.

**Added**
- backend/app/modules/whatsapp/ with __init__.py, cart.py, catalogue.py, conversation.py, inbox.py, meta.py, models.py, retention.py, router.py, schemas.py, service.py, tracking.py and worker.py
- backend/migrations/versions/fcd3dba44f4f_whatsapp_conversations.py, db5295e544e9_whatsapp_handoffs.py, d18f6236c461_whatsapp_preferences.py, a327cea52224_whatsapp_media.py and d197d89f9d50_product_archival.py
- backend/tests/integration/test_whatsapp.py, test_whatsapp_meta.py and test_whatsapp_extensions.py
- frontend/src/app/(admin)/conversations/page.tsx and frontend/src/app/dev/whatsapp/page.tsx
- frontend/src/features/admin/conversations.tsx, conversations.test.tsx and messaging-settings.tsx
- docs/whatsapp-commerce.md

**Modified**
- backend/.env.example, backend/app/api.py, backend/app/core/config.py, backend/app/core/logging.py, backend/app/db/models.py and backend/app/worker.py
- backend/app/modules/catalogue/models.py, permissions.py, router.py and service.py
- backend/tests/unit/test_migration_infrastructure.py (authorized table inventory only)
- backend/app/modules/notifications/permissions.py, webhook_router.py and worker.py
- backend/app/modules/orders/guest_router.py and service.py
- backend/app/modules/settings/models.py, router.py and schemas.py
- frontend/.env.example, frontend/src/app/(store)/checkout/page.tsx, frontend/src/app/(store)/orders/track/page.tsx, frontend/src/features/admin/catalogue.tsx, frontend/src/features/admin/settings.tsx, frontend/src/features/navigation/items.ts and frontend/src/features/storefront/discovery.tsx (accessible custom-request destination, existing visible wording preserved)
- docs/README.md

### Verification record

All commerce exercises used private PostgreSQL databases with synthetic data and mock payments. The development browser used Chromium with requests restricted to the local frontend. No real messages, payments, refunds, commits, pushes or deployments were made.

- A, B and C reached mock payment, downloaded a PDF with a valid PDF header and returned to verified tracking. B paid the outstanding balance and displayed two receipts. For C, a separate read-only call to campaign_progress confirmed one qualifying unit against a target of ten and no threshold success. The first group run stopped before submission when the agreement control refreshed. The repeat completed after waiting for the final quote.
- D selected only the stock group, verified its mock payment and receipt and confirmed that the two preorder units remained in the conversation cart.
- E submitted specifications, uploaded a private PNG, verified its downloaded bytes, assigned and took over the thread, verified staff delivery, resumed and resolved. The simulator did not display the private staff note. A 390-pixel mobile viewport also exercised the FAQ and upload controls.
- F duplicated the quantity message, simulated an outage, delayed the next input and restarted the local API and embedded worker. The reopened conversation recovered the original quantity and cart. Crash handling of ambiguous sends was exercised separately.
- G observed HTTP 409 for an expired staff reply and verified successful delivery after a fresh message. A fresh synthetic buyer opted in, the window expired before mock payment verification, and the browser displayed a payment template with the credited amount and balance. The first attempt reached the public guest-session rate limit. The successful run used a fresh synthetic database, with the same limits. Live template eligibility was not tested.
- Chromium verified the inline PDF preview, downloaded its PDF, reopened a recent verified order and displayed the related order link. The owner cancelled and then confirmed deletion of a disposable product and verified removal after reload. The terms page displayed the effective date. No mobile device, external R2 bucket, Render or Vercel instance was used.

### Outstanding decisions

Keep production disabled pending the dedicated sender, operational retention settings, access grants and release checklist. Review simulator test database isolation and template consent before rollout. The optional retention schedule is disabled by default and requires a separate operational decision. The implementation does not provide an antivirus scanner, a live delivery SLA or an independent worker heartbeat for standalone workers. Do not open untrusted files outside an isolated viewer. Provider error events are deduplicated by signed body and stored as numeric codes in the audit log. An already dispatched send may complete after takeover. Review any ambiguous sends before intervening.

The two exact migration inventory assertions share EXPECTED_TABLES. The authorized update adds order_costs, whatsapp_conversations, whatsapp_messages and whatsapp_handoffs. No fixture or assertion was relaxed.

### Verification commands and results

- Backend `uv sync`, `uv run alembic upgrade head` and `uv run alembic check` succeeded on a private PostgreSQL 18 cluster. The test role used sph_market_test, separate from the migrated synthetic database. No pending migration operations were detected.
- Backend `uv run ruff check .` passed. `uv run ruff format --check .` reported 57 files. Each of the same 57 files also failed a format check on its HEAD contents. The new WhatsApp package, migrations and tests passed targeted formatting.
- Frontend `npm test` passed 92 tests in 30 files on the final run. An earlier run under concurrent browser and database load had seven failures. The owner-contact link now includes its destination in its accessible name. The other failures cleared when the suite ran separately, without timeout or fixture changes. `npm run typecheck`, `npm run lint` and `npm run build` all succeeded. The production route metadata recorded HTTP 404 for /dev/whatsapp.
- Root `git diff --check` passed. `git status --short` showed the implementation and documentation inventory above. All previously approved tests were preserved.
- Final backend `uv run pytest -q` completed with 319 passed, including both exact inventory checks. All 28 new backend tests passed. Local development services use only synthetic databases, local files and mock providers.
