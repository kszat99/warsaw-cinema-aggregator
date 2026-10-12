"""Compact screening revision history and explicit publication expiry."""

from alembic import op

revision = "0016_snapshot_retention"
down_revision = "0015_incident_lookup"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        "CREATE TABLE screening_history (id TEXT PRIMARY KEY, cinema_id TEXT NOT NULL, "
        "starts_at_ms BIGINT NOT NULL, booking_url TEXT, payload TEXT NOT NULL, "
        "first_seen_ms BIGINT NOT NULL, last_seen_ms BIGINT NOT NULL)",
        "CREATE INDEX ix_history_incident ON "
        "screening_history(cinema_id,starts_at_ms,booking_url)",
        "CREATE TABLE history_films (history_id TEXT NOT NULL REFERENCES "
        "screening_history(id), "
        "film_id TEXT NOT NULL REFERENCES films(id), payload_id TEXT NOT NULL "
        "REFERENCES film_payloads(id), "
        "first_seen_ms BIGINT NOT NULL,last_seen_ms BIGINT NOT NULL, "
        "PRIMARY KEY(history_id,film_id,payload_id))",
        "CREATE TABLE snapshot_expirations (snapshot_id TEXT PRIMARY KEY "
        "REFERENCES imports(id), "
        "expired_at_ms BIGINT NOT NULL, removed_rows INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE retention_status (id INTEGER PRIMARY KEY CHECK(id=1), "
        "finished_at_ms BIGINT NOT NULL, status TEXT NOT NULL, removed_rows "
        "INTEGER NOT NULL, "
        "expired_snapshots INTEGER NOT NULL)",
    ):
        op.execute(sql)


def downgrade() -> None:
    raise RuntimeError(
        "Restore the reviewed package/database pair; history is durable."
    )
