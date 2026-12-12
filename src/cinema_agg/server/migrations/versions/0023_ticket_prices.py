"""Latest exact-screening ticket quotes and bounded independent collection queue."""

from alembic import op

revision = "0023_ticket_prices"
down_revision = "0022_film_descriptions"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE ticket_prices (id TEXT PRIMARY KEY,cinema_id TEXT NOT "
        "NULL,booking_url TEXT NOT NULL,starts_at_ms BIGINT NOT NULL,title TEXT NOT "
        "NULL,provider TEXT NOT NULL,next_attempt_ms BIGINT NOT NULL DEFAULT "
        "0,last_attempt_ms BIGINT,checked_at_ms BIGINT,offers_json TEXT,outcome TEXT "
        "NOT NULL DEFAULT 'pending',reason TEXT,failures INTEGER NOT NULL DEFAULT "
        "0,active INTEGER NOT NULL DEFAULT 1)"
    )
    op.execute(
        "CREATE INDEX ticket_prices_due ON "
        "ticket_prices(provider,next_attempt_ms,starts_at_ms)"
    )
    op.execute(
        "CREATE TABLE ticket_price_providers (provider TEXT PRIMARY "
        "KEY,last_request_ms BIGINT NOT NULL DEFAULT 0,cooldown_until_ms BIGINT NOT "
        "NULL DEFAULT 0,failures INTEGER NOT NULL DEFAULT 0)"
    )
    op.execute(
        "CREATE TABLE ticket_price_worker (id INTEGER PRIMARY KEY "
        "CHECK(id=1),snapshot_id TEXT,heartbeat_ms BIGINT)"
    )
    op.execute("INSERT INTO ticket_price_worker(id) VALUES(1)")


def downgrade() -> None:
    raise RuntimeError("Restore the reviewed package/database pair; preserve evidence.")
