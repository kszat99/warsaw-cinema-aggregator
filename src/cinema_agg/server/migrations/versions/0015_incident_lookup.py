"""Avoid historical screening scans during incident and health reporting."""

import sqlalchemy as sa
from alembic import op

revision = "0015_incident_lookup"
down_revision = "0014_public_availability"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_screenings_incident",
        "screenings",
        ["cinema_id", "starts_at_ms", "booking_url"],
    )
    op.create_index(
        "ix_observation_attempt",
        "seat_observations",
        ["attempted_at_ms"],
    )

    op.create_table(
        "seat_tracking_exclusions",
        sa.Column("cinema_id", sa.String(100), primary_key=True),
        sa.Column("provider_cinema", sa.String(100), primary_key=True),
        sa.Column("cinema_event", sa.String(100), primary_key=True),
        sa.Column("starts_at_ms", sa.BigInteger(), primary_key=True),
        sa.Column("reason", sa.String(200), nullable=False),
        sa.Column("source_url", sa.String(1000)),
        sa.Column("verified_at_ms", sa.BigInteger(), nullable=False),
    )


def downgrade() -> None:
    raise RuntimeError("Restore the reviewed package and database backup together.")
