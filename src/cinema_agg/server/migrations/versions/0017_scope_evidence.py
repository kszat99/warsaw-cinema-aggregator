"""Publication-scoped verification with immutable source provenance."""

from alembic import op

revision = "0017_scope_evidence"
down_revision = "0016_snapshot_retention"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE snapshot_scope_evidence ("
        "snapshot_id TEXT NOT NULL REFERENCES imports(id),cinema_id TEXT NOT NULL,"
        "target_date TEXT NOT NULL,outcome TEXT NOT NULL,observed_at_ms BIGINT,"
        "scope_sha256 TEXT NOT NULL,stored_count INTEGER NOT NULL,"
        "source_snapshot_id TEXT REFERENCES imports(id),verified_at_ms BIGINT,"
        "source_kind TEXT,PRIMARY KEY(snapshot_id,cinema_id,target_date))"
    )
    op.execute(
        "CREATE TABLE horizon_scope_attempts (id TEXT PRIMARY KEY,"
        "publication_id TEXT REFERENCES imports(id),cinema_id TEXT NOT NULL,"
        "target_date TEXT NOT NULL,outcome TEXT NOT NULL,observed_at_ms BIGINT,"
        "count INTEGER NOT NULL,previous_count INTEGER NOT NULL)"
    )


def downgrade() -> None:
    raise RuntimeError("Restore a reviewed package/database pair; preserve evidence.")
