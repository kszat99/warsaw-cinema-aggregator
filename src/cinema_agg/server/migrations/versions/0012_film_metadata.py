"""Source-attributed film metadata, immutable snapshot links and worker runs."""

from alembic import op

revision = "0012_film_metadata"
down_revision = "0011_planner_index"
branch_labels = None
depends_on = None


def upgrade() -> None:
    for sql in (
        "CREATE TABLE films (id TEXT PRIMARY KEY, tmdb_id INTEGER UNIQUE, "
        "created_at_ms BIGINT NOT NULL, updated_at_ms BIGINT NOT NULL)",
        "CREATE TABLE film_aliases (identity_key TEXT PRIMARY KEY, "
        "film_id TEXT NOT NULL REFERENCES films(id))",
        "CREATE TABLE film_sources (source_url TEXT PRIMARY KEY, "
        "checked_at_ms BIGINT NOT NULL, payload TEXT NOT NULL)",
        "CREATE TABLE screening_films (snapshot_id TEXT NOT NULL, ordinal INTEGER NOT "
        "NULL, "
        "film_id TEXT NOT NULL REFERENCES films(id), enriched_at_ms BIGINT NOT NULL, "
        "payload TEXT NOT NULL, PRIMARY KEY(snapshot_id, ordinal), "
        "FOREIGN KEY(snapshot_id, ordinal) REFERENCES screenings(snapshot_id, "
        "ordinal))",
        "CREATE INDEX ix_screening_films_identity ON screening_films(film_id)",
        "CREATE TABLE film_enrichment_runs (id TEXT PRIMARY KEY, status TEXT NOT NULL, "
        "snapshot_id TEXT REFERENCES imports(id), started_at_ms BIGINT NOT NULL, "
        "finished_at_ms BIGINT, screening_count INTEGER NOT NULL DEFAULT 0, "
        "film_count INTEGER NOT NULL DEFAULT 0, warnings_count INTEGER NOT NULL "
        "DEFAULT 0, "
        "error_type TEXT, warnings_json TEXT NOT NULL DEFAULT '[]')",
    ):
        op.execute(sql)


def downgrade() -> None:
    raise RuntimeError("Restore a reviewed backup; destructive downgrade disabled.")
