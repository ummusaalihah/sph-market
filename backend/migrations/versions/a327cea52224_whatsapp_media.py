"""whatsapp_media

Revision ID: a327cea52224
Revises: d18f6236c461
Create Date: 2026-12-21 12:33:34.545123

"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "a327cea52224"
down_revision: str | Sequence[str] | None = "d18f6236c461"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("whatsapp_handoffs", sa.Column("order_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "whatsapp_handoffs_order_id_fkey",
        "whatsapp_handoffs",
        "orders",
        ["order_id"],
        ["id"],
    )
    op.add_column(
        "whatsapp_messages", sa.Column("attachment", sa.LargeBinary(), nullable=True)
    )
    op.add_column("whatsapp_messages", sa.Column("mime", sa.String(), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("whatsapp_messages", "mime")
    op.drop_column("whatsapp_messages", "attachment")
    op.drop_constraint(
        "whatsapp_handoffs_order_id_fkey", "whatsapp_handoffs", type_="foreignkey"
    )
    op.drop_column("whatsapp_handoffs", "order_id")
