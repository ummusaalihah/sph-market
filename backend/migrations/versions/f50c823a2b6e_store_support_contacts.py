"""Separate the WhatsApp bot and customer support inbox from custom requests."""

import sqlalchemy as sa
from alembic import op

revision = "f50c823a2b6e"
down_revision = "b29c6170a4fd"


def upgrade():
    op.add_column(
        "business_settings",
        sa.Column(
            "whatsapp_bot_number",
            sa.String(16),
            nullable=False,
            server_default="+2347047910399",
        ),
    )
    op.add_column(
        "business_settings",
        sa.Column(
            "support_email",
            sa.String(254),
            nullable=False,
            server_default="support@sphmarket.com",
        ),
    )
    op.execute("UPDATE business_settings SET whatsapp_bot_number = whatsapp_number")


def downgrade():
    op.drop_column("business_settings", "support_email")
    op.drop_column("business_settings", "whatsapp_bot_number")
