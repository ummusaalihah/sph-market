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

## Project constraints
Follow the root AGENTS.md and relevant docs. Async FastAPI/SQLAlchemy, PostgreSQL, modular monolith. No independent repository commits, no external I/O under locks, no speculative changes to business rules. Protect approved tests and report verification honestly.

Read `docs/README.md` for document precedence and known inconsistencies. The original numbered specifications are authoritative; the implementation plan selects asynchronous execution.
