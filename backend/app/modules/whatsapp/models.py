from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.mixins import TimestampMixin


class Conversation(TimestampMixin, Base):
    __tablename__ = "whatsapp_conversations"
    __table_args__ = (
        UniqueConstraint("provider", "business", "sender"),
        Index("ix_wa_activity", "provider", "updated_at"),
    )
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    provider: Mapped[str]
    business: Mapped[str]
    sender: Mapped[str]
    state: Mapped[str] = mapped_column(default="idle")
    context: Mapped[dict] = mapped_column(JSONB, default=dict)
    mode: Mapped[str] = mapped_column(default="bot")
    assigned: Mapped[UUID | None] = mapped_column(ForeignKey("users.id"))
    reason: Mapped[str | None]
    unread: Mapped[bool] = mapped_column(default=False)
    outage: Mapped[bool] = mapped_column(default=False)
    last_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(TimestampMixin, Base):
    __tablename__ = "whatsapp_messages"
    __table_args__ = (
        UniqueConstraint("provider", "business", "external"),
        Index("ix_wa_history", "conversation_id", "id"),
        Index("ix_wa_queue", "status", "due"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("whatsapp_conversations.id")
    )
    provider: Mapped[str]
    business: Mapped[str]
    external: Mapped[str | None]
    direction: Mapped[str]
    content: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str]
    stamp: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    due: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(default=0)
    attachment: Mapped[bytes | None] = mapped_column(deferred=True)
    mime: Mapped[str | None]
    error: Mapped[str | None]
    transition: Mapped[str | None]


class Handoff(TimestampMixin, Base):
    __tablename__ = "whatsapp_handoffs"
    digest: Mapped[str] = mapped_column(primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("whatsapp_conversations.id"), index=True
    )
    device: Mapped[str | None]
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey("orders.id"))
    expires: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    checkout_key: Mapped[str | None] = mapped_column(unique=True)
    cart: Mapped[dict] = mapped_column(JSONB)
