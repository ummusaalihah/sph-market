"""Seed the public custom request contact on the singleton business settings."""

import sqlalchemy as sa
from alembic import op

revision = "b29c6170a4fd"
down_revision = "8fdc80117e41"


def upgrade():
    op.add_column(
        "business_settings",
        sa.Column(
            "whatsapp_number",
            sa.String(16),
            nullable=False,
            server_default="+2347047910399",
        ),
    )


def downgrade():
    op.drop_column("business_settings", "whatsapp_number")
