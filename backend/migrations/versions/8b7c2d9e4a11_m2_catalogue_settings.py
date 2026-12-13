"""M2 catalogue and business settings.

Revision ID: 8b7c2d9e4a11
Revises: 47ed1b0d9b54
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "8b7c2d9e4a11"
down_revision = "47ed1b0d9b54"
branch_labels = None
depends_on = None


def timestamps():
    return [
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    ]


def upgrade():
    op.create_table(
        "categories",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.String(100), nullable=False, unique=True),
        sa.Column("slug", sa.String(120), nullable=False, unique=True),
        sa.Column("description", sa.Text()),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        *timestamps(),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("category_id", sa.Uuid(), sa.ForeignKey("categories.id")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(250), nullable=False, unique=True),
        sa.Column("description", sa.Text()),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column("created_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        *timestamps(),
    )
    op.create_index("ix_products_category_id", "products", ["category_id"])
    op.create_table(
        "product_variants",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "product_id", sa.Uuid(), sa.ForeignKey("products.id"), nullable=False
        ),
        sa.Column("sku", sa.String(100), nullable=False, unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column(
            "attributes",
            postgresql.JSONB(),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "stock_quantity", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.Column(
            "is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
        sa.CheckConstraint(
            "stock_quantity >= 0", name="ck_product_variants_stock_nonnegative"
        ),
        *timestamps(),
    )
    op.create_index(
        "ix_product_variants_product_id", "product_variants", ["product_id"]
    )
    op.create_index(
        "uq_product_variants_product_attributes",
        "product_variants",
        ["product_id", "attributes"],
        unique=True,
        postgresql_using="btree",
    )
    op.create_table(
        "product_images",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "product_id", sa.Uuid(), sa.ForeignKey("products.id"), nullable=False
        ),
        sa.Column("variant_id", sa.Uuid(), sa.ForeignKey("product_variants.id")),
        sa.Column("image_url", sa.Text(), nullable=False),
        sa.Column("storage_key", sa.Text(), nullable=False),
        sa.Column("alt_text", sa.String(255)),
        sa.Column(
            "sort_order", sa.Integer(), server_default=sa.text("0"), nullable=False
        ),
        sa.CheckConstraint(
            "sort_order >= 0", name="ck_product_images_sort_nonnegative"
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
    )
    op.create_index("ix_product_images_product_id", "product_images", ["product_id"])
    op.create_index("ix_product_images_variant_id", "product_images", ["variant_id"])
    op.create_table(
        "business_settings",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("price_update_mode", sa.String(20), nullable=False),
        sa.Column("default_markup_percentage", sa.Numeric(7, 2), nullable=False),
        sa.Column("exchange_rate_buffer_percentage", sa.Numeric(7, 2), nullable=False),
        sa.Column("rate_refresh_interval_minutes", sa.Integer(), nullable=False),
        sa.Column("rate_max_age_minutes", sa.Integer(), nullable=False),
        sa.Column("standard_refund_percentage", sa.Numeric(7, 2), nullable=False),
        sa.Column("preorder_deposit_percentage", sa.Numeric(7, 2), nullable=False),
        sa.Column("quote_validity_minutes", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint("id = 1", name="ck_business_settings_singleton"),
        sa.CheckConstraint(
            "price_update_mode IN ('automatic', 'approval')",
            name="ck_business_settings_price_mode",
        ),
        sa.CheckConstraint(
            "default_markup_percentage >= 0 AND exchange_rate_buffer_percentage >= 0",
            name="ck_business_settings_nonnegative",
        ),
        sa.CheckConstraint(
            "rate_refresh_interval_minutes > 0 AND rate_max_age_minutes > 0 AND quote_validity_minutes > 0",
            name="ck_business_settings_intervals",
        ),
        sa.CheckConstraint(
            "standard_refund_percentage BETWEEN 0 AND 100",
            name="ck_business_settings_refund",
        ),
        sa.CheckConstraint(
            "preorder_deposit_percentage BETWEEN 50 AND 100",
            name="ck_business_settings_deposit",
        ),
    )
    op.execute(
        "INSERT INTO business_settings (id, price_update_mode, default_markup_percentage, exchange_rate_buffer_percentage, rate_refresh_interval_minutes, rate_max_age_minutes, standard_refund_percentage, preorder_deposit_percentage, quote_validity_minutes) VALUES (1, 'approval', 0, 0, 60, 120, 90, 50, 15) ON CONFLICT (id) DO NOTHING"
    )


def downgrade():
    op.drop_table("business_settings")
    op.drop_index("ix_product_images_variant_id", table_name="product_images")
    op.drop_index("ix_product_images_product_id", table_name="product_images")
    op.drop_table("product_images")
    op.drop_index(
        "uq_product_variants_product_attributes", table_name="product_variants"
    )
    op.drop_index("ix_product_variants_product_id", table_name="product_variants")
    op.drop_table("product_variants")
    op.drop_index("ix_products_category_id", table_name="products")
    op.drop_table("products")
    op.drop_table("categories")
