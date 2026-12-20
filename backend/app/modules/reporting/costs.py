"""Private, audited cost records. They do not change order or payment amounts."""

from decimal import Decimal
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.exceptions import ConflictError, ResourceNotFoundError
from app.db.base import Base
from app.db.mixins import TimestampMixin
from app.modules.audit.service import record_audit
from app.modules.orders.models import Order


class OrderCost(TimestampMixin, Base):
    __tablename__ = "order_costs"
    __table_args__ = (
        CheckConstraint(
            "goods >= 0 AND freight >= 0 AND other >= 0 AND version > 0",
            name="ck_order_costs",
        ),
    )
    order_id: Mapped[UUID] = mapped_column(
        Uuid, ForeignKey("orders.id"), primary_key=True
    )
    goods: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    freight: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    other: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    version: Mapped[int]
    updated_by: Mapped[UUID] = mapped_column(Uuid, ForeignKey("users.id"))

    def values(self):
        return {
            "goods": f"{self.goods:.2f}",
            "freight": f"{self.freight:.2f}",
            "other": f"{self.other:.2f}",
            "version": self.version,
        }


async def record_costs(session, identifier, user, data, request_id):
    order = await session.get(
        Order, identifier, with_for_update=True, populate_existing=True
    )
    if not order:
        raise ResourceNotFoundError()
    if order.status != "completed" or not order.completed_at:
        raise ConflictError("Costs can only be recorded after fulfilment.")
    if order.currency != data.currency:
        raise ConflictError("Check the currency on this order.")
    row = await session.get(OrderCost, identifier, populate_existing=True)
    old = row.values() if row else None
    if row and (row.goods, row.freight, row.other) == (
        data.goods,
        data.freight,
        data.other,
    ):
        return old
    if (row.version if row else 0) != data.version:
        raise ConflictError(
            "Costs changed since you opened the form. Reload the order before saving."
        )
    if not row:
        row = OrderCost(order_id=identifier)
        session.add(row)
    row.goods, row.freight, row.other = data.goods, data.freight, data.other
    row.updated_by = user.id
    row.version = data.version + 1
    result = row.values()
    await record_audit(
        session,
        actor_type="user",
        actor_id=user.id,
        action="financial.costs.update",
        entity_type="order_costs",
        entity_id=str(identifier),
        old_values=old,
        new_values=result,
        request_id=request_id,
    )
    await session.commit()
    return result
