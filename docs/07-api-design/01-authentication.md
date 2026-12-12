# Authentication API design

Version 0.1 | 2026-12-11 | Proposed API specification

[Master API reference](README.md)

## 1. Objective and scope

Authenticate owner and staff accounts, maintain revocable multi-device sessions and provide identity and permissions to the administrative frontend. Customers remain guests for the MVP. Staff creation and administrative password resets belong to Users & RBAC; public registration is excluded.

Base path: `/api/v1/auth`. All bodies are JSON unless specified. All production traffic uses HTTPS. Access tokens use the Authorization: Bearer header; refresh tokens use a Secure, HttpOnly cookie. Responses containing tokens use Cache-Control: no-store.

## 2. Endpoints

| ID | Method | Path (relative to base) | Access | Success |
|---|---|---|---|---|
| AUTH-01 | POST | /login | Public, rate limited | 200 |
| AUTH-02 | POST | /refresh | Valid refresh cookie | 200 |
| AUTH-03 | POST | /logout | Refresh cookie when available | 204 |
| AUTH-04 | POST | /logout-all | Authenticated staff | 204 |
| AUTH-05 | GET | /me | Authenticated staff | 200 |
| AUTH-06 | POST | /change-password | Authenticated staff | 204 |

## 3. Endpoint specifications and journeys

### AUTH-01: Login

`POST /api/v1/auth/login`

| Input field | Type | Constraint |
|---|---|---|
| identifier | string | Required; username or email |
| password | string | Required |

| Output field | Type | Purpose |
|---|---|---|
| access_token | string | Signed JWT |
| token_type | string | Bearer |
| expires_in | integer | Lifetime in seconds |

A successful response sets a refresh cookie. Normalize identifier for lookup, do not alter the password. Resolve username/email ambiguity by disallowing email-shaped usernames (proposed). Return generic invalid-credentials responses, including inactive accounts. Hash new passwords with Argon2id. Create session, update last_login_at and record successful login audit in a transaction. Failed attempts are rate-limited and logged without credentials.

Errors: 401 invalid credentials; 422 invalid request; 429 rate limit; 503 unavailable dependency.

```mermaid
flowchart TD
    A[Staff enters credentials] --> B[POST /auth/login]
    B --> C[Validate and rate limit]
    C --> D[Lookup user and verify password]
    D --> E{Valid and active?}
    E -->|No| F[401 generic error]
    E -->|Yes| G[Create session and token pair]
    G --> H[Store hash, last login and audit atomically]
    H --> I[200 access token and refresh cookie]
    I --> J[GET /auth/me]
```

### AUTH-02: Refresh

`POST /api/v1/auth/refresh`

Input: refresh cookie; no body required. Output: same token response as login and replacement cookie.

Hash supplied token, lookup record, lock the user/session, verify account and token state, rotate atomically. Keep session_id stable. Record replacement link; retain consumed token hashes for reuse detection. If a rotated token is presented again, revoke the affected session and commit that revocation before returning 401. Expired, unknown or revoked tokens cannot refresh. Frontend should coordinate refresh calls across tabs to avoid benign concurrent reuse; exact concurrency behaviour must be tested.

Errors: 401 missing/invalid/expired/reused refresh token; 403 failed CSRF/origin checks; 429 rate limit; 503 unavailable dependency.

```mermaid
flowchart TD
    A[Access token expires] --> B[POST /auth/refresh]
    B --> C[Read cookie and validate request origin]
    C --> D[Hash token and lock session]
    D --> E{Token state and active user}
    E -->|Valid| F[Revoke old token and store replacement]
    F --> G[Commit rotation]
    G --> H[200 new token pair]
    H --> I[Retry original request once if safe]
    E -->|Rotated token reused| J[Revoke session and commit]
    J --> K[401 clear cookie and sign in]
    E -->|Invalid or expired| K
```

### AUTH-03: Logout

`POST /api/v1/auth/logout`

Input: current refresh cookie when available. Output: 204 No Content; clear cookie with matching scope. Revoke the entire identified session, not other sessions. Existing access tokens for that session stop working when protected requests check session validity. Treat absent or already invalid cookies idempotently; do not revoke unrelated sessions. If database revocation fails, return a failure rather than claim server-side logout succeeded.

Errors: 403 failed CSRF/origin checks; 503 unavailable dependency.

```mermaid
flowchart TD
    A[Staff chooses logout] --> B[POST /auth/logout]
    B --> C[Validate origin and identify session]
    C --> D[Revoke identified session if valid]
    D --> E[Commit audit and revocation]
    E --> F[204 clear cookie]
    F --> G[Discard access token and return to login]
```

### AUTH-04: Logout all sessions

`POST /api/v1/auth/logout-all`

Input: valid access token; no body. Output: 204 No Content; clear refresh cookie. Lock user, revoke all sessions and increment token_version atomically with audit record. All previously issued access tokens fail validation on subsequent requests. Return 401 for invalid credentials; 503 for dependency failure.

```mermaid
flowchart TD
    A[Staff selects logout all] --> B[POST /auth/logout-all]
    B --> C[Validate access token and session]
    C --> D[Lock user]
    D --> E[Revoke all refresh tokens and increment token_version]
    E --> F[Commit audit and changes]
    F --> G[204 clear cookie]
    G --> H[All devices require login on next protected request]
```

### AUTH-05: Current user

`GET /api/v1/auth/me`

Input: valid access token.

| Output field | Type |
|---|---|
| id | UUID |
| full_name | string |
| username | string |
| email | string |
| role | string |
| permissions | array of strings |

Return only safe profile fields and current permissions. Backend permissions remain authoritative; do not trust frontend permission checks. Errors: 401 invalid/expired/revoked credentials; 503 unavailable dependency.

```mermaid
flowchart TD
    A[GET /auth/me] --> B[Validate JWT and active session]
    B --> C[Load active user and current role]
    C --> D[Load permissions]
    D --> E[200 safe profile and permissions]
    E --> F[Frontend renders authorized interface]
```

### AUTH-06: Change password

`POST /api/v1/auth/change-password`

| Input field | Type | Constraint |
|---|---|---|
| current_password | string | Required |
| new_password | string | Required; password policy applies |

Output: 204 No Content; clear refresh cookie. Require current password verification and rate limiting; hash new password; update password_changed_at; increment token_version; revoke all sessions; audit atomically. User must log in again. Never include passwords in responses or audit records.

Errors: 401 invalid session or current password; 422 new password invalid; 429 rate limit; 503 unavailable dependency.

```mermaid
flowchart TD
    A[POST /auth/change-password] --> B[Authenticate and rate limit]
    B --> C[Verify current password]
    C --> D{Correct?}
    D -->|No| E[Reject request]
    D -->|Yes| F[Validate and hash new password]
    F --> G[Update password and increment token_version]
    G --> H[Revoke all sessions and write audit]
    H --> I[Commit and return 204]
    I --> J[Require fresh login]
```

## 4. Overall authentication journey

```mermaid
flowchart TD
    A[Login page] --> B[POST /auth/login]
    B --> C[GET /auth/me]
    C --> D[Admin dashboard]
    D --> E[Protected API request]
    E --> F{Token and session valid?}
    F -->|Yes| G{Permission granted?}
    G -->|Yes| H[Execute business operation]
    G -->|No| I[403 Forbidden]
    F -->|No| J[POST /auth/refresh]
    J --> K{Refresh successful?}
    K -->|Yes| E
    K -->|No| A
    D --> L[POST /auth/logout]
    D --> M[POST /auth/logout-all]
    D --> N[POST /auth/change-password]
    L --> A
    M --> A
    N --> A
```

## 5. Security and session rules

| Setting | Proposed value |
|---|---|
| Access token lifetime | 15 minutes |
| Refresh token lifetime | 7 days; proposed rolling expiry on rotation |
| Password hashing | Argon2id |
| Refresh token | High-entropy opaque random value; SHA-256 hash persisted |
| Rotation | On every successful refresh |
| Multiple sessions | Allowed |
| Access token storage | Frontend memory; refresh cookie in browser |
| Cookie | Secure, HttpOnly, SameSite=Lax for same-site deployment; no broad Domain attribute |
| Rate limiting | Login, refresh and password-change endpoints |
| Permission checks | Current permissions on every relevant protected request |

JWT claims include sub (user ID), sid (session ID), token_version, iat, exp, issuer and audience. Use explicit algorithm allowlist, signature validation and expected issuer/audience. Check user active status, token_version and presence of a live unrevoked refresh token for the session. Access tokens are not an independently authoritative source of roles or permissions.

Enforce trusted Origin/CSRF controls for cookie-based endpoints, including login and logout; configure credentialed CORS only for exact trusted frontend origins if needed. Cookie path must cover all endpoints that set/clear it. Do not blindly retry non-idempotent business requests after refresh; use the relevant idempotency contract. Password policy, rate-limit thresholds, session absolute lifetime, refresh race handling, trusted proxy configuration, cookie deployment details and owner recovery remain implementation decisions.

## 6. Database dependencies

| Table | Responsibility |
|---|---|
| users | Identity, password hash, active status and token_version |
| roles | Assigned role |
| permissions | Permission definitions |
| role_permissions | Role-permission mapping |
| refresh_tokens | Hashed refresh tokens and session lifecycle |
| audit_logs | Significant authentication actions, no secrets |

```mermaid
erDiagram
    roles ||--o{ users : assigns
    roles ||--o{ role_permissions : grants
    permissions ||--o{ role_permissions : maps
    users ||--o{ refresh_tokens : maintains
    refresh_tokens o|--o| refresh_tokens : replaced_by
    users o|--o{ audit_logs : actor
```

| Event | Session effect | token_version |
|---|---|---|
| Login | New session | Unchanged |
| Refresh | Rotate token, retain session ID | Unchanged |
| Logout | Revoke current session | Unchanged |
| Logout all | Revoke all sessions | Increment |
| Password change or reset | Revoke all sessions | Increment |
| Account deactivation | Revoke all sessions | Increment |
| Rotated token reuse | Revoke affected session | Unchanged |

## 7. Error contract (proposed)

```json
{
  "error": {
    "code": "AUTH_INVALID_CREDENTIALS",
    "message": "Invalid credentials",
    "request_id": "request-id"
  }
}
```

Normalize validation errors to the same envelope with optional field details. Never disclose internal exceptions or credentials. Use 401 for missing or invalid authentication, 403 for insufficient permissions or failed CSRF validation, 422 for invalid input, 429 for rate limits and 503 for transient dependency failures.

## 8. Acceptance checks

- Valid staff login succeeds; wrong password, unknown user and inactive user do not reveal account existence.
- Public registration is not available.
- Refresh rotates token; replay revokes affected session; concurrent refresh cannot create two live tokens.
- Single-device logout leaves other sessions active; logout-all and password changes invalidate all sessions and access tokens on subsequent protected requests.
- Deactivated user cannot login, refresh or access protected endpoints.
- Role/permission changes take effect without trusting stale client claims.
- No raw refresh tokens, passwords or bearer tokens in persistent logs.
- Cookie and origin protections are tested in the actual frontend deployment.
- Transaction failure does not leave partially rotated sessions or misleading success responses.

## 9. Design status

This specification is a planning document, not an implemented API. Token lifetimes, cookie strategy, SHA-256 opaque refresh token storage, immediate session checks and other defaults are proposed choices. No migrations, security tests or integration tests have been run. Owner recovery and administrative password reset will be handled in the next module.
