"""Durable film discovery facts and atomically published homepage lists."""

from alembic import op

revision = "0019_discovery"
down_revision = "0018_film_ratings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        "CREATE TABLE film_discovery (film_id TEXT PRIMARY KEY REFERENCES films(id),"
        "first_seen_ms BIGINT NOT NULL,last_seen_ms BIGINT NOT NULL,"
        "first_screening_ms BIGINT NOT NULL,provenance TEXT NOT NULL)",
        "CREATE TABLE discovery_lists (kind TEXT PRIMARY KEY,generated_at_ms BIGINT,"
        "source_snapshot TEXT,window_start_ms BIGINT,window_end_ms BIGINT,"
        "payload TEXT NOT NULL DEFAULT '[]',revision TEXT,"
        "last_attempt_ms BIGINT NOT NULL DEFAULT 0,error_type TEXT,"
        "excluded_screenings INTEGER NOT NULL DEFAULT 0)",
        "CREATE TABLE discovery_upcoming (id INTEGER PRIMARY KEY CHECK(id=1),"
        "stage TEXT NOT NULL DEFAULT 'poland',next_due_ms BIGINT NOT NULL DEFAULT 0,"
        "candidates TEXT NOT NULL DEFAULT '[]',collected TEXT NOT NULL DEFAULT '[]',"
        "position INTEGER NOT NULL DEFAULT 0,attempts INTEGER NOT NULL DEFAULT 0,"
        "cycle_started_ms BIGINT NOT NULL DEFAULT 0)",
        "INSERT INTO discovery_upcoming(id) VALUES(1)",
        "CREATE TABLE film_release_events (tmdb_id INTEGER NOT NULL,country TEXT NOT "
        "NULL,"
        "release_date TEXT NOT NULL,release_type INTEGER NOT NULL,"
        "checked_at_ms BIGINT NOT NULL,PRIMARY "
        "KEY(tmdb_id,country,release_date,release_type))",
        "CREATE TABLE discovery_worker (id INTEGER PRIMARY KEY CHECK(id=1),"
        "heartbeat_ms BIGINT NOT NULL DEFAULT 0)",
        "INSERT INTO discovery_worker(id) VALUES(1)",
    ):
        op.execute(sql)
    for kind in ("popular", "arrivals", "upcoming"):
        op.execute(f"INSERT INTO discovery_lists(kind) VALUES('{kind}')")
    # Backfill once from real evidence; do not turn deployment time into arrival time.
    for source in (
        "SELECT f.film_id,min(h.first_seen_ms),max(h.last_seen_ms),min(h.starts_at_ms),"
        "'retained_screening_evidence' FROM history_films f JOIN screening_history h "
        "ON h.id=f.history_id GROUP BY f.film_id",
        "SELECT "
        "f.film_id,min(i.generated_at_ms),max(i.generated_at_ms),min(s.starts_at_ms),"
        "'retained_screening_evidence' FROM screening_films f JOIN screenings s "
        "ON s.snapshot_id=f.snapshot_id AND s.ordinal=f.ordinal JOIN imports i "
        "ON i.id=s.snapshot_id GROUP BY f.film_id",
    ):
        op.execute(
            "INSERT INTO film_discovery "
            + source
            + " ON CONFLICT(film_id) DO UPDATE SET first_seen_ms=min(first_seen_ms,"
            "excluded.first_seen_ms),"
            "last_seen_ms=max(last_seen_ms,excluded.last_seen_ms),"
            "first_screening_ms=min(first_screening_ms,excluded.first_screening_ms)"
        )


def downgrade() -> None:
    raise RuntimeError(
        "Restore a reviewed package/database pair; preserve discovery evidence."
    )
