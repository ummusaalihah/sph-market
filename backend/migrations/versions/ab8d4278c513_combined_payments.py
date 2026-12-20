"""Link independent allocations to a single verified provider checkout."""

import sqlalchemy as sa
from alembic import op

revision = "ab8d4278c513"
down_revision = "f9064b71a28d"


def upgrade():
    op.add_column(
        "payments",
        sa.Column(
            "combined_reference",
            sa.String(100),
            sa.ForeignKey("payments.reference", name="fk_payment_anchor"),
        ),
    )
    op.add_column("payments", sa.Column("combined_total", sa.Numeric(14, 2)))
    op.add_column("payments", sa.Column("combined_key", sa.String(64)))
    op.create_unique_constraint("uq_combined_key", "payments", ["combined_key"])
    op.create_unique_constraint(
        "uq_combined_payment_order", "payments", ["combined_reference", "order_id"]
    )
    op.create_check_constraint(
        "ck_combined_checkout",
        "payments",
        "(combined_reference IS NULL AND combined_total IS NULL) OR (combined_reference IS NOT NULL AND combined_total IS NOT NULL AND combined_total > amount AND (combined_reference = reference OR (provider_transaction_id IS NULL AND actual_received_amount IS NULL AND provider_fee IS NULL)))",
    )
    op.drop_constraint("ck_payments_application", "payments", type_="check")
    op.create_check_constraint(
        "ck_payments_application",
        "payments",
        "applied_amount = 0 OR (status = 'successful' AND verified_at IS NOT NULL AND ((actual_received_amount IS NOT NULL AND applied_amount <= actual_received_amount) OR (combined_reference IS NOT NULL AND combined_reference <> reference AND applied_amount = amount)))",
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT 1 FROM payments WHERE combined_reference IS NOT NULL LIMIT 1")
    ):
        raise RuntimeError("Combined payment history requires this schema")
    op.drop_constraint("ck_payments_application", "payments", type_="check")
    op.create_check_constraint(
        "ck_payments_application",
        "payments",
        "applied_amount = 0 OR (status = 'successful' AND verified_at IS NOT NULL AND actual_received_amount IS NOT NULL AND applied_amount <= actual_received_amount)",
    )
    for name in (
        "ck_combined_checkout",
        "uq_combined_payment_order",
        "uq_combined_key",
        "fk_payment_anchor",
    ):
        op.drop_constraint(name, "payments")
    for name in ("combined_reference", "combined_total", "combined_key"):
        op.drop_column("payments", name)
