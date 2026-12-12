# 02. Users and RBAC API

Version 0.1 · 2026-12-11 · Reviewed in conversation; consolidated

[Master API reference](README.md)

## Purpose

Owner manages staff identities and assigned roles.

All paths below are relative to `/api/v1`. See the master reference for common conventions and error responses.

## Endpoints

| Method | Path | Access / permission | Success | Request → response / purpose |
|---|---|---|---|---|
| POST | `/users` | Owner: users.create | 201 | full_name, username, email, password, role_id → profile |
| GET | `/users` | Owner: users.read | 200 | search, role_id, is_active, limit, offset → list |
| GET | `/users/{id}` | Owner: users.read | 200 | Staff profile |
| PATCH | `/users/{id}` | Owner: users.update | 200 | full_name, username, email → profile |
| PATCH | `/users/{id}/role` | Owner: users.change_role | 200 | role_id → updated profile |
| PATCH | `/users/{id}/status` | Owner: users.change_status | 200 | is_active, reason on deactivation → profile |
| POST | `/users/{id}/reset-password` | Owner: users.reset_password | 204 | new_password → invalidate sessions |
| GET | `/roles` | Owner: roles.read | 200 | List seeded roles |
| GET | `/roles/{id}` | Owner: roles.read | 200 | Role and permissions |
| GET | `/permissions` | Owner: permissions.read | 200 | Permission codes and descriptions |

## Business rules

- Single protected owner cannot be reassigned, deactivated or deleted; administrative password reset targets staff only.
- No public staff registration or destructive user deletion.
- Role changes take effect on subsequent authorization checks; password reset/deactivation revoke sessions atomically.
- Unique normalized username/email; never expose hashes.

## Illustrative journey

```mermaid
flowchart TD
A[Owner opens staff management] --> B[GET /users]
B --> C{Operation}
C -->|Create| D[GET /roles then POST /users]
C -->|Edit| E[PATCH /users/id]
C -->|Role| F[PATCH /users/id/role]
C -->|Deactivate| G[PATCH /users/id/status]
C -->|Reset| H[POST /users/id/reset-password]
G --> I[Revoke sessions]
H --> I
D --> J[Audit and commit]
E --> J
F --> J
I --> J
```

## Database dependencies

users, roles, permissions, role_permissions, refresh_tokens, audit_logs

## Design notes / acceptance checks

First-login password change and owner recovery remain unresolved. No dynamic role CRUD in MVP.
