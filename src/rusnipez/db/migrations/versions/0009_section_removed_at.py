"""Keep sections Rutgers stops listing, marked with when they were removed.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Sections dropped before this migration were deleted and cannot be restored;
    # from now on catalog sync marks them instead.
    op.add_column("sections", sa.Column("removed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.execute("DELETE FROM sections WHERE removed_at IS NOT NULL")
    op.drop_column("sections", "removed_at")
