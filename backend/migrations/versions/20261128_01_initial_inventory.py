"""Create inventory tables.

Revision ID: 20261128_01
Revises:
"""

from alembic import op
import sqlalchemy as sa

revision = "20261128_01"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "products",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("unit", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("quantity >= 0", name="ck_products_nonnegative_quantity"),
        sa.CheckConstraint("unit IN ('packets','kg','pieces','bottles','litres','boxes')", name="ck_products_unit"),
    )
    op.create_index("ix_products_name", "products", ["name"], unique=True)
    op.create_index("ix_products_sku", "products", ["sku"], unique=True)
    op.create_table(
        "stock_movements",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("product_id", sa.String(length=36), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("action", sa.String(length=16), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("previous_quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("new_quantity", sa.Numeric(12, 3), nullable=False),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False),
        sa.Column("request_id", sa.String(length=36), nullable=False),
        sa.CheckConstraint("action IN ('increase','decrease')", name="ck_movements_action"),
        sa.CheckConstraint("quantity > 0", name="ck_movements_positive_quantity"),
        sa.CheckConstraint("previous_quantity >= 0", name="ck_movements_previous_nonnegative"),
        sa.CheckConstraint("new_quantity >= 0", name="ck_movements_new_nonnegative"),
        sa.UniqueConstraint("request_id", "product_id", name="uq_movements_request_product"),
    )
    op.create_index("ix_stock_movements_product_id", "stock_movements", ["product_id"])
    op.create_index("ix_stock_movements_request_id", "stock_movements", ["request_id"])


def downgrade() -> None:
    op.drop_table("stock_movements")
    op.drop_table("products")
