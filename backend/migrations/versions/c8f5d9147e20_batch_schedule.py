"""Allow schedule changes in the notification outbox."""

import sqlalchemy as sa
from alembic import op

revision = "c8f5d9147e20"
down_revision = "ab8d4278c513"

ORIGINAL = "'order_received','payment_confirmed','balance_payment_confirmed','order_ready','order_cancelled','refund_confirmed','moq_unsuccessful','moq_rollover_confirmed'"


def change(events):
    op.drop_constraint("ck_notifications_event", "notifications", type_="check")
    op.create_check_constraint(
        "ck_notifications_event", "notifications", f"event_type IN ({events})"
    )


def upgrade():
    change(ORIGINAL + ",'batch_schedule_changed'")


def downgrade():
    if op.get_bind().scalar(
        sa.text(
            "SELECT 1 FROM notifications WHERE event_type='batch_schedule_changed' LIMIT 1"
        )
    ):
        raise RuntimeError("Schedule notification history requires this schema")
    change(ORIGINAL)
