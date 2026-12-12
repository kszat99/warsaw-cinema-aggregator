"""Append-only audit trail for evidence-based metadata link corrections."""

from alembic import op

revision = "0020_identity_corrections"
down_revision = "0019_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE TABLE film_link_corrections (id TEXT PRIMARY KEY,"
        "scope TEXT NOT NULL,reference_key TEXT NOT NULL,old_film_id TEXT NOT NULL,"
        "old_payload_id TEXT NOT NULL,new_film_id TEXT NOT NULL,new_payload_id TEXT "
        "NOT NULL,"
        "corrected_at_ms BIGINT NOT NULL,evidence TEXT NOT NULL)"
    )


def downgrade() -> None:
    raise RuntimeError(
        "Restore the reviewed package/database pair; correction evidence is durable."
    )
