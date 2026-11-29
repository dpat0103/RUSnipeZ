"""Keep every user row: mark deleted and merged users instead of removing them.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True)))
    op.add_column("users", sa.Column("merged_into_id", sa.BigInteger()))
    op.create_foreign_key("users_merged_into_id_fkey", "users", "users", ["merged_into_id"], ["id"])


def downgrade() -> None:
    op.drop_constraint("users_merged_into_id_fkey", "users", type_="foreignkey")
    op.drop_column("users", "merged_into_id")
    op.drop_column("users", "deleted_at")
