"""Storefront policy snapshots, brand receipts, category hierarchy and FX scheduling."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "8fdc80117e41"
down_revision = "efa230af15cb"


def additions():
    return {
        "categories": [
            sa.Column("parent_id", sa.Uuid(), sa.ForeignKey("categories.id")),
            sa.Column("image_url", sa.Text()),
            sa.Column(
                "featured", sa.Boolean(), nullable=False, server_default=sa.false()
            ),
            sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("seo_title", sa.String(150)),
            sa.Column("seo_description", sa.String(320)),
        ],
        "orders": [
            sa.Column("accepted_documents", JSONB()),
            sa.Column("accepted_at", sa.DateTime(timezone=True)),
        ],
        "customers": [
            sa.Column("whatsapp_verified_at", sa.DateTime(timezone=True)),
            sa.Column("whatsapp_changed_at", sa.DateTime(timezone=True)),
        ],
        "payments": [
            sa.Column("receipt_pdf", sa.LargeBinary()),
            sa.Column("receipt_sha256", sa.String(64)),
            sa.Column("receipt_snapshot", JSONB()),
            sa.Column("receipt_next_attempt", sa.DateTime(timezone=True)),
        ],
        "notifications": [
            sa.Column("payment_id", sa.Uuid(), sa.ForeignKey("payments.id"))
        ],
        "currency_settings": [
            sa.Column("revision", sa.Integer(), nullable=False, server_default="1"),
            sa.Column("next_refresh_at", sa.DateTime(timezone=True)),
            sa.Column("last_success_at", sa.DateTime(timezone=True)),
            sa.Column("last_error", sa.String(80)),
            sa.Column("failures", sa.Integer(), nullable=False, server_default="0"),
        ],
    }


def upgrade():
    for table, columns in additions().items():
        for col in columns:
            op.add_column(table, col)
    op.create_index("ix_categories_parent_id", "categories", ["parent_id"])
    op.execute(
        "UPDATE notifications n SET payment_id=p.id FROM payments p WHERE n.order_id=p.order_id AND n.event_type IN ('payment_confirmed','balance_payment_confirmed') AND n.idempotency_key = n.event_type || ':' || p.id::text"
    )


def downgrade():
    for table, columns in reversed(list(additions().items())):
        for col in columns:
            op.drop_column(table, col.name)
