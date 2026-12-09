"""Remember where each alert was sent, to mark it when the seat closes again.

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Alerts sent before this have no reference and are never edited.
    op.add_column("alert_deliveries", sa.Column("message_ref", sa.Text()))
    op.add_column("alert_deliveries", sa.Column("closed_shown_at", sa.DateTime(timezone=True)))
    op.create_index(
        "ix_alert_deliveries_to_mark_closed",
        "alert_deliveries",
        ["id"],
        postgresql_where=sa.text("message_ref IS NOT NULL AND closed_shown_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_alert_deliveries_to_mark_closed", table_name="alert_deliveries")
    op.drop_column("alert_deliveries", "closed_shown_at")
    op.drop_column("alert_deliveries", "message_ref")
