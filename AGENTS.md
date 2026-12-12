# Repository AI instructions

- Read only relevant specifications and inspect existing patterns before edits.
- Work within the assigned task; report blockers and request approval for scope expansion.
- Preserve human changes. Do not commit, push, reset or perform destructive actions without authorization.
- Treat human-approved tests as immutable unless explicitly authorized. Never weaken, skip or delete them or bypass their fixtures/configuration. Report suspected test defects.
- Add focused tests within scope; derive expected behaviour from requirements.
- Keep changes small, maintainable and consistent with architecture. Avoid speculative abstractions.
- Never expose secrets or use production data/services in routine tests.
- Run relevant checks and report actual commands/results, changed files, assumptions and unverified items. Never claim tests passed if not run.
- When repeated fixes fail, stop speculative edits and report evidence/root-cause uncertainty.

## SMH Market
Read docs/09-imlementation-plan.md for the current milestone, docs/08-system-architecture.md for technical constraints, and relevant business/database/API specifications. Use async FastAPI, SQLAlchemy and PostgreSQL; modular monolith. Router handles HTTP, service owns business operations and transaction, repositories never independently commit. Keep database locks out of external network calls. Financial operations require idempotency, reconciliation, Decimal/kobo and audit. Protect inventory with real database concurrency control. Do not invent unresolved business rules. Begin with M0 only unless explicitly assigned otherwise. The numbered documents in docs/ are the original detailed specifications. Read docs/README.md for precedence and known inconsistencies. Proposed rules and endpoints require confirmation before implementation. The asynchronous decision in the implementation plan supersedes the unresolved execution-model item in the architecture document.

## Repository Structure

This project uses a monorepo.

- backend/: FastAPI modular monolith.
- frontend/: Next.js application.
- docs/: Authoritative project specifications.
- engineering-playbook/: Development workflow.
- compose.yaml: Shared container infrastructure.

Run Python commands from backend/.

Use uv for Python dependency management and execution.

Do not initialize separate Git repositories inside
backend/ or frontend/.

Backend configuration belongs in backend/.env.
Docker Compose configuration belongs in the root .env.

Never commit actual environment secrets.