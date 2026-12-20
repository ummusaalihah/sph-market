"""Keep deleted offers for order references while freeing the purchase option."""

import sqlalchemy as sa
from alembic import op

revision = "f9064b71a28d"
down_revision = "f50c823a2b6e"


def upgrade():
    op.add_column(
        "purchase_offers", sa.Column("deleted_at", sa.DateTime(timezone=True))
    )
    op.create_check_constraint(
        "ck_deleted_offer_inactive",
        "purchase_offers",
        "deleted_at IS NULL OR NOT is_active",
    )


def downgrade():
    op.drop_constraint("ck_deleted_offer_inactive", "purchase_offers", type_="check")
    op.drop_column("purchase_offers", "deleted_at")
