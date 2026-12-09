"""Record when a Discord member is found to have left the server.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("identities", sa.Column("left_server_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("identities", "left_server_at")
