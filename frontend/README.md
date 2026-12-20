# SPH Market frontend

The frontend uses Next.js App Router, strict TypeScript, Tailwind CSS and local shadcn/ui style components. The backend is the sole authority for permissions, availability, pricing and payment state.

## Start locally

1. Start PostgreSQL with `docker compose up -d db` from the repository root. Ensure the development database and roles exist as described in `backend/CONTAINER.md`. From `backend/`, run `uv run alembic upgrade head` and `uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`.
2. In `backend/.env`, include the exact browser origin in `TRUSTED_ORIGINS`, for example `TRUSTED_ORIGINS='["http://localhost:3000"]'`. Use the same hostname when opening the frontend. Production must use the HTTPS frontend origin. The production Compose backend does not load `backend/.env`; configure its trusted origins in its deployment environment if using it instead.
3. In `frontend/`, copy `.env.example` to `.env.local` and set `API_ORIGIN` to the backend's internal HTTP origin (default `http://127.0.0.1:8000`).
4. Run `npm install && npm run dev`, then open `http://localhost:3000`.

The Next.js rewrite forwards `/api/*` to the backend, keeping the browser on one origin and preserving the backend refresh cookie's `/api/v1/auth` path. The browser sends its `Origin` header on auth POST requests; the backend must trust that exact origin. No provider secret belongs in `frontend/`. Behind a production reverse proxy, route `/api/*` to FastAPI and the remaining paths to Next.js, or configure `API_ORIGIN` to the private backend origin. Serve the browser origin over HTTPS so the Secure refresh cookie works.

Access tokens live only in the client runtime. A page reload restores the session by calling `/auth/refresh` with the HttpOnly cookie, then `/auth/me`. Concurrent refresh attempts share one promise. Safe reads retry once after refresh. Administrative edits require explicit resubmission. Image uploads can retry after an authentication rejection before the handler runs. The wizard also reuses an upload UUID on manual retry. Logging out clears local state immediately and calls backend logout to revoke the refresh session. If backend logout fails, the UI reports it.

The storefront uses `/`, `/shop`, `/shop/[slug]`, `/cart`, `/checkout`, `/my-orders`, `/orders/track`, `/payment/return` and contextual `/rollover-consent`. My Orders is separate from the staff orders route. Use the same hostname throughout checkout and the payment callback. Public requests disable staff auth. Browser storage keeps shopping selections, bounded public recently viewed slugs, an opaque retry identifier and a staff-session hint. Order proof and receipts stay out of storage.

See [the guest and receipt API contract](../docs/storefront-contract-addendum.md) before enabling payments. Configure the exact frontend origin in backend TRUSTED_ORIGINS, a strong JWT_SECRET, the payment callback and the worker. Install DejaVu Sans on the API host. The backend Dockerfile includes it. Optional public settings in the frontend example environment provide the pickup location, owner and bot WhatsApp numbers. See the [follow-up release notes](../docs/storefront-followup.md) for policy publication, staff routing, FX setup and receipt templates. Rebuild after changing them.

The admin interface includes dashboard, products and categories, inventory, procurement and MOQ campaigns, FX and offers, customers, orders, payments, refunds and rollovers, reports, notifications, staff and role visibility, business settings, owner audit logs, and current-user account management. `/rollover-consent` is the public proof-and-fingerprint consent page for a customer with the original order reference and phone number. Recharts is reserved until real backend data warrants a chart. All admin navigation destinations now have implemented pages.

Refund and rollover mutations require confirmation. Refund request creates the backend-calculated pending refund; approval sends that exact amount as `expected_amount`. A refund request is never replayed automatically after a 401. Rollover proposals use the selected destination campaign and offer; acceptance uses the public lookup response's fingerprint. The backend rechecks terms and applies credit only on completion. Reports use Africa/Lagos date bounds; order and financial CSV/XLSX downloads use the same bearer token and safe read refresh path as JSON requests. Account password change and logout-all clear the in-memory token and cached admin data after successful server invalidation.

Development output uses `.next-dev`, while production builds use `.next`. This keeps a running development server from losing vendor chunks when a production build runs. Restart the development server after changing `next.config.ts`; no generated output directory needs to be deleted.

## Backend limits visible in the interface

- Listing cards request each published product detail for its image and available offers. Public variants omit stock counts. Checkout confirms the available quantities, deadlines and payment terms.
- Order tracking, device history and staff order detail use server-calculated balances. A verified installment has its own receipt.
- Local development accepts mock checkout on localhost or 127.0.0.1. Use the Next development server, a development API with the mock provider, and a loopback rewrite. Choose an explicit simulated outcome. The browser still verifies it with the API.

- Completion remains subject to server-side payment and collection checks.
- Customer responses omit current WhatsApp consent. The editor can explicitly set consent while leaving it unchanged by default.
- Audit logs support pagination but no server-side entity filter. They can be browsed for pricing and stock history, but the interface cannot guarantee a complete targeted history without paging through records.
- Automatic FX refresh returns 503 when the provider is not configured. Backend preview and mutation responses remain the authority for stale-rate and publication checks.
- Refund creation has no read-only amount preview endpoint. The request response supplies the calculated eligible amount, policy percentage, policy snapshot and refund amount before approval.
- Admin rollover detail provides proposal terms, offered total, post-completion applied credit and allocation records. It does not provide a pre-completion credit/outstanding/excess preview or a definitive post-completion outstanding balance. The excess refund is a separate refund on the source order.
- Notification detail is the same masked summary as the list. Individual attempts, provider references and a customer-ID filter are not exposed. The UI filters by order ID, event and status, and distinguishes manual follow-up from provider delivery.
- Staff list has pagination but no server search, role or status filters. The backend supports only worker assignment and protects owner accounts. There are no custom role or permission editing endpoints.
- Audit logs have no server-side filters despite proposed documentation; the read-only page uses the implemented pagination and displays request IDs where present.
- The synthetic guest checkout was exercised through the Next rewrite against local FastAPI and disposable PostgreSQL. Provider delivery, R2 and production configuration require separate acceptance.

## Catalogue and sharing

Set `NEXT_PUBLIC_STOREFRONT_URL` to the canonical storefront origin before building (production example `https://www.sphmarket.com`). The server uses `API_ORIGIN` for public product metadata and the sitemap. It must be reachable from the Next.js runtime. No staff credentials are forwarded. Only published products appear in public results.

Set `R2_PUBLIC_BASE_URL` on the backend to a stable, publicly readable HTTPS base for the configured bucket. Upload credentials alone do not enable anonymous reads. Verify a cover URL from outside the staff session before sharing links. Signed URLs and private R2 API endpoints are unsuitable for persistent WhatsApp previews. The custom images domain is optional. No R2 secret belongs in the frontend.

The wizard saves records as each operation succeeds. Switching steps retains mounted inputs, and reopening loads persisted data. Unsaved inputs and files stay in memory. Bulk offers are atomic. Variant and price changes save individually, with partial results reported. In-stock shipping must be zero. Procurement shipping is added once per item after pricing. An inactive product with a deactivation audit entry is shown as inactive. Other unpublished products are drafts.

## Checks

Run `npm test`, `npm run typecheck`, `npm run lint`, and `npm run build` from `frontend/`.
