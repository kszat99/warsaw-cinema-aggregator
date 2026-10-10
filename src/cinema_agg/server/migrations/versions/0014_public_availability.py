"""Index exact screening revisions for bounded public availability reads."""

from alembic import op

revision = "0014_public_availability"
down_revision = "0013_shared_film_payloads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_seat_public_revision",
        "seat_jobs",
        ["provider", "provider_cinema", "cinema_event", "starts_at_ms"],
    )


def downgrade() -> None:
    op.drop_index("ix_seat_public_revision", table_name="seat_jobs")
