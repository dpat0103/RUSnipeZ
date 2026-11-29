"""Record when each user was last active.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("last_active_at", sa.DateTime(timezone=True)))
    # Best evidence for existing users: their newest watch or alert action.
    op.execute("""
        UPDATE users u SET last_active_at = (
            SELECT max(at) FROM (
                SELECT max(w.created_at) AS at FROM watches w WHERE w.user_id = u.id
                UNION ALL
                SELECT max(a.acted_at) FROM alerts a
                  JOIN watches w ON w.id = a.watch_id
                 WHERE w.user_id = u.id
            ) evidence
        )
    """)


def downgrade() -> None:
    op.drop_column("users", "last_active_at")
