# SPH Market — Implementation Plan

Version: 0.1
Date: 2026-12-11
Status: Proposed implementation plan

---

## 1. Objective

This document defines the implementation strategy, development
sequence, milestones, dependencies and acceptance criteria
for SPH Market.

The implementation is guided by:

- Requirements specification.
- Scope definition.
- Business rules.
- Domain model.
- Database Design V0.3.
- API Design V0.1.
- System Architecture V0.2.

Development must prioritize correctness, maintainability,
security, financial integrity and incremental delivery.

---

## 2. Development Strategy

### Decision: Milestone-Based Development Using Vertical Slices

Development will be divided into milestones, with each
milestone delivering related and testable functionality.

A vertical slice may include:

- Database models and migrations.
- Request and response schemas.
- Repository operations.
- Business services.
- API endpoints.
- Authentication and authorization.
- Business validation.
- Automated tests.
- Documentation.

We will not implement all database models, repositories or
API endpoints independently before connecting them.

### Principles

- Build foundational functionality first.
- Respect module dependencies.
- Implement functionality incrementally.
- Test continuously throughout development.
- Avoid premature abstractions.
- Maintain working functionality between milestones.
- Update documentation when implementation decisions change.
- Resolve relevant outstanding design decisions before
  implementing affected functionality.

---

## 3. Execution Model

### Decision: Asynchronous Backend

The FastAPI application will use asynchronous execution
for database and external network operations.

### Technology Choices

| Component | Technology |
|---|---|
| API handlers | async def |
| ORM | SQLAlchemy 2.0 |
| Database session | AsyncSession |
| Database engine | create_async_engine |
| PostgreSQL driver | asyncpg |
| Session factory | async_sessionmaker |
| HTTP client | httpx.AsyncClient |
| Background worker | Python asyncio |
| Database migrations | Alembic |
| Testing | Pytest and pytest-asyncio |

### Reasons

- Efficient handling of concurrent I/O operations.
- Support simultaneous user requests.
- Non-blocking external provider communication.
- Consistent asynchronous application architecture.
- Opportunity to develop asynchronous programming skills.

Synchronous applications can also support concurrent users.
Asynchronous execution is an architectural choice, not a
requirement for supporting multiple users.

### Rules

- Never share an AsyncSession between concurrent tasks.
- Avoid blocking I/O inside asynchronous functions.
- Use asynchronous database and HTTP clients.
- Preserve transaction boundaries.
- Maintain database locking and idempotency guarantees.
- Offload expensive blocking or CPU-intensive operations,
  such as password hashing, where appropriate.
- Do not assume asynchronous execution automatically improves
  CPU-bound workloads.

---

## 4. Module Dependency Map

```mermaid
flowchart TD
    A[Project Foundation] --> B[Authentication and RBAC]
    B --> C[Business Settings]
    B --> D[Catalogue]
    B --> E[Audit]
    B --> F[Customers]

    C --> G[Pricing]
    D --> H[Inventory]
    B --> I[Procurement]

    D --> J[Purchase Offers]
    G --> J
    I --> J

    J --> K[Checkout and Orders]
    H --> K
    F --> K

    K --> L[Payments]

    L --> M[Procurement Finalization]
    M --> N[Fulfilment]

    L --> O[Refunds]
    L --> P[Rollovers]
    M --> O
    M --> P

    N --> Q[Dashboard]
    O --> Q
    P --> Q

    Q --> R[WhatsApp Integration]
```

Audit logging and automated testing are introduced early
and maintained throughout development.

The diagram represents implementation dependencies rather
than mandatory Python import relationships.

---

## 5. Development Milestones

| ID | Milestone | Main deliverable |
|---|---|---|
| M0 | Project foundation | Working development environment |
| M1 | Identity and access | Secure staff authentication and RBAC |
| M2 | Catalogue and configuration | Product and settings management |
| M3 | Purchasing infrastructure | Inventory, procurement, pricing and offers |
| M4 | Customer purchasing | Guest checkout and order creation |
| M5 | Payment processing | Verified payments and instalments |
| M6 | Procurement and fulfilment | Batch processing and order completion |
| M7 | Refunds and rollovers | Financial recovery workflows |
| M8 | Reporting and notifications | Dashboard and customer communication |
| M9 | Production readiness | Tested and deployable application |

---

## 6. M0 — Project Foundation

### Objective

Establish the technical foundation required by all
subsequent business modules.

### Tasks

#### M0.1 Repository Initialization

- [ ] Initialize Git repository.
- [ ] Configure .gitignore.
- [ ] Create README.md.
- [ ] Organize existing design documentation.
- [ ] Establish development conventions.

#### M0.2 Python Environment

- [ ] Create Python virtual environment.
- [ ] Configure pyproject.toml.
- [ ] Install application dependencies.
- [ ] Install development dependencies.
- [ ] Establish reproducible dependency installation.

#### M0.3 Application Structure

- [ ] Create app directory.
- [ ] Create application entry point.
- [ ] Create API router configuration.
- [ ] Create core configuration directory.
- [ ] Create database infrastructure directory.
- [ ] Create initial module directory.
- [ ] Create tests directory.

Only create files and directories that are immediately needed.

#### M0.4 Application Configuration

- [ ] Configure environment variable loading.
- [ ] Define application settings.
- [ ] Create .env.example.
- [ ] Configure development environment.
- [ ] Configure testing environment.
- [ ] Validate required configuration during startup.

Secrets must never be committed to source control.

#### M0.5 FastAPI Setup

- [ ] Initialize FastAPI application.
- [ ] Configure API version prefix.
- [ ] Configure application lifespan.
- [ ] Configure API documentation.
- [ ] Configure initial CORS policy.
- [ ] Implement health endpoints.

#### M0.6 PostgreSQL Setup

- [ ] Configure PostgreSQL.
- [ ] Create development database.
- [ ] Create test database.
- [ ] Configure database credentials.
- [ ] Establish database connectivity.

#### M0.7 Asynchronous SQLAlchemy

- [ ] Configure asynchronous database engine.
- [ ] Configure asynchronous session factory.
- [ ] Configure connection pooling.
- [ ] Create declarative model base.
- [ ] Implement database session dependency.
- [ ] Verify asynchronous database connectivity.
- [ ] Configure connection cleanup during shutdown.

#### M0.8 Alembic

- [ ] Initialize Alembic.
- [ ] Configure asynchronous migration environment.
- [ ] Connect Alembic to application metadata.
- [ ] Configure database URL through application settings.
- [ ] Verify migration execution.

Database models will be introduced according to
milestone requirements.

#### M0.9 Error Handling

- [ ] Define shared application exceptions.
- [ ] Configure global exception handlers.
- [ ] Define standard API error response.
- [ ] Configure validation error responses.
- [ ] Prevent exposure of internal error details.

#### M0.10 Logging

- [ ] Configure structured application logging.
- [ ] Configure environment-specific log levels.
- [ ] Introduce request identifiers.
- [ ] Configure request error logging.
- [ ] Prevent sensitive information from entering logs.

#### M0.11 Health Checks

- [ ] Implement application liveness endpoint.
- [ ] Implement database readiness endpoint.
- [ ] Test database connectivity failure handling.

Worker health monitoring will be introduced when
background processing is implemented.

#### M0.12 Testing Infrastructure

- [ ] Install Pytest.
- [ ] Install pytest-asyncio.
- [ ] Install HTTPX.
- [ ] Configure Pytest.
- [ ] Configure isolated test database.
- [ ] Create asynchronous database session fixture.
- [ ] Create asynchronous HTTP client fixture.
- [ ] Configure dependency overrides.
- [ ] Implement health endpoint test.
- [ ] Verify automated test execution.

#### M0.13 Containerization

- [ ] Create Dockerfile.
- [ ] Create compose.yaml.
- [ ] Configure FastAPI service.
- [ ] Configure PostgreSQL service.
- [ ] Configure persistent database volume.
- [ ] Configure environment variables.
- [ ] Verify container networking.
- [ ] Verify application startup through Docker Compose.

The worker service will be introduced when required.

### Acceptance Criteria

M0 is complete when:

- FastAPI starts successfully.
- PostgreSQL connects successfully.
- Asynchronous database sessions work.
- Database connections are properly released.
- Alembic migrations execute successfully.
- Health endpoints respond correctly.
- Configuration errors are handled appropriately.
- Automated tests run successfully.
- Tests cannot modify development or production data.
- The application starts through Docker Compose.
- No secrets are committed to source control.

No business functionality is required at this stage.

---

## 7. Testing Infrastructure

### 7.1 Objective

Establish a reusable environment for writing and executing
automated tests throughout development.

Testing infrastructure is introduced before implementing
business modules.

### 7.2 Testing Tools

| Tool | Responsibility |
|---|---|
| pytest | Test discovery and execution |
| pytest-asyncio | Asynchronous test execution |
| httpx | API request simulation |
| PostgreSQL | Database integration testing |
| FastAPI dependency overrides | Replace application dependencies |

### 7.3 Directory Structure

```text
tests/
├── conftest.py
├── unit/
├── integration/
└── end_to_end/
```

| Directory or file | Responsibility |
|---|---|
| conftest.py | Shared fixtures and test configuration |
| unit/ | Isolated business logic tests |
| integration/ | Tests involving multiple components |
| end_to_end/ | Complete business workflow tests |

### 7.4 Environment Isolation

| Environment | Database |
|---|---|
| Development | sph_market_dev |
| Testing | sph_market_test |
| Production | Dedicated production database |

```mermaid
flowchart TD
    A[Development Application] --> B[(Development Database)]
    C[Automated Tests] --> D[(Test Database)]
    E[Production Application] --> F[(Production Database)]
```

Tests must never execute destructive operations against
development or production databases.

Test configuration must fail safely if an isolated test
database has not been configured.

### 7.5 Test Fixtures

Fixtures provide reusable resources required by tests.

| Fixture | Responsibility | Introduced |
|---|---|---|
| db_session | Isolated asynchronous database session | M0 |
| client | Asynchronous test HTTP client | M0 |
| owner_user | Create test owner account | M1 |
| worker_user | Create test worker account | M1 |
| authenticated_client | Authenticated API requests | M1 |
| product | Create test product | M2 |
| product_variant | Create test variant | M2 |
| purchase_offer | Create purchasing option | M3 |
| customer | Create test customer | M4 |
| order | Create test order | M4 |
| mock_payment_provider | Simulate payment provider | M5 |
| mock_notification_provider | Simulate message delivery | M8 |

Fixtures should be introduced when required rather than
implemented in advance.

### 7.6 Dependency Overrides

Tests may replace real dependencies with controlled
test implementations.

```mermaid
flowchart TD
    A[FastAPI Application] --> B[Dependency Construction]

    B --> C[Development Dependencies]
    B --> D[Test Dependencies]

    C --> E[(Development Database)]
    C --> F[Configured External Provider]

    D --> G[(Test Database)]
    D --> H[Mock External Provider]
```

This enables testing without performing real financial
transactions or sending real customer messages.

### 7.7 Test Isolation

Each test must begin with a predictable database state.

Tests must not depend on execution order.

Possible isolation mechanisms include:

- Transaction rollback.
- Controlled database cleanup.
- Disposable test databases.

The exact mechanism will be selected according to the
type of test.

Concurrency tests may require independent database sessions
and committed records rather than a shared rollback-only
transaction.

### 7.8 Testing Categories

#### Unit Testing

Test isolated business logic.

Examples:

- Price calculations.
- Deposit calculations.
- Refund calculations.
- MOQ qualification.
- Business state transitions.

#### Integration Testing

Test components working together.

Examples:

- Repository operations.
- Database constraints.
- Transaction rollback.
- Inventory reservation.
- Payment application.
- Session revocation.
- Concurrent worker processing.

#### End-to-End Testing

Test complete business workflows through API endpoints.

Examples:

- Staff authentication.
- Product publication.
- Guest checkout.
- Payment verification.
- Procurement finalization.
- Order fulfilment.
- Refund processing.
- Order rollover.

#### External Integration Testing

Verify external provider behaviour using supported
test environments.

Use mock providers for ordinary business logic testing.

Never use production payments for routine automated tests.

---

## 8. M1 — Identity and Access

### Objective

Establish secure staff authentication, authorization
and administrative account management.

### Modules

- Authentication.
- Users and RBAC.
- Audit.

### Tasks

- [ ] Implement users model.
- [ ] Implement roles model.
- [ ] Implement permissions model.
- [ ] Implement role_permissions model.
- [ ] Implement refresh_tokens model.
- [ ] Implement audit_logs model.
- [ ] Create database migrations.
- [ ] Seed initial roles and permissions.
- [ ] Bootstrap protected owner account.
- [ ] Implement password hashing.
- [ ] Implement JWT access tokens.
- [ ] Implement refresh token generation.
- [ ] Implement refresh token rotation.
- [ ] Implement session revocation.
- [ ] Implement authentication dependencies.
- [ ] Implement authorization dependencies.
- [ ] Implement authentication endpoints.
- [ ] Implement staff management endpoints.
- [ ] Implement security audit logging.
- [ ] Implement automated tests.

### Acceptance Criteria

- Owner can authenticate.
- Owner can create and manage staff accounts.
- Workers cannot perform unauthorized operations.
- Refresh tokens are securely stored and rotated.
- Logout invalidates the applicable session.
- Password changes invalidate previous sessions.
- Deactivated accounts cannot access protected endpoints.
- Protected owner account cannot be deactivated or reassigned.
- Significant administrative changes are audited.
- Authentication and authorization tests pass.

---

## 9. M2 — Catalogue and Configuration

### Objective

Enable management and retrieval of products and
business configuration.

### Modules

- Catalogue.
- Settings.

### Tasks

- [ ] Implement categories.
- [ ] Implement products.
- [ ] Implement product variants.
- [ ] Implement product images.
- [ ] Implement business settings.
- [ ] Implement object storage integration.
- [ ] Implement catalogue management endpoints.
- [ ] Implement public catalogue endpoints.
- [ ] Implement search and pagination.
- [ ] Implement appropriate permissions.
- [ ] Implement audit logging.
- [ ] Implement automated tests.

### Acceptance Criteria

- Authorized staff can manage catalogue records.
- Product variants and images are correctly associated.
- Protected settings can only be changed by authorized users.
- Public responses exclude protected information.
- Draft products are not publicly purchasable.
- Catalogue queries support pagination.
- Catalogue tests pass.

Final product publication requires purchasing offers
introduced in M3.

---

## 10. M3 — Purchasing Infrastructure

### Objective

Establish inventory, procurement and pricing functionality.

### Modules

- Inventory.
- Procurement.
- Pricing.
- Purchase offers.

### Tasks

- [ ] Implement available inventory management.
- [ ] Implement incoming stock.
- [ ] Implement procurement batches.
- [ ] Implement MOQ campaigns.
- [ ] Implement currency settings.
- [ ] Implement exchange rate history.
- [ ] Implement manual exchange rate updates.
- [ ] Implement automatic exchange rate integration.
- [ ] Implement pricing calculations.
- [ ] Implement price approval workflow.
- [ ] Implement purchase offers.
- [ ] Implement product publication validation.
- [ ] Implement inventory adjustment auditing.
- [ ] Implement automated tests.

### Acceptance Criteria

- Staff can manage available and incoming inventory.
- Owner can manage exchange rates and pricing.
- Historical exchange rates remain preserved.
- Manual currency overrides remain effective.
- Products support multiple purchasing offers.
- Batch and campaign associations are validated.
- Valid products can be published.
- Protected financial operations require permission.
- Inventory cannot become negative.
- Purchasing infrastructure tests pass.

---

## 11. M4 — Customer Purchasing

### Objective

Enable customers to create orders through guest checkout.

### Modules

- Customers.
- Checkout.
- Orders.

### Tasks

- [ ] Implement customer records.
- [ ] Implement phone number normalization.
- [ ] Implement cart validation.
- [ ] Implement order grouping.
- [ ] Implement checkout quotations.
- [ ] Implement order creation.
- [ ] Implement order item snapshots.
- [ ] Implement deposit calculations.
- [ ] Implement transactional stock reservation.
- [ ] Implement checkout idempotency.
- [ ] Implement guest order tracking.
- [ ] Implement administrative order retrieval.
- [ ] Implement safe expiration handling for orders
      without initialized payment attempts.
- [ ] Implement automated tests.

### Acceptance Criteria

- Customers can create orders without registration.
- Orders preserve agreed prices and conditions.
- Incompatible purchasing groups produce separate orders.
- Duplicate checkout requests do not create duplicate orders.
- Concurrent checkout requests cannot oversell inventory.
- Failed checkout operations roll back correctly.
- Guest order tracking requires reference and matching phone.
- Unpaid orders can safely expire.
- Checkout tests pass.

Payment-dependent expiration and reconciliation will be
completed in M5.

---

## 12. M5 — Payment Processing

### Objective

Enable secure payment initialization, verification,
deposits and instalments.

### Modules

- Payments.
- Webhooks.
- Orders.
- Background processing.

### Tasks

- [ ] Implement payment records.
- [ ] Define payment provider interface.
- [ ] Implement mock payment provider.
- [ ] Implement Paystack provider.
- [ ] Implement provider selection.
- [ ] Implement payment initialization.
- [ ] Implement payment verification.
- [ ] Implement webhook signature verification.
- [ ] Implement webhook handling.
- [ ] Implement payment application.
- [ ] Implement deposit confirmation.
- [ ] Implement instalment payments.
- [ ] Implement outstanding balance calculation.
- [ ] Implement payment idempotency.
- [ ] Implement payment reconciliation.
- [ ] Introduce background worker.
- [ ] Complete payment-aware reservation expiration.
- [ ] Implement financial audit logging.
- [ ] Implement automated tests.

### Acceptance Criteria

- Customers can initialize payments.
- Payments are independently verified.
- Incorrect payments are flagged for review.
- Duplicate webhooks cannot duplicate payment credit.
- Multiple instalments are supported.
- Orders confirm only when applicable payment requirements
  are satisfied.
- Payment confirmation does not deduct reserved stock again.
- Uncertain payment outcomes remain recoverable.
- Pending payment attempts are reconciled before releasing
  reserved inventory.
- Payment tests pass.

---

## 13. M6 — Procurement and Fulfilment

### Objective

Complete procurement lifecycle management and
customer order fulfilment.

### Modules

- Procurement.
- Inventory.
- Orders.
- Background processing.

### Tasks

- [ ] Implement batch expiration jobs.
- [ ] Implement transactional batch closure.
- [ ] Implement MOQ qualification.
- [ ] Implement campaign finalization.
- [ ] Implement procurement quantity aggregation.
- [ ] Implement procurement confirmation.
- [ ] Implement shipping confirmation.
- [ ] Implement batch arrival.
- [ ] Implement incoming stock receipt.
- [ ] Implement order readiness.
- [ ] Implement order fulfilment.
- [ ] Implement procurement audit logging.
- [ ] Implement automated tests.

### Acceptance Criteria

- Expired batches cannot accept new purchasing commitments.
- Worker downtime does not prevent deadline enforcement.
- MOQ qualification uses eligible customer commitments.
- MOQ success or failure is finalized correctly.
- Procurement quantities are aggregated accurately.
- Incoming inventory is credited exactly once.
- Orders cannot be completed without full payment and
  available goods.
- Procurement and fulfilment tests pass.

Failed MOQ campaigns may remain awaiting resolution
until M7 is implemented.

---

## 14. M7 — Refunds and Rollovers

### Objective

Support cancellation, refund processing and MOQ
rollover workflows while preserving financial history.

### Modules

- Refunds.
- Rollovers.
- Payments.
- Orders.

### Tasks

- [x] Resolve outstanding refund business rules.
- [x] Finalize merged rollover allocation constraints.
- [x] Implement refund requests.
- [x] Implement refund calculations.
- [x] Implement owner approval.
- [x] Implement refund transactions.
- [x] Implement provider refund integration.
- [x] Implement refund reconciliation.
- [x] Implement rollover proposals.
- [x] Implement customer acceptance.
- [x] Implement rollover completion.
- [x] Preserve previous and revised purchasing terms.
- [x] Preserve original payment provenance.
- [x] Prevent duplicate financial allocations.
- [x] Implement financial audit logging.
- [x] Implement automated tests.

### Acceptance Criteria

- Refund requests require appropriate authorization.
- Failed MOQ campaigns support full eligible refunds.
- Refunds may involve multiple original payments.
- Financial operations cannot return the same funds twice.
- Rollover requires customer consent.
- Previous and revised prices remain preserved.
- Rollover credit is not counted as new revenue.
- Refund and rollover operations cannot allocate the
  same funds simultaneously.
- Refund and rollover tests pass.

---

## 15. M8 — Reporting and Notifications

### Objective

Provide business visibility and reliable customer communication.

### Modules

- Dashboard.
- Notifications.
- Webhooks.

### Tasks

- [x] Implement dashboard summaries.
- [x] Implement order statistics.
- [x] Implement inventory statistics.
- [x] Implement procurement summaries.
- [x] Implement financial reports.
- [x] Implement notification records.
- [x] Implement transactional outbox processing.
- [x] Implement notification worker.
- [x] Implement processing leases.
- [x] Implement bounded retry policies.
- [x] Implement WhatsApp integration.
- [x] Implement message status webhooks.
- [x] Implement notification reconciliation.
- [x] Implement automated tests.

### Acceptance Criteria

- Authorized users can access business statistics.
- Financial reports distinguish revenue, balances and refunds.
- Protected financial reports are not exposed to workers.
- Notification failure does not invalidate business operations.
- Pending notifications remain recoverable after worker crashes.
- Duplicate notification creation is prevented.
- Uncertain delivery outcomes are handled safely.
- Reporting and notification tests pass.

WhatsApp provider eligibility and template approval must
be confirmed before activating the integration.

The core e-commerce application must remain functional
without WhatsApp integration.

M8 owner approval (2026-12-14) confirms API modules 14–15, WhatsApp status webhooks in module 18, associated worker/owner permissions, and XLSX exports. Reporting uses Africa/Lagos calendar dates, 366-day interactive limits, 10,000-row export limits, formula-safe CSV/XLSX and currency-separated period activity and current balances. Notifications require recorded consent, approved utility templates, five-attempt maximum, two-minute leases and owner review of ambiguous sends. Missing consent or configuration stays reviewable without automatic retries. Production provider activation and approved Meta templates require actual credentials and provider approval; automated tests use mock delivery.

---

## 16. M9 — Production Readiness

### Objective

Prepare the application for reliable production deployment.

### Tasks

- [ ] Review application security.
- [ ] Review authentication and session handling.
- [ ] Review authorization coverage.
- [ ] Review guest tracking privacy.
- [ ] Review webhook security.
- [ ] Review financial consistency.
- [ ] Review concurrency mechanisms.
- [ ] Verify all database migrations.
- [ ] Execute integration tests.
- [ ] Execute end-to-end tests.
- [ ] Perform load testing.
- [ ] Review database query performance.
- [ ] Validate indexes and connection pool configuration.
- [ ] Configure production environment.
- [ ] Configure reverse proxy.
- [ ] Configure HTTPS.
- [ ] Configure production secrets.
- [ ] Configure automated deployment.
- [ ] Configure database backups.
- [ ] Verify database restoration.
- [ ] Configure application monitoring.
- [ ] Configure worker monitoring.
- [ ] Prepare operational documentation.
- [ ] Perform deployment smoke tests.

### Acceptance Criteria

- Critical business workflows pass automated tests.
- Financial integrity tests pass.
- Concurrent inventory operations do not oversell.
- Production credentials remain protected.
- HTTPS is configured.
- Database backups are created successfully.
- Database restoration has been tested.
- API and worker processes can restart safely.
- Performance is evaluated against initial targets.
- Operational failures can be detected and investigated.
- Deployment and recovery procedures are documented.

---

## 17. General Definition of Done

A feature is complete when:

- Relevant business rules are implemented.
- Database migrations work.
- Database constraints are enforced.
- API contracts are respected.
- Authorization is enforced.
- Relevant failure scenarios are handled.
- Significant operations are audited.
- Required automated tests pass.
- Documentation reflects the implementation.

A milestone is complete when its acceptance criteria
have been satisfied.

---

## 18. Implementation Rules

- Follow the agreed modular monolith architecture.
- Keep business logic independent of HTTP.
- Use dependency injection.
- Preserve explicit module responsibilities.
- Maintain transaction boundaries.
- Never independently commit from participating repositories.
- Do not hold database locks during external network operations.
- Treat uncertain external outcomes as requiring reconciliation.
- Use decimal arithmetic for monetary calculations.
- Prevent duplicate financial effects.
- Enforce authorization on the backend.
- Test critical business rules before declaring features complete.
- Introduce infrastructure only when justified.
- Avoid implementing speculative future features.

---

## 19. Outstanding Decisions

Resolve relevant decisions before implementing their
associated functionality.

| Decision | Resolve before |
|---|---|
| Exact asynchronous transaction implementation | M0–M1 |
| Production cookie, CORS and CSRF policies | M1 |
| Owner account recovery | M1 |
| Object storage provider | M2 |
| Automatic exchange rate provider | M3 |
| Checkout quotation and expiration policy | M4 |
| Payment provider verification and retry behaviour | M5 |
| Worker scheduling and claim ownership | M5 |
| Cross-module resource locking order | M4–M7 |
| Supplier shortage handling | M6 |
| MOQ variant qualification rules | M6 |
| Business-initiated cancellation refunds | M7 |
| Excess rollover credit | M7 |
| Rollover allocation integrity | M7 |
| WhatsApp eligibility and template approval | M8 |
| Notification retry and reconciliation policies | M8 |
| Hosting provider | M9 |
| Reverse proxy selection | M9 |
| Backup and restoration procedures | M9 |
| Production monitoring | M9 |

Outstanding financial rules must not be silently assumed.

---

## 20. Implementation Progress

| Milestone | Status |
|---|---|
| M0 — Project foundation | Not started |
| M1 — Identity and access | Not started |
| M2 — Catalogue and configuration | Not started |
| M3 — Purchasing infrastructure | Not started |
| M4 — Customer purchasing | Not started |
| M5 — Payment processing | Not started |
| M6 — Procurement and fulfilment | Not started |
| M7 — Refunds and rollovers | Backend implemented; 176 tests passed and migration verified 2026-12-14 |
| M8 — Reporting and notifications | Backend implemented; 184 tests passed and migration verified 2026-12-14 |
| M9 — Production readiness | Not started |

---

## 21. Document Status

The implementation plan establishes the proposed development
sequence and acceptance criteria.

Task details may evolve during implementation without
unnecessarily changing the overall architecture.

No milestones have been implemented or tested at the time
of writing.

The next activity is M0.1: Repository Initialization.

---
