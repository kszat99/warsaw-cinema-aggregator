"""Deduplicate immutable film payloads without removing historical screening links."""

import hashlib
import json
from typing import Any

from alembic import op

revision = "0013_shared_film_payloads"
down_revision = "0012_film_metadata"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite functions stream the conversion in SQL; don't materialize all
    # historical metadata in Python or run network work in this migration.
    driver: Any = op.get_bind().connection.driver_connection

    def canonical(payload: str) -> str:
        return json.dumps(json.loads(payload), ensure_ascii=False, sort_keys=True,
                          separators=(",", ":"))

    def identity(payload: str) -> str:
        return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()

    driver.create_function("film_payload_canonical", 1, canonical, deterministic=True)
    driver.create_function("film_payload_identity", 1, identity, deterministic=True)
    try:
        for sql in (
            "CREATE TABLE film_payloads (id TEXT PRIMARY KEY, payload TEXT NOT NULL)",
            "INSERT INTO film_payloads SELECT film_payload_identity(payload), "
            "film_payload_canonical(payload) FROM screening_films GROUP BY "
            "film_payload_identity(payload)",
            "CREATE TABLE screening_films_compact (snapshot_id TEXT NOT NULL, ordinal "
            "INTEGER NOT NULL, "
            "film_id TEXT NOT NULL REFERENCES films(id), enriched_at_ms BIGINT NOT "
            "NULL, "
            "payload_id TEXT NOT NULL REFERENCES film_payloads(id), PRIMARY "
            "KEY(snapshot_id,ordinal), "
            "FOREIGN KEY(snapshot_id,ordinal) REFERENCES "
            "screenings(snapshot_id,ordinal))",
            "INSERT INTO screening_films_compact SELECT "
            "snapshot_id,ordinal,film_id,enriched_at_ms, "
            "film_payload_identity(payload) FROM screening_films",
            "DROP TABLE screening_films",
            "ALTER TABLE screening_films_compact RENAME TO screening_films",
            "CREATE INDEX ix_screening_films_identity ON screening_films(film_id)",
        ):
            op.execute(sql)
    finally:
        driver.create_function("film_payload_canonical", 1, None)
        driver.create_function("film_payload_identity", 1, None)


def downgrade() -> None:
    raise RuntimeError("Restore a reviewed backup; destructive downgrade disabled.")
