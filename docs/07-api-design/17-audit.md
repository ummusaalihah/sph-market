# 17. Audit API

Version 0.1 · 2026-12-11 · Proposed; not yet reviewed with owner

[Master API reference](README.md)

## Purpose

Expose append-only activity history to authorized owner.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| GET | `/admin/audit-logs` | Owner: audit_logs.read | 200 | actor, action, entity_type, entity_id, date, request_id, pagination → sanitized records |
| GET | `/admin/audit-logs/{id}` | Owner: audit_logs.read | 200 | Single audit record |

## Business rules

- No create/update/delete endpoints; logs written internally alongside significant business changes.
- Record actor type and applicable actor identity, old/new values, request context and time.
- Never store passwords, raw tokens, payment credentials or guest tracking credentials; minimize personal data.
- Owner-only access; historical records retained according to agreed retention and legal policy.

## Illustrative journey

```mermaid
flowchart TD
A[Business mutation] --> B[Capture actor and safe changed fields]
B --> C[Write audit in same transaction]
C --> D[Commit]
E[Owner GET audit logs] --> F[Authorize and apply filters]
F --> G[Return sanitized history]
```

## Database dependencies

audit_logs, users, customers

## Design notes / acceptance checks

Audit retention, redaction rules and privileged database access controls need implementation review.
