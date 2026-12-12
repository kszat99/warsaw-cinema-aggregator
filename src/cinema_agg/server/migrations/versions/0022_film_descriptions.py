"""Latest attributed Polish Filmweb synopsis; independent of rating freshness."""

from alembic import op

revision = "0022_film_descriptions"
down_revision = "0021_filmweb_ratings"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE film_ratings ADD COLUMN description_checked_at_ms BIGINT")
    op.execute(
        "CREATE TABLE film_descriptions (tmdb_id INTEGER PRIMARY KEY,"
        "filmweb_id INTEGER NOT NULL,text TEXT,language TEXT NOT NULL DEFAULT 'pl',"
        "source_url TEXT NOT NULL,author TEXT,checked_at_ms BIGINT NOT NULL)"
    )
    # Backfill shares the ordinary Filmweb queue/budget; other providers stay intact.
    op.execute(
        "UPDATE film_ratings SET next_attempt_ms=0 WHERE source='filmweb' AND "
        "source_url IS NOT NULL"
    )


def downgrade() -> None:
    raise RuntimeError("Restore the reviewed package/database pair; preserve evidence.")
