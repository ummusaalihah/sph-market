from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.audit.models import AuditLog


def sanitize(values):
    if isinstance(values, dict):
        return {
            key: sanitize(value)
            for key, value in values.items()
            if not any(
                word in key.lower()
                for word in (
                    "password",
                    "token",
                    "secret",
                    "credential",
                    "authorization",
                    "cookie",
                )
            )
        }
    if isinstance(values, list):
        return [sanitize(value) for value in values]
    return values


async def record_audit(
    session: AsyncSession,
    *,
    actor_type: str,
    action: str,
    entity_type: str,
    entity_id: str,
    actor_id: UUID | None = None,
    customer_actor_id: UUID | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
    description: str | None = None,
    request_id: str | None = None,
) -> AuditLog:
    entry = AuditLog(
        actor_type=actor_type,
        actor_id=actor_id,
        customer_actor_id=customer_actor_id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        old_values=sanitize(old_values),
        new_values=sanitize(new_values),
        description=description,
        request_id=request_id,
    )
    session.add(entry)
    return entry
