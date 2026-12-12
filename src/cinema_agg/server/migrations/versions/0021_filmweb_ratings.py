"""Add paced Filmweb ratings, verified matching evidence and histogram buckets."""

from alembic import op

revision = "0021_filmweb_ratings"
down_revision = "0020_identity_corrections"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE film_ratings_new (tmdb_id INTEGER NOT NULL,source TEXT NOT NULL,"
        "first_seen_ms BIGINT NOT NULL,active_until_ms BIGINT NOT NULL,"
        "score REAL,votes INTEGER,reviews INTEGER,checked_at_ms BIGINT,"
        "source_url TEXT,last_attempt_ms BIGINT,next_attempt_ms BIGINT NOT NULL,"
        "failures INTEGER NOT NULL DEFAULT 0,outcome TEXT NOT NULL DEFAULT 'pending',"
        "histogram_json TEXT,PRIMARY KEY(tmdb_id,source),"
        "CHECK(source IN ('tmdb','letterboxd','filmweb')))"
    )
    op.execute("INSERT INTO film_ratings_new SELECT *,NULL FROM film_ratings")
    op.execute("DROP TABLE film_ratings")
    op.execute("ALTER TABLE film_ratings_new RENAME TO film_ratings")
    op.execute(
        "CREATE TABLE filmweb_matches (tmdb_id INTEGER PRIMARY KEY,state_json TEXT NOT "
        "NULL)"
    )
    op.execute("INSERT INTO rating_provider_state(source) VALUES('filmweb')")
    op.execute("UPDATE rating_worker_state SET plan_revision=NULL WHERE id=1")


def downgrade() -> None:
    raise RuntimeError("Restore the reviewed package/database pair; preserve ratings.")
