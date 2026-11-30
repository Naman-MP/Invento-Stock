"""Record inventory confirmation requests for exact idempotency.

Revision ID: 20261129_02
Revises: 20261128_01
"""

from alembic import op
import sqlalchemy as sa

revision = "20261129_02"
down_revision = "20261128_01"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "inventory_requests",
        sa.Column("request_id", sa.String(length=36), primary_key=True),
        sa.Column("operations", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("inventory_requests")
