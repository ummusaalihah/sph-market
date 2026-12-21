from datetime import UTC, datetime

from app.core.exceptions import ConflictError, PermissionDeniedError
from app.modules.audit.service import record_audit

from .schemas import Content
from .service import enqueue, open_window, pause


async def manage(session, chat, user, data):
    action = data.action
    old = {"mode": chat.mode, "assigned": str(chat.assigned)}
    if action == "assign":
        if not any(p.code == "conversations.assign" for p in user.role.permissions):
            raise PermissionDeniedError()
        chat.assigned = data.assigned
    elif action == "read":
        chat.unread = False
    elif action == "note":
        enqueue(session, chat, Content(text=data.text), "note")
    elif chat.assigned and chat.assigned != user.id:
        raise ConflictError("Assigned to another staff member")
    elif action == "takeover":
        await pause(session, chat, chat.reason or "Staff takeover")
        chat.assigned = user.id
        chat.unread = False
    elif action == "reply":
        if chat.mode != "human" or chat.assigned != user.id:
            raise ConflictError("Take over this conversation first")
        if not open_window(chat):
            raise ConflictError("Wait for a new customer message")
        enqueue(session, chat, Content(text=data.text), "staff")
        chat.unread = False
    elif action in ("resume", "resolve"):
        chat.mode = "bot" if action == "resume" else "resolved"
        chat.reason = chat.assigned = None
        chat.unread = False
        chat.state = "idle"
        chat.context = {**chat.context, "actions": []}
    if action != "read":
        chat.updated_at = datetime.now(UTC)
        await record_audit(
            session,
            actor_type="user",
            actor_id=user.id,
            action="whatsapp." + action,
            entity_type="whatsapp_conversations",
            entity_id=str(chat.id),
            old_values=old,
            new_values={"mode": chat.mode, "assigned": str(chat.assigned)},
        )
    await session.commit()
