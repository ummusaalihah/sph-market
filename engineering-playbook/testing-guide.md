# Testing guide

Tests verify expected behaviour derived from requirements, not merely the generated implementation. Use Arrange, Act, Assert. Cover normal, boundary, invalid and failure cases; test concurrency and security where relevant.

## Test levels
- Unit: isolated real calculations and business rules; fast, no database where unnecessary.
- Integration: real components together; PostgreSQL for transactions, constraints and locks. Use independent sessions for concurrent operations.
- End-to-end: complete user/business workflows through API or UI; controlled external providers where suitable.
- Provider integration: separately verify real adapters using supported sandbox/test environments.

## TDD
Red: write test, verify it fails for the expected reason. Green: minimum correct implementation. Refactor: improve structure, rerun tests. Repeat. Use test-first for critical rules; choose proportionate testing for routine work.

## Test integrity
Human reviews expected inputs, outputs and assertions. Once approved, AI must not modify existing test code without explicit authorization, including fixtures or configuration that undermine tests. Never skip, weaken, delete or change expected results to hide failure. Report suspected test defects and seek approval. New tests may be added within task scope.

## Python setup
Use pytest, pytest-asyncio, HTTPX ASGITransport and an isolated PostgreSQL test database for async FastAPI projects. Configure application lifespan explicitly if needed. `conftest.py` holds reusable fixtures; introduce only as needed. Engine can be session-scoped if event-loop lifetime is compatible; sessions function-scoped and never shared across concurrent tasks. Use yield/finally cleanup. Separate database credentials and guard destructive cleanup against development/production targets.

Test isolation: prefer outer transaction rollback with appropriate savepoints for ordinary tests; use committed setup and controlled cleanup or disposable databases for true concurrent transactions. Tests must not rely on run order. A new session alone does not isolate persisted data.

## Mocking
Mock external network dependencies, not the behaviour under test. AsyncMock can return controlled responses or raise timeouts; prefer contract-aware mocks/fakes. Test actual business logic and real database locking. Separate provider sandbox tests validate integration assumptions. Never use real money or customer messages in routine tests.

## Examples (illustrative)
```python
from decimal import Decimal

def test_minimum_deposit():
    assert is_qualified(Decimal('10000'), Decimal('5000')) is True
```
Also test just below 50%, zero payment, invalid negative inputs and invalid totals according to the documented rules. A concurrency test for the last stock unit should assert one success, one rejection and zero remaining stock using independent sessions. Payment tests should cover mismatched currency/amount, duplicate events and timeout uncertainty.

## Verification
Run focused tests first, then relevant regressions and full suite as appropriate. Record command, actual result and skipped/not-run tests. A green suite is evidence, not proof of all correctness. Review code and coverage of requirements independently.
