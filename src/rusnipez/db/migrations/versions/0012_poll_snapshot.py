"""Store each poll's open-set fingerprint so the change guard survives restarts.

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SHA-256 hex of the sorted open set; NULL for errors and older rows.
    op.add_column("polls", sa.Column("snapshot", sa.String(64)))


def downgrade() -> None:
    op.drop_column("polls", "snapshot")
