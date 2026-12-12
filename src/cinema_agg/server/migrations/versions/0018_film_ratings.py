"""Latest source ratings and durable, paced refresh eligibility (no rating timeline)."""

from alembic import op

revision = "0018_film_ratings"
down_revision = "0017_scope_evidence"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE film_ratings (tmdb_id INTEGER NOT NULL,source TEXT NOT NULL,"
        "first_seen_ms BIGINT NOT NULL,active_until_ms BIGINT NOT NULL,"
        "score REAL,votes INTEGER,reviews INTEGER,checked_at_ms BIGINT,"
        "source_url TEXT,last_attempt_ms BIGINT,next_attempt_ms BIGINT NOT NULL,"
        "failures INTEGER NOT NULL DEFAULT 0,outcome TEXT NOT NULL DEFAULT 'pending',"
        "PRIMARY KEY(tmdb_id,source),CHECK(source IN ('tmdb','letterboxd')))"
    )
    op.execute(
        "CREATE TABLE rating_provider_state (source TEXT PRIMARY KEY,"
        "last_request_ms BIGINT NOT NULL DEFAULT 0,"
        "cooldown_until_ms BIGINT NOT NULL DEFAULT 0,failures INTEGER NOT NULL DEFAULT "
        "0)"
    )
    op.execute(
        "INSERT INTO rating_provider_state(source) VALUES('tmdb'),('letterboxd')"
    )
    op.execute(
        "CREATE TABLE rating_worker_state (id INTEGER PRIMARY KEY CHECK(id=1),"
        "heartbeat_ms BIGINT NOT NULL DEFAULT 0,plan_revision TEXT)"
    )
    op.execute("INSERT INTO rating_worker_state(id) VALUES(1)")


def downgrade() -> None:
    raise RuntimeError("Use the reviewed package/database rollback; preserve evidence.")
