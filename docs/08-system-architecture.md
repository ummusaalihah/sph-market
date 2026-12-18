# SPH Market — System Architecture

Version: 0.2
Date: 2026-12-11
Status: Proposed architecture

---

## 1. Introduction

This document defines the system architecture of SPH Market.

The architecture consists of two complementary levels:

- High-Level Design (HLD): Defines the major system components, infrastructure, communication and relationships.
- Low-Level Design (LLD): Defines the internal responsibilities, application structure, transaction management, security, reliability and implementation patterns.

The architecture prioritizes:

- Simplicity.
- Maintainability.
- Security.
- Financial integrity.
- Data consistency.
- Reliability.
- Testability.
- Extensibility.
- Minimum necessary infrastructure complexity.

---

# PART I — HIGH-LEVEL DESIGN

## 2. Architectural Pattern

### Decision: Modular Monolith

The backend will be implemented as a modular monolith.

All business modules belong to a single FastAPI application and share a PostgreSQL database.

Each module owns its business responsibilities and exposes clearly defined interfaces to other modules.

### Reasons

- Relatively low expected traffic.
- Small development and maintenance team.
- Strong cross-module transactional requirements.
- Simpler deployment and debugging.
- Lower infrastructure costs.
- Easier maintenance.
- No demonstrated need for distributed services.

Microservices are excluded from the initial architecture.

---

## 3. Non-functional Requirements

| Requirement | Initial target |
|---|---|
| Daily active users | 100–500 |
| Request throughput | 5–10 requests per second |
| Read-to-write ratio | Approximately 30:1 |
| API response time | Below 200 ms for ordinary internal operations |
| Availability | 99% target |
| Deployment | Single-server architecture initially |
| Financial consistency | Strong transactional consistency |
| Catalogue consistency | Limited eventual consistency acceptable |

These are initial targets and must be validated through testing.

External provider response times are excluded from ordinary internal API latency targets.

---

## 4. Technology Stack

| Component | Technology |
|---|---|
| Frontend | Next.js |
| Frontend language | TypeScript |
| Styling | Tailwind CSS |
| UI components | shadcn/ui |
| Backend | FastAPI |
| Backend language | Python |
| Validation | Pydantic |
| ORM | SQLAlchemy 2.0 |
| Database | PostgreSQL |
| Database migrations | Alembic |
| Authentication | JWT and persistent refresh tokens |
| Password hashing | Argon2id |
| Payment provider | Paystack |
| Messaging | WhatsApp Business API |
| Background processing | Independent Python worker |
| Object storage | Provider to be selected |
| Containerization | Docker |
| Container orchestration | Docker Compose |
| Reverse proxy | Nginx or Caddy |
| Testing | Pytest |
| API documentation | OpenAPI |

---

## 5. High-Level System Architecture

```mermaid
flowchart TD
    subgraph Clients["Clients"]
        A[Customer Browser]
        B[Staff Browser]
        C[WhatsApp Customer]
    end

    subgraph Presentation["Presentation Layer"]
        D[Next.js Storefront]
        E[Next.js Admin Dashboard]
    end

    A --> D
    B --> E

    D --> F[HTTPS Reverse Proxy]
    E --> F

    C <--> WA[WhatsApp API]
    WA -->|Webhook| F

    subgraph Backend["FastAPI Modular Monolith"]
        G[API Routers]
        H[Authentication and Authorization]
        I[Business Modules]
        J[Repositories]

        G --> H
        H --> I
        I --> J
    end

    F --> G

    J --> K[(PostgreSQL)]

    subgraph Worker["Background Worker"]
        L[Scheduler]
        M[Job Handlers]
        L --> M
    end

    M --> I

    I <--> N[Paystack]
    I <--> O[Object Storage]
    I <--> P[Exchange Rate Provider]
    I <--> WA

    N -->|Webhook| F

    K --> Q[Backup Storage]
```

Public routes do not require staff authentication, but remain
subject to their applicable validation and security policies.

The API and worker processes share the same application codebase,
business services and database.

The worker is not a microservice.

---

## 6. Architectural Layers

| Layer | Responsibility |
|---|---|
| Presentation | Customer and administrative interfaces |
| Entry | HTTPS, reverse proxy and request routing |
| API | HTTP communication and request validation |
| Security | Authentication and authorization |
| Business | Business rules and workflow coordination |
| Data access | Database queries and persistence |
| Persistence | PostgreSQL and object storage |
| Integration | Communication with external providers |
| Background processing | Scheduled and recoverable business operations |

---

## 7. Business Modules

The application contains the following 18 API modules.

| Module | Responsibility |
|---|---|
| Authentication | Login, sessions and authentication |
| Users and RBAC | Staff management and permissions |
| Customers | Customer records and order history |
| Catalogue | Products, categories, variants and images |
| Purchase offers | Product purchasing options |
| Inventory | Available and incoming stock |
| Procurement | Procurement batches and MOQ campaigns |
| Pricing | Exchange rates and price calculations |
| Checkout | Validation and order creation |
| Orders | Order lifecycle and fulfilment |
| Payments | Payment initialization and verification |
| Refunds | Refund approval and processing |
| Rollovers | MOQ rollover and financial history |
| Notifications | Customer communication |
| Dashboard | Business statistics and reporting |
| Settings | Business configuration |
| Audit | Historical accountability |
| Webhooks | External provider events |

The database schema currently contains 25 tables.

Refer to Database Design V0.3 and API Design V0.1 for detailed
database and endpoint specifications.

---

## 8. Business Module Relationships

```mermaid
flowchart TD
    SETTINGS[Business Settings] --> PRICING[Pricing]
    FX[Exchange Rates] --> PRICING

    CATALOGUE[Catalogue] --> OFFERS[Purchase Offers]
    PRICING --> OFFERS
    INVENTORY[Inventory] --> OFFERS
    PROCUREMENT[Procurement] --> OFFERS

    OFFERS --> CHECKOUT[Checkout]
    CUSTOMERS[Customers] --> CHECKOUT

    CHECKOUT --> ORDERS[Orders]
    CHECKOUT --> INVENTORY

    ORDERS --> PAYMENTS[Payments]
    PAYMENTS --> CONFIRM[Order Confirmation]

    CONFIRM --> PROCUREMENT
    CONFIRM --> NOTIFICATIONS[Notifications]

    PROCUREMENT --> RESULT{MOQ Successful?}

    RESULT -->|Yes| FULFILMENT[Fulfilment]
    RESULT -->|No| REFUNDS[Refunds]
    RESULT -->|No| ROLLOVERS[Rollovers]

    ROLLOVERS --> ORDERS
    FULFILMENT --> NOTIFICATIONS
    REFUNDS --> NOTIFICATIONS

    ORDERS --> REPORTING[Dashboard]
    PAYMENTS --> REPORTING
    REFUNDS --> REPORTING
```

This diagram represents business relationships and workflow
dependencies, not mandatory Python import directions.

Authentication, authorization and audit logging apply across
the appropriate modules.

---

## 9. Deployment Architecture

```mermaid
flowchart TD
    A[Customer or Staff Browser] --> B[DNS and Domain]
    B --> C[HTTPS Reverse Proxy]

    subgraph Server["Single Server"]
        C --> D[Next.js Container]
        C --> E[FastAPI Container]

        D --> E

        E --> F[(PostgreSQL)]
        G[Python Worker Container] --> F
        H[Backup Process] --> F
    end

    E <--> I[Paystack]
    E <--> J[Object Storage]

    G <--> I
    G <--> K[WhatsApp API]
    G <--> L[Exchange Rate Provider]

    H --> M[External Backup Storage]
```

### Initial Deployment

| Component | Instances |
|---|---|
| Reverse proxy | 1 |
| Next.js | 1 |
| FastAPI | 1 |
| Background worker | 1 |
| PostgreSQL | 1 |

The API and worker may be built from the same Docker image
using different startup commands.

Additional API or worker instances may be introduced when
required.

### Limitations

- A single server represents a single point of failure.
- Multiple processes on one server do not provide protection
  against server failure.
- Backups must be stored outside the primary server.
- Hosting provider and server specifications remain undecided.

---

## 10. Infrastructure Exclusions

The following technologies are not required initially.

| Technology | Reason |
|---|---|
| Microservices | Unnecessary distributed complexity |
| Kubernetes | Small deployment size |
| Kafka | No large-scale event streaming requirement |
| Redis | PostgreSQL and frontend caching are initially sufficient |
| Celery | Lightweight Python workers are sufficient |
| Elasticsearch | PostgreSQL supports initial search requirements |
| Database replicas | Current workload does not justify them |
| Dedicated API gateway | Reverse proxy and FastAPI are sufficient |

These technologies may be introduced when justified by
measured operational requirements.

---

# PART II — LOW-LEVEL DESIGN

## 11. Project Directory Structure

```text
sph-market-backend/
├── app/
│   ├── main.py
│   ├── api.py
│   │
│   ├── core/
│   │   ├── config.py
│   │   ├── security.py
│   │   ├── exceptions.py
│   │   ├── permissions.py
│   │   └── logging.py
│   │
│   ├── db/
│   │   ├── base.py
│   │   ├── session.py
│   │   └── models.py
│   │
│   ├── modules/
│   │   ├── auth/
│   │   ├── users/
│   │   ├── customers/
│   │   ├── catalogue/
│   │   ├── offers/
│   │   ├── inventory/
│   │   ├── procurement/
│   │   ├── pricing/
│   │   ├── checkout/
│   │   ├── orders/
│   │   ├── payments/
│   │   ├── refunds/
│   │   ├── rollovers/
│   │   ├── notifications/
│   │   ├── dashboard/
│   │   ├── settings/
│   │   ├── audit/
│   │   └── webhooks/
│   │
│   ├── integrations/
│   │   ├── payments/
│   │   │   ├── base.py
│   │   │   ├── schemas.py
│   │   │   ├── factory.py
│   │   │   ├── paystack.py
│   │   │   └── mock.py
│   │   ├── whatsapp/
│   │   ├── exchange_rates/
│   │   └── storage/
│   │
│   ├── workers/
│   │   ├── runner.py
│   │   ├── scheduler.py
│   │   └── jobs/
│   │       ├── expire_batches.py
│   │       ├── expire_reservations.py
│   │       ├── update_exchange_rates.py
│   │       ├── reconcile_payments.py
│   │       ├── reconcile_refunds.py
│   │       └── send_notifications.py
│   │
│   └── shared/
│       ├── schemas.py
│       ├── enums.py
│       └── utils.py
│
├── migrations/
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── end_to_end/
│   └── conftest.py
│
├── scripts/
├── docs/
├── .env.example
├── .gitignore
├── alembic.ini
├── pyproject.toml
├── Dockerfile
├── compose.yaml
└── README.md
```

This is a target directory structure.

Files and directories should be created when needed rather
than scaffolded without an immediate purpose.

---

## 12. Internal Module Structure

A typical business module contains:

```text
orders/
├── __init__.py
├── router.py
├── models.py
├── schemas.py
├── service.py
├── repository.py
├── dependencies.py
└── exceptions.py
```

| Component | Responsibility |
|---|---|
| router.py | HTTP communication |
| models.py | SQLAlchemy database models |
| schemas.py | Request and response validation |
| service.py | Business logic |
| repository.py | Database access |
| dependencies.py | Dependency construction and injection |
| exceptions.py | Module-specific business exceptions |

Not every module requires every file.

Modules without database tables do not require models.

Shared infrastructure must not become a dumping ground for
unrelated business logic.

Generic base repositories and unnecessary abstractions
should be avoided.

---

## 13. Application Layers

### 13.1 Router

Responsible for:

- Receiving HTTP requests.
- Declaring request and response schemas.
- Applying authentication and authorization dependencies.
- Calling the appropriate service.
- Returning HTTP responses.

Routers must not contain substantial business logic.

### 13.2 Schema

Responsible for:

- Structural input validation.
- Field constraints.
- Request serialization.
- Response serialization.
- Preventing unintended field exposure.

Schemas validate data structure, while services enforce
business-specific conditions.

### 13.3 Service

Responsible for:

- Business rules.
- Business calculations.
- State transitions.
- Cross-module coordination.
- Transaction ownership where applicable.
- Business-specific validation.

Services must not depend on HTTP request or response objects.

### 13.4 Repository

Responsible for:

- Database queries.
- Creating records.
- Updating records.
- Retrieving records.
- Applying database locks.
- Executing conditional database updates.

Repositories must not independently commit business transactions.

### 13.5 Model

Responsible for representing:

- Database tables.
- Columns and data types.
- Relationships.
- Constraints.
- Indexes.

### 13.6 Request Journey

```mermaid
flowchart TD
    A[Client Request] --> B[Router]
    B --> C[Validation and Security Dependencies]
    C --> D[Service]
    D --> E[Repository]
    E --> F[(PostgreSQL)]
    F --> E
    E --> D
    D --> G[Response Schema]
    G --> H[Client Response]
```

---

## 14. Module Communication

Modules communicate through clearly defined service interfaces.

A coordinating service may call services from multiple modules.

For example, Checkout Service coordinates:

- Customer Service.
- Offer Service.
- Inventory Service.
- Order Service.
- Audit Service.

```mermaid
flowchart TD
    A[Checkout Router] --> B[Checkout Service]

    B --> C[Customer Service]
    B --> D[Offer Service]
    B --> E[Inventory Service]
    B --> F[Order Service]
    B --> G[Audit Service]

    C --> H[Repositories]
    D --> H
    E --> H
    F --> H
    G --> H

    H --> I[(PostgreSQL)]
```

### Rules

- Avoid circular module dependencies.
- Do not communicate through internal HTTP requests.
- Reuse existing business services.
- Do not duplicate business rules across modules.
- Each module owns its business-specific state transitions.
- Cross-module operations should have an identifiable coordinator.
- Direct database access must not bypass another module's
  protected business invariants.

---

## 15. Dependency Injection

Services receive their dependencies from outside rather than
constructing them internally.

Dependencies may include:

- Database sessions.
- Repositories.
- Other services.
- External provider implementations.
- Configuration.

FastAPI dependencies and ordinary Python arguments are
sufficient for the initial architecture.

No dedicated dependency injection framework is required.

```mermaid
flowchart TD
    A[Configuration] --> B[Provider Factory]
    B --> C[Selected Provider]
    C --> D[Dependency Construction]
    E[Database Session] --> D
    D --> F[Business Service]
```

Benefits:

- Lower coupling.
- Easier testing.
- Replaceable external providers.
- Explicit dependencies.
- Better separation of responsibilities.

---

## 16. Database Connection Management

### 16.1 SQLAlchemy Components

| Component | Responsibility |
|---|---|
| Engine | Database connectivity and connection pooling |
| Connection | Communication with PostgreSQL |
| Session | ORM operations and transaction management |

### 16.2 Lifecycle

| Component | Lifecycle |
|---|---|
| Engine | One per application process |
| Connection pool | One per engine |
| Session | One per request or independent worker operation |
| Transaction | One per atomic business operation |

The engine may be shared within a process.

Sessions must never be shared across concurrent requests.

Services and repositories participating in one transaction
must use the same session.

### 16.3 Session Ownership

| Responsibility | Owner |
|---|---|
| Create engine | Database infrastructure |
| Create session | Database dependency or worker |
| Execute queries | Repository |
| Coordinate transaction | Coordinating service |
| Close session | Component that created the session |

A session may execute multiple sequential transactions.

The exact SQLAlchemy transaction implementation must account
for automatic transaction creation when queries are executed.

### 16.4 Proposed Connection Pool Configuration

| Setting | Initial value |
|---|---|
| pool_size | 5 |
| max_overflow | 5 |
| pool_timeout | 30 seconds |
| pool_pre_ping | Enabled |

These are provisional settings.

Each process maintains its own connection pool.

Total database connection capacity must account for all API
and worker processes.

---

## 17. Transaction Management

### 17.1 Transaction Ownership

The service responsible for the complete business operation
owns its transaction boundary.

Repositories and participating services must not independently
commit changes belonging to that operation.

### 17.2 Atomicity

Related database changes must either all succeed or all fail.

For checkout:

```mermaid
flowchart TD
    A[Checkout Service] --> B[Begin Transaction]
    B --> C[Identify or Create Customer]
    C --> D[Validate Current Purchasing Conditions]
    D --> E[Reserve Inventory]
    E --> F[Create Order and Items]
    F --> G[Create Audit Record]
    G --> H{All Operations Successful?}
    H -->|Yes| I[Commit]
    H -->|No| J[Rollback]
```

### 17.3 Critical Atomic Operations

- Order creation and stock reservation.
- Payment application and order confirmation.
- Account deactivation and session revocation.
- Exchange rate activation.
- Price publication.
- Batch closure and MOQ qualification.
- Incoming stock receipt.
- Refund allocation.
- Rollover completion.
- Significant changes and audit recording.
- Business updates and notification insertion.

PostgreSQL transactions cannot include external API operations.

---

## 18. Concurrency Control

### 18.1 Race Conditions

Concurrent requests must not violate business invariants.

Examples:

- Multiple customers purchasing the last available item.
- Multiple payments being applied to one order.
- Multiple workers closing the same batch.
- Refund and rollover operations competing for the same funds.

### 18.2 Row Locking

Use PostgreSQL row-level locking for critical modifications.

```sql
SELECT id, stock_quantity
FROM product_variants
WHERE id = :variant_id
FOR UPDATE;
```

Inventory must be checked after acquiring the required lock.

Conditional atomic updates may also be used where appropriate.

### 18.3 Deadlock Prevention

Acquire related locks in a consistent order.

For multiple product variants:

1. Collect variant identifiers.
2. Sort identifiers consistently.
3. Acquire locks in that order.
4. Validate stock.
5. Apply changes.
6. Commit or rollback.

Other cross-module operations must follow a documented
resource-locking order.

PostgreSQL deadlock and serialization failures may be retried
using bounded retry policies where safe.

### 18.4 Optimistic Concurrency

Version fields protect against conflicting updates and stale
administrative changes.

Financial versions distinguish different financial terms
associated with payment attempts.

### 18.5 Idempotency

Repeated requests must not produce duplicate business effects.

Use:

- Unique operation references.
- Scoped idempotency keys.
- Request fingerprints.
- Database uniqueness constraints.
- Transactional state checks.

Idempotency must be combined with concurrency control.

---

## 19. Inventory Reservation

Database locks must not be held while customers browse,
add products to their cart or complete external payments.

| Stage | Behaviour |
|---|---|
| Browse products | No reservation |
| Add to cart | No reservation |
| Create order | Validate and reserve stock atomically |
| Await payment | Persistent logical reservation |
| Payment successful | Commit reservation |
| Order expires | Release reservation after reconciliation |

```mermaid
stateDiagram-v2
    [*] --> Reserved: Order created
    Reserved --> Committed: Full payment accepted
    Reserved --> Released: Unpaid order safely expired
```

### Rules

- Available stock decreases when the reservation is created.
- Payment confirmation must not deduct stock again.
- Reservation release restores stock exactly once.
- Existing database locks are released after the transaction.
- Logical reservations remain persistent.
- Preorder items do not reserve available physical stock.
- Expiration must account for unresolved payment attempts.

---

## 20. External Integration Architecture

External provider communication belongs in the integrations
directory.

Business services must not depend on provider-specific request
or response formats.

### 20.1 Payment Provider Interface

The provider contract may expose:

- initialize_payment()
- verify_payment()
- initiate_refund()
- verify_refund()

Provider implementations translate external responses into
common application-level structures.

```mermaid
flowchart TD
    A[Payment Service] --> B[Payment Provider Contract]
    B --> C[Paystack Provider]
    B --> D[Mock Payment Provider]
    B --> E[Future Payment Provider]
    C --> F[Paystack API]
```

### 20.2 Responsibilities

| Operation | Component |
|---|---|
| Calculate outstanding balance | Payment Service |
| Validate financial conditions | Payment Service |
| Construct provider requests | Provider implementation |
| Parse provider responses | Provider implementation |
| Select provider | Factory and configuration |
| Supply provider | Dependency construction |

### 20.3 Other Integrations

Apply similar separation to:

- WhatsApp messaging.
- Exchange rate providers.
- Object storage.

Abstractions should be introduced where they provide meaningful
testability or replaceability.

---

## 21. External Transaction Boundaries

External provider operations cannot participate in PostgreSQL
transactions.

Database locks must not be held during external network calls
unless an exceptional requirement justifies it.

### Payment Initialization

```mermaid
flowchart TD
    A[Create Order] --> B[Reserve Inventory]
    B --> C[Commit Local Transaction]
    C --> D[Create Pending Payment Record]
    D --> E[Commit Payment Record]
    E --> F[Call Payment Provider]
    F --> G{Outcome Known?}
    G -->|Yes| H[Persist Confirmed Outcome]
    G -->|No| I[Schedule Reconciliation]
```

### Principles

- Persist local intent before performing an external operation.
- Use stable operation references.
- Treat network timeouts as uncertain outcomes.
- Do not blindly repeat financial operations.
- Verify external outcomes before applying financial effects.
- Use compensating actions where supported and appropriate.

A compensating action is not a database rollback.

---

## 22. Reconciliation

Reconciliation resolves differences between local records and
external provider state.

```mermaid
flowchart TD
    A[Unresolved External Operation] --> B[Verify Provider State]
    B --> C{Provider Outcome}
    C -->|Successful| D[Validate and Apply Result]
    C -->|Confirmed Failure| E[Record Failure]
    C -->|Uncertain| F[Retry Verification Later]
    F --> B
```

Reconciliation applies to:

- Payments.
- Refunds.
- Notification delivery where provider verification is available.
- Other external operations with uncertain outcomes.

Financial operations must not be repeated until the previous
operation's outcome has been resolved or a safe retry mechanism
has been established.

---

## 23. Background Worker Architecture

Use an independent Python worker process sharing the backend
codebase and PostgreSQL database.

```mermaid
flowchart TD
    A[FastAPI Process] --> C[Shared Business Services]
    B[Worker Process] --> D[Scheduler]
    D --> E[Job Handlers]
    E --> C
    C --> F[Repositories]
    F --> G[(PostgreSQL)]
    C --> H[External Integrations]
```

The worker invokes application services directly.

### 23.1 Background Jobs

| Job | Proposed interval |
|---|---|
| Batch expiration | 60 seconds |
| Reservation expiration | 30 seconds |
| Payment reconciliation | 60 seconds |
| Refund reconciliation | 60 seconds |
| Notification processing | 5 seconds |
| Exchange rate updates | Configurable |

Intervals are initial proposals and may change based on
operational requirements.

### 23.2 Persistent Work Discovery

Workers discover pending work from database state.

Example:

```sql
SELECT id
FROM procurement_batches
WHERE status = 'open'
AND closes_at <= NOW();
```

Worker memory must not be the only source of scheduling state.

Restarting a worker must not lose pending work.

Business deadlines must be enforced even when the worker is
temporarily unavailable.

### 23.3 Multiple Worker Instances

Workers may be scaled on one server.

```bash
docker compose up -d --scale worker=2
```

The worker service must support multiple instances without
fixed container names or conflicting host port bindings.

A separate worker registration table is not initially required.

### 23.4 Concurrent Work Claiming

Use row-level locking and SKIP LOCKED to claim eligible
database records.

```sql
SELECT id
FROM procurement_batches
WHERE status = 'open'
AND closes_at <= NOW()
ORDER BY closes_at, id
FOR UPDATE SKIP LOCKED
LIMIT 1;
```

Database-only operations may retain the lock until completion.

External operations must use durable work claims or leases
rather than holding locks during network communication.

---

## 24. Processing Leases

Processing leases provide temporary ownership of a task.

The notifications table contains processing_lease_until.

### Lifecycle

1. Worker claims an eligible notification.
2. Worker sets its status to processing.
3. Worker assigns a lease expiration.
4. Worker commits the claim.
5. Worker performs the external operation.
6. Worker records the confirmed result.

If the worker crashes, an expired lease makes the task eligible
for recovery.

```mermaid
flowchart TD
    A[Pending Task] --> B[Claim Task]
    B --> C[Set Processing Lease]
    C --> D[Commit Claim]
    D --> E[Execute External Operation]
    E --> F{Outcome Confirmed?}
    F -->|Yes| G[Persist Result]
    F -->|No| H[Reconciliation or Review]

    C --> I[Worker Crash]
    I --> J[Lease Expires]
    J --> H
```

A lease expiration does not prove that the external operation
failed.

Worker completion must be conditional on still owning the
applicable claim. The exact claim ownership mechanism will
be finalized during implementation.

---

## 25. Notification Reliability

Notifications use the Transactional Outbox Pattern.

A business transaction creates its associated notification
record before committing.

The worker sends the notification after the transaction commits.

```mermaid
flowchart TD
    A[Business Operation] --> B[Database Transaction]
    B --> C[Update Business Records]
    B --> D[Create Notification Record]
    C --> E[Commit]
    D --> E
    E --> F[Background Worker]
    F --> G[WhatsApp API]
    G --> H[Persist Delivery Outcome]
```

### Rules

- Notification failure must not invalidate a business operation.
- Notification creation must be idempotent.
- Retries must be bounded.
- Processing leases recover abandoned work.
- Provider message identifiers must be preserved.
- Uncertain delivery outcomes require reconciliation or review.
- Internal idempotency does not guarantee external exactly-once
  message delivery.

WhatsApp integration is planned for a later implementation phase.

---

## 26. Error Handling

Services raise business-specific exceptions rather than
HTTP-specific exceptions.

API handlers translate application exceptions into HTTP
responses.

Workers and other communication channels handle the same
exceptions according to their own execution policies.

### Proposed Exception Mapping

| Exception | HTTP status |
|---|---|
| ResourceNotFoundError | 404 |
| InsufficientStockError | 409 |
| BatchExpiredError | 409 |
| InvalidStateError | 409 |
| PermissionDeniedError | 403 |
| ProviderUnavailableError | 503 |

### Standard Error Response

```json
{
  "error": {
    "code": "INSUFFICIENT_STOCK",
    "message": "Requested quantity is unavailable.",
    "details": {
      "requested": 10,
      "available": 6
    },
    "request_id": "req_123"
  }
}
```

### Rules

- Return stable machine-readable error codes.
- Do not expose internal stack traces.
- Do not expose database credentials or sensitive provider data.
- Map unexpected failures to safe error responses.
- Preserve diagnostic context in application logs.
- Roll back failed database transactions.
- Distinguish retryable from permanent failures.

---

## 27. Logging and Observability

Three complementary mechanisms are required.

| Mechanism | Responsibility |
|---|---|
| Application logs | Software behaviour and operational errors |
| Audit logs | Significant business actions |
| Metrics | System health and performance trends |

### 27.1 Application Logs

Use structured Python logging.

Relevant fields include:

- Timestamp.
- Log level.
- Module.
- Request identifier.
- Operation.
- Error code.
- Duration.
- Relevant entity identifiers.

### 27.2 Audit Logs

Use the existing audit_logs table.

Record significant events including:

- Price changes.
- Inventory adjustments.
- Account changes.
- Order transitions.
- Procurement transitions.
- Refund approvals.
- Rollover acceptance.

Audit records must be append-only and committed alongside
their associated business changes.

### 27.3 Metrics

Monitor:

- Request throughput.
- Request latency.
- Error rates.
- Database connection utilization.
- Worker execution duration.
- Failed background jobs.
- Unresolved payments and refunds.
- Pending notifications.
- CPU and memory utilization.
- Disk usage.

### 27.4 Health Checks

Provide health checks for:

- API process availability.
- Database connectivity.
- Worker operational health.

The exact worker heartbeat and metrics storage mechanism
remains to be selected.

Dedicated Prometheus and Grafana infrastructure is deferred
until justified.

---

## 28. Security Architecture

### 28.1 Trust Boundaries

All incoming requests must be treated as untrusted.

```mermaid
flowchart TD
    A[Client Request] --> B[HTTPS]
    B --> C[Request Validation]
    C --> D{Authentication Required?}

    D -->|Yes| E[Validate Identity and Session]
    E --> F[Check Permissions]
    F --> G[Business Validation]

    D -->|No| H[Applicable Public Access Policy]
    H --> G

    G --> I[Execute Operation]
    I --> J[(PostgreSQL)]
```

Frontend permission checks improve user experience but do
not enforce actual security.

The backend has final authority.

### 28.2 Authentication

Use:

- Short-lived JWT access tokens.
- Persistent refresh tokens.
- Hashed refresh token storage.
- Refresh token rotation.
- Session revocation.
- Token version validation.
- Active account validation.

### Proposed Defaults

| Setting | Value |
|---|---|
| Access token lifetime | 15 minutes |
| Refresh token lifetime | 7 days |
| Password hashing | Argon2id |
| Refresh token rotation | Enabled |
| Multiple staff sessions | Allowed |

Refresh tokens are transported using secure HttpOnly cookies.

Cookie, CORS and CSRF configuration must be finalized according
to the frontend and backend deployment arrangement.

### 28.3 Authorization

Use database-driven Role-Based Access Control.

Validate relevant permissions for every protected operation.

Protected business invariants must also be enforced at the
service layer where applicable.

### 28.4 Guest Order Tracking

Guest customers must provide:

- Unpredictable order reference.
- Matching normalized phone number.

Additional protections:

- Cryptographically random references.
- At least 128 bits of reference entropy.
- Rate limiting.
- Generic failure responses.
- Restricted response fields.
- Sensitive credential redaction.

Phone numbers are not secrets.

OTP verification may be introduced for stronger customer
identity verification.

### 28.5 Data Protection

- HTTPS for external communication.
- Secrets excluded from source control.
- Restricted database access.
- No password or token exposure in logs.
- No sensitive financial information in public responses.
- Input validation at all external boundaries.
- Rate limiting for abuse-sensitive endpoints.
- Parameterized database queries.
- Protected administrative operations.

---

## 29. Webhook Security

Webhook authenticity and financial validity are separate
security requirements.

### 29.1 Webhook Authenticity

Verify provider signatures using the provider's documented
signing mechanism.

Paystack integration uses its applicable HMAC-SHA512
webhook verification mechanism.

Validate signatures against the original request body using
a timing-safe comparison.

The exact signing configuration must be confirmed against
provider documentation during integration.

### 29.2 Transaction Verification

A successful payment webhook is not sufficient on its own.

Verify the transaction directly with the payment provider.

Compare:

- Payment reference.
- Provider transaction identifier.
- Expected amount.
- Actual received amount.
- Currency.
- Transaction status.
- Applicable order financial version.

### 29.3 Payment Application

```mermaid
flowchart TD
    A[Incoming Webhook] --> B[Verify Signature]
    B --> C{Signature Valid?}
    C -->|No| D[Reject]
    C -->|Yes| E[Verify Provider Transaction]
    E --> F{Transaction Valid?}
    F -->|No| G[Reconcile or Flag for Review]
    F -->|Yes| H[Begin Local Transaction]
    H --> I[Lock Relevant Records]
    I --> J{Already Applied?}
    J -->|Yes| K[Acknowledge]
    J -->|No| L[Apply Payment]
    L --> M[Update Order]
    M --> N[Create Audit and Notification Records]
    N --> O[Commit]
```

### Rules

- Callback URLs do not prove successful payment.
- Duplicate webhooks must not duplicate financial effects.
- Concurrent webhook processing must use transactional locking.
- Payment references must be unique.
- External transaction verification must precede automatic
  financial application.
- Unexpected receipts must remain recorded and reviewable.

---

## 30. Performance Architecture

Performance optimization follows measured requirements.

Priority:

1. Efficient database queries.
2. Appropriate indexes.
3. Connection pooling.
4. Pagination.
5. Appropriate relationship loading.
6. Caching.
7. Infrastructure scaling when necessary.

---

## 31. Database Indexing

Indexes must be selected according to:

- Common query patterns.
- Uniqueness requirements.
- Foreign key lookups.
- Sorting requirements.
- Background job discovery.

### Initial Index Candidates

| Table | Columns |
|---|---|
| orders | reference |
| orders | customer_id |
| orders | status, created_at |
| orders | batch_id |
| payments | reference |
| payments | order_id, status |
| purchase_offers | variant_id |
| procurement_batches | status, closes_at |
| notifications | status, next_retry_at |
| audit_logs | entity_type, entity_id |

Unique constraints may already provide the required indexes.

Avoid creating redundant indexes.

### Partial Index Example

```sql
CREATE INDEX idx_open_batches_expiration
ON procurement_batches (closes_at)
WHERE status = 'open';
```

Index performance must be validated using realistic queries and
PostgreSQL execution plans.

---

## 32. Relationship Loading

Avoid the N+1 query problem.

SQLAlchemy supports:

| Strategy | Purpose |
|---|---|
| Lazy loading | Retrieve relationships when accessed |
| joinedload | Retrieve related records through joins |
| selectinload | Retrieve related records in batches |

### Initial Strategy

| Relationship | Preferred approach |
|---|---|
| User to role | joinedload |
| Product to category | joinedload |
| Product to variants | selectinload |
| Product to images | selectinload |
| Order to items | selectinload |

Joining multiple collections can produce unnecessary row
multiplication.

Use the loading strategy appropriate to each query.

Retrieve only the data required by the operation.

---

## 33. Pagination

Pagination must occur within the database query.

Do not retrieve entire tables and paginate in Python.

### Initial Approach

Use limit and offset pagination.

```sql
SELECT *
FROM products
WHERE is_active = true
ORDER BY created_at DESC, id DESC
LIMIT :limit
OFFSET :offset;
```

### Proposed Defaults

| Setting | Value |
|---|---|
| Default page size | 20 |
| Maximum page size | 100 |
| Default offset | 0 |

### Rules

- Apply filters before pagination.
- Use deterministic ordering.
- Validate pagination parameters.
- Enforce maximum page size.
- Avoid loading unnecessary relationships.
- Calculate total counts only when required.

Cursor-based pagination may be introduced for large datasets
or frequently changing result sets.

---

## 34. Caching Architecture

Caching improves performance but must not replace authoritative
business validation.

PostgreSQL remains the source of truth.

### Cache Policy

| Data | Policy |
|---|---|
| Categories | Cacheable |
| Product descriptions | Cacheable |
| Product images | Cacheable |
| Published prices | Short-lived cache |
| Available inventory | Short-lived cache |
| Payment balances | Authoritative database read |
| User permissions | Authoritative database read |

### Cache Strategy

Cache-aside.

```mermaid
flowchart TD
    A[Catalogue Request] --> B{Cache Hit?}
    B -->|Yes| C[Return Cached Data]
    B -->|No| D[(PostgreSQL)]
    D --> E[Populate Cache]
    E --> C

    F[Checkout Request] --> G[Authoritative Validation]
    G --> D
```

### Cache Invalidation

Invalidate affected cache entries after successful database
commits.

Do not invalidate before commit.

Use targeted invalidation rather than clearing unrelated data.

Short expiration periods reduce the effects of stale entries
and invalidation races.

### Initial Implementation

- Browser caching.
- Next.js caching where appropriate.
- Appropriate HTTP cache controls.
- Database query optimization.

Redis is deferred.

The exact cross-process cache invalidation mechanism remains
dependent on frontend and deployment configuration.

### Critical Rule

Checkout must revalidate prices, availability and purchasing
conditions using PostgreSQL.

Cached data must never determine final inventory allocation,
financial balances or authorization decisions.

---

## 35. Testing Architecture

Use Pytest for backend testing.

### 35.1 Unit Tests

Test isolated business logic.

Examples:

- Price calculations.
- Deposit calculations.
- Refund calculations.
- MOQ qualification.
- Order state transitions.
- Permission decisions.

Inject mock dependencies where appropriate.

### 35.2 Integration Tests

Test components working together against PostgreSQL.

Examples:

- Repository operations.
- Database constraints.
- Transaction rollback.
- Inventory reservation.
- Concurrent checkout.
- Payment idempotency.
- Session revocation.
- Worker job claiming.
- Refund allocation.

Use PostgreSQL rather than SQLite for tests that depend on
PostgreSQL-specific concurrency or constraint behaviour.

### 35.3 End-to-End Tests

Test complete workflows through API endpoints.

Examples:

- Staff login and authorization.
- Product creation and publication.
- Guest checkout.
- Payment verification.
- Batch expiration.
- MOQ failure.
- Refund processing.
- Order rollover.
- Order fulfilment.

### 35.4 External Integration Tests

Use mock providers for ordinary business logic testing.

Use provider test environments for integration verification.

Production financial operations must not be used for ordinary
automated tests.

---

# PART III — SYSTEM INTEGRATION

## 36. Connecting HLD and LLD

| HLD Component | Associated LLD Design |
|---|---|
| Next.js frontend | API contracts, caching and permission-based UI |
| FastAPI backend | Routers, schemas, services and repositories |
| Modular monolith | Module boundaries and service orchestration |
| PostgreSQL | Sessions, transactions, locks and indexes |
| Inventory | Logical reservation and concurrency control |
| Background worker | Scheduling, work claiming and leases |
| Payment provider | Provider interfaces and reconciliation |
| WhatsApp | Transactional outbox and notification delivery |
| Security | Authentication, RBAC and trust boundaries |
| Observability | Application logs, audit logs and metrics |
| Deployment | Docker containers and shared infrastructure |

---

## 37. Complete Checkout Journey

```mermaid
flowchart TD
    A[Customer Storefront] --> B[Checkout Router]
    B --> C[Request Schema]
    C --> D[Checkout Service]

    D --> E[Begin Database Transaction]
    E --> F[Retrieve Current Offers]
    F --> G[Validate Prices and Batch Conditions]
    G --> H[Identify Customer]
    H --> I[Acquire Inventory Locks]
    I --> J[Validate and Reserve Stock]
    J --> K[Create Order and Items]
    K --> L[Create Audit Record]
    L --> M[Commit Transaction]

    M --> N[Payment Service]
    N --> O[Create Pending Payment]
    O --> P[Commit Payment Record]
    P --> Q[Payment Provider]
    Q --> R[Payment URL]
    R --> S[Customer Completes Payment]

    S --> T[Provider Webhook]
    T --> U[Signature Verification]
    U --> V[Provider Transaction Verification]
    V --> W[Begin Database Transaction]
    W --> X[Lock Order and Payment]
    X --> Y[Apply Payment Idempotently]
    Y --> Z[Update Order State]
    Z --> AA[Audit and Notification Records]
    AA --> AB[Commit Transaction]

    AB --> AC[Background Worker]
    AC --> AD[Send Customer Notification]
```

This workflow demonstrates the integration of:

- Application layers.
- Module communication.
- Dependency injection.
- Transaction ownership.
- Row locking.
- Idempotency.
- External integration boundaries.
- Reconciliation.
- Background processing.
- Security.
- Audit logging.

---

## 38. Architectural Decision Summary

| Area | Decision |
|---|---|
| Architecture | Modular monolith |
| Code organization | Module-based with internal layers |
| Business coordination | Service orchestration |
| Database | Shared PostgreSQL |
| Transaction ownership | Coordinating service |
| Session management | Isolated session per execution context |
| Database concurrency | Row locks and atomic updates |
| Deadlock prevention | Consistent lock ordering |
| Duplicate prevention | Idempotency and uniqueness constraints |
| Inventory | Persistent logical reservations |
| External operations | Separate transaction boundaries |
| Uncertain outcomes | Reconciliation |
| Background processing | Independent Python worker |
| Worker coordination | PostgreSQL and SKIP LOCKED |
| Abandoned tasks | Processing leases |
| Notifications | Transactional outbox |
| External providers | Replaceable implementations |
| Dependency management | Dependency injection |
| Error handling | Business exceptions |
| Observability | Logs, audit records and metrics |
| Authentication | JWT and persistent refresh tokens |
| Authorization | Backend-enforced RBAC |
| Performance | Query-first optimization |
| Relationship loading | Appropriate eager loading |
| Pagination | Database-level limit and offset |
| Caching | Cache-aside with targeted invalidation |
| Testing | Unit, integration and end-to-end |
| Infrastructure | Docker Compose initially |

---

## 39. Outstanding Architecture Decisions

The following remain to be finalized during implementation
planning or integration:

- Synchronous versus asynchronous SQLAlchemy execution.
- Exact database transaction implementation.
- Complete cross-module lock acquisition order.
- Worker scheduling and claim ownership implementation.
- Worker heartbeat and monitoring mechanism.
- Exact retry and backoff policies.
- Provider-specific payment and refund behaviour.
- WhatsApp API eligibility and template approval.
- Object storage provider.
- Reverse proxy selection.
- Hosting provider and server specifications.
- Database backup and restoration procedures.
- CI/CD pipeline.
- Production secret management.
- Cache expiration and invalidation implementation.
- Rate limiting implementation.
- Cookie, CORS and CSRF configuration.
- Owner account recovery procedure.
- Outstanding financial and procurement business rules.

These decisions must not be silently assumed during
implementation.

---

## 40. Architecture Status

High-Level Design: Draft complete.

Low-Level Design: Core architectural decisions established.

Database Design: V0.3.

API Design: V0.1.

Implementation Planning: Next stage.

The architecture has not yet been validated through executable
tests, load testing or production deployment.

The design should evolve when implementation reveals
incorrect assumptions or unnecessary complexity.

---