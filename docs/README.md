# Project specification index

| Document | Role |
|---|---|
| [01 Project overview](01-project-overview.md) | Business context |
| [02 Requirements](02-requirements.md) | Functional and non-functional requirements |
| [03 MVP scope](03-mvp-scope.md) | Release boundaries |
| [04 Business rules](04-business-rules.md) | Business invariants and workflows |
| [05 Domain model](05-domain-model.md) | Domain responsibilities |
| [06 Database design](06-database-design.md) | Proposed logical schema V0.3 |
| [07 API design](07-api-design/README.md) | Master reference and 18 module specifications V0.1 |
| [08 System architecture](08-system-architecture.md) | HLD and LLD V0.2 |
| [09 Implementation plan](09-imlementation-plan.md) | Milestones and acceptance criteria V0.1 |

## Precedence and known issues
- These numbered documents are preserved exactly as uploaded. The earlier reconstructed summaries have been excluded.
- The later implementation plan explicitly selects asynchronous execution (FastAPI, AsyncSession, asyncpg, httpx, asyncio). This supersedes the older architecture section 39 item that leaves synchronous versus asynchronous execution undecided.
- API modules 09–10 were approved for M4 on 2026-12-13, including independent payment checkouts and database-backed public rate limits. Module 11 Payments and the payment portion of module 18 Webhooks were approved for M5 on 2026-12-13. The Procurement lifecycle in module 07 and M6 fulfilment routes in module 10 were approved on 2026-12-14, with MOQ, deadline, receipt and READY decisions recorded in their specifications and database design. Refunds module 12, Rollovers module 13, paid cancellation in module 10, and refund webhooks in module 18 were approved for M7 on 2026-12-14. Notifications module 14, Reporting module 15 and WhatsApp status webhooks in module 18 were approved for M8 on 2026-12-14, including XLSX exports and the policy decisions recorded there. Modules 16–17 remain proposed. Module 08 Pricing was approved for M3 implementation with the decisions recorded in its specification.
- Resolve conflicts between specifications with the human owner before implementing the affected task. Do not silently invent financial or procurement policy. Consult outstanding decisions in the database design, architecture and implementation plan.
- The implementation plan's original filename contains a spelling error (`09-imlementation-plan.md`); it is intentionally retained to preserve paths.
- Render deployment is an optional deployment approach discussed later; it is not an approved replacement for the Docker Compose baseline. Decide hosting during M9.

See the [WhatsApp commerce guide](whatsapp-commerce.md) for conversation routes, local simulation, rollout and verification. The integration extends the M8 transactional messaging scope.
