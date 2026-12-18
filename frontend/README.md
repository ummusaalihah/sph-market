# SPH Market frontend

The frontend uses Next.js App Router, strict TypeScript, Tailwind CSS and local shadcn/ui style components. The backend is the sole authority for permissions, availability, pricing and payment state.

## Start locally

1. Start PostgreSQL with `docker compose up -d db` from the repository root. Ensure the development database and roles exist as described in `backend/CONTAINER.md`. From `backend/`, run `uv run alembic upgrade head` and `uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
2. In `backend/.env`, include the exact browser origin in `TRUSTED_ORIGINS`, for example `TRUSTED_ORIGINS='["http://localhost:3000"]'`. Use the same hostname when opening the frontend. Production must use the HTTPS frontend origin. The production Compose backend does not load `backend/.env`; configure its trusted origins in its deployment environment if using it instead.
3. In `frontend/`, copy `.env.example` to `.env.local` and set `API_ORIGIN` to the backend's internal HTTP origin (default `http://127.0.0.1:8000`).
4. Run `npm install && npm run dev`, then open `http://localhost:3000`.

The Next.js rewrite forwards `/api/*` to the backend, keeping the browser on one origin and preserving the backend refresh cookie's `/api/v1/auth` path. The browser sends its `Origin` header on auth POST requests; the backend must trust that exact origin. No provider secret belongs in `frontend/`. Behind a production reverse proxy, route `/api/*` to FastAPI and the remaining paths to Next.js, or configure `API_ORIGIN` to the private backend origin. Serve the browser origin over HTTPS so the Secure refresh cookie works.

Access tokens live only in the client runtime. A page reload restores the session by calling `/auth/refresh` with the HttpOnly cookie, then `/auth/me`. Concurrent refresh attempts share one promise. Safe reads retry once after refresh; writes are never replayed automatically. Logging out clears local state immediately and calls backend logout to revoke the refresh session. If backend logout fails, the UI reports it.

The public storefront uses `/`, `/shop`, `/shop/[slug]`, `/cart`, `/checkout`, `/orders/track`, `/payment/return` and `/rollover-consent`. The cart stores only product and offer selections in localStorage. Checkout requests a fresh backend quote, lets the guest select independent purchase groups, and sends a stable idempotency key for an identical order submission. Payment initialization is per order; a redirect or mock checkout URL never counts as payment success. The return page asks for order proof and verifies with the backend. Public routes use `auth: false` and do not mount staff session restoration.

The admin interface includes dashboard, products and categories, inventory, procurement and MOQ campaigns, FX and offers, customers, orders, payments, refunds and rollovers, reports, notifications, staff and role visibility, business settings, owner audit logs, and current-user account management. `/rollover-consent` is the public proof-and-fingerprint consent page for a customer with the original order reference and phone number. Recharts is reserved until real backend data warrants a chart. All admin navigation destinations now have implemented pages.

Refund and rollover mutations require confirmation. Refund request creates the backend-calculated pending refund; approval sends that exact amount as `expected_amount`. A refund request is never replayed automatically after a 401. Rollover proposals use the selected destination campaign and offer; acceptance uses the public lookup response's fingerprint. The backend rechecks terms and applies credit only on completion. Reports use Africa/Lagos date bounds; order and financial CSV/XLSX downloads use the same bearer token and safe read refresh path as JSON requests. Account password change and logout-all clear the in-memory token and cached admin data after successful server invalidation.

Development output uses `.next-dev`, while production builds use `.next`. This keeps a running development server from losing vendor chunks when a production build runs. Restart the development server after changing `next.config.ts`; no generated output directory needs to be deleted.

## Backend limits visible in the interface

- Public product listing returns no images, offers or prices. Cards request each published product detail to show its image and lowest available offer; a large catalogue will cause one detail request per visible card. Public variants omit stock counts, and public offer detail omits campaign target/mode/deadline and batch closing time. The UI does not claim numeric stock or a specific MOQ campaign mode/deadline. A checkout quote supplies eligible purchase grouping, shipping method and expected arrival when available.
- `POST /orders/track` currently hardcodes `paid_amount` to `0.00` and `outstanding_balance` to the order total, even after payment. The tracking UI does not display those fields as actual balances. A guest can verify a known payment reference through `POST /payments/verify` to see provider-checked paid and outstanding amounts. There is no guest endpoint to list payment attempts or retrieve an accurate balance without a payment reference; this limits additional-payment guidance.
- The backend payment initializer returns a `mock://` URL in local development. The browser cannot open it as a real checkout. The UI keeps the attempt pending and offers verification; a development fixture must set the mock provider outcome. Production Paystack must configure a callback to `/payment/return` so its reference reaches the verification form. Order reference and phone are entered again and are never placed in a shareable return URL.

- Admin order detail does not return a paid amount, outstanding balance or version. Completion is submitted only for READY orders; the backend rejects completion if payment is outstanding. The bulk-status endpoint requires versions that the admin order responses do not provide, so bulk updates are not exposed.
- Admin payments have no order-ID filter or dedicated order payment-history endpoint. The payments page explains that browsing a page of attempts cannot provide a complete per-order view.
- The admin catalogue has no image-list endpoint. Existing image references can be shown for published products via the public product detail, but unpublished product images cannot be enumerated.
- Customer responses omit current WhatsApp consent. The editor can explicitly set consent while leaving it unchanged by default.
- Audit logs support pagination but no server-side entity filter. They can be browsed for pricing and stock history, but the interface cannot guarantee a complete targeted history without paging through records.
- Automatic FX refresh returns 503 when the provider is not configured. Backend preview and mutation responses remain the authority for stale-rate and publication checks.
- Refund creation has no read-only amount preview endpoint. The request response supplies the calculated eligible amount, policy percentage, policy snapshot and refund amount before approval.
- Admin rollover detail provides proposal terms, offered total, post-completion applied credit and allocation records. It does not provide a pre-completion credit/outstanding/excess preview or a definitive post-completion outstanding balance. The excess refund is a separate refund on the source order.
- Notification detail is the same masked summary as the list. Individual attempts, provider references and a customer-ID filter are not exposed. The UI filters by order ID, event and status, and distinguishes manual follow-up from provider delivery.
- Staff list has pagination but no server search, role or status filters. The backend supports only worker assignment and protects owner accounts. There are no custom role or permission editing endpoints.
- Audit logs have no server-side filters despite proposed documentation; the read-only page uses the implemented pagination and displays request IDs where present.
- The frontend browser checks use a disposable local contract mock. Live backend credentials and trusted origin configuration were unavailable for an end-to-end authenticated check; no real refund, payment, rollover or notification mutation was executed.

## Checks

Run `npm test`, `npm run typecheck`, `npm run lint`, and `npm run build` from `frontend/`.
