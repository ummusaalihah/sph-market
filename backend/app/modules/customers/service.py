from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.modules.audit.service import record_audit
from app.modules.customers.models import Customer
from app.modules.customers.schemas import CustomerContact, CustomerPatch


async def find_or_create_guest(
    session: AsyncSession, contact: CustomerContact
) -> Customer:
    """Resolve a guest by phone without letting an unverified buyer edit its profile.

    The transaction-scoped advisory lock serializes concurrent first checkouts
    for the same normalized phone. The unique constraint remains the final guard.
    The caller owns the transaction containing this lookup and the new order.
    """
    await session.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"),
        {"key": f"customer:{contact.phone_number}"},
    )
    customer = await session.scalar(
        select(Customer).where(Customer.phone_number == contact.phone_number)
    )
    if customer is None:
        customer = Customer(**contact.model_dump(exclude={"whatsapp_consent"}))
        if contact.whatsapp_consent:
            customer.whatsapp_consent_at = datetime.now(UTC)
        session.add(customer)
        await session.flush()
    return customer


async def update_customer(
    session: AsyncSession, identifier: UUID, changes: CustomerPatch, actor_id: UUID
) -> Customer:
    customer = await session.scalar(
        select(Customer).where(Customer.id == identifier).with_for_update()
    )
    if customer is None:
        raise ResourceNotFoundError()
    values = changes.model_dump(exclude_unset=True)
    if not values or any(value is None for value in values.values()):
        raise ValueError("At least one non-null contact field is required")
    phone_changed = (
        "phone_number" in values and values["phone_number"] != customer.phone_number
    )
    for field, value in values.items():
        if field == "whatsapp_consent":
            customer.whatsapp_changed_at = datetime.now(UTC)
            customer.whatsapp_consent_at = (
                customer.whatsapp_changed_at if value else None
            )
        else:
            setattr(customer, field, value)
    if phone_changed:
        customer.phone_verified_at = None
        customer.whatsapp_verified_at = None
        customer.whatsapp_changed_at = datetime.now(UTC)
        customer.whatsapp_consent_at = None
    await record_audit(
        session,
        actor_type="user",
        actor_id=actor_id,
        action="customers.update",
        entity_type="customers",
        entity_id=str(identifier),
        new_values={"changed_fields": sorted(values)},
    )
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise ConflictError("Phone number already belongs to another customer") from exc
    return customer
