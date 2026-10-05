"""Bound reschedule lookups to the exact pending provider event."""

import sqlalchemy as sa
from alembic import op

revision = "0011_planner_index"
down_revision = "0010_schedule_changes"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_seat_pending_event",
        "seat_jobs",
        ["provider_cinema", "cinema_event", "starts_at_ms"],
        sqlite_where=sa.text("state='pending'"),
    )


def downgrade() -> None:
    op.drop_index("ix_seat_pending_event", table_name="seat_jobs")
