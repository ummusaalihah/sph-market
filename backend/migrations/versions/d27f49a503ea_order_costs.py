"""Owner-recorded direct costs per completed order."""

import sqlalchemy as sa
from alembic import op

revision = "d27f49a503ea"
down_revision = "c8f5d9147e20"


def upgrade():
    op.create_table(
        "order_costs",
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("orders.id"), primary_key=True),
        *(
            sa.Column(k, sa.Numeric(14, 2), nullable=False)
            for k in ("goods", "freight", "other")
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        *(
            sa.Column(
                k,
                sa.DateTime(timezone=True),
                nullable=False,
                server_default=sa.func.now(),
            )
            for k in ("created_at", "updated_at")
        ),
        sa.CheckConstraint(
            "goods >= 0 AND freight >= 0 AND other >= 0 AND version > 0",
            name="ck_order_costs",
        ),
    )


def downgrade():
    if op.get_bind().scalar(sa.text("SELECT 1 FROM order_costs LIMIT 1")):
        raise RuntimeError("Archive recorded costs before removing this schema.")
    op.drop_table("order_costs")
