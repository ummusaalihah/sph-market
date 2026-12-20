"""Store only guest token digests and verified payment facts."""

import sqlalchemy as sa
from alembic import op

revision = "efa230af15cb"
down_revision = "daa323c83735"


def upgrade():
    op.add_column("orders", sa.Column("guest_digest", sa.String(64)))
    op.create_index("ix_orders_guest_digest", "orders", ["guest_digest"])
    op.add_column("orders", sa.Column("messaging_allowed", sa.Boolean()))
    for name in ("balance_at_issue", "provider_fee"):
        op.add_column("payments", sa.Column(name, sa.Numeric(14, 2)))


def downgrade():
    for name in ("balance_at_issue", "provider_fee"):
        op.drop_column("payments", name)
    op.drop_column("orders", "messaging_allowed")
    op.drop_column("orders", "guest_digest")
