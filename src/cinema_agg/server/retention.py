"""Preserve compact history and expire publication bodies in bounded batches."""

import argparse
import json
import time
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Engine, text

from .database import database_engine, require_schema
from .screening_history import preserve
from .settings import Settings

DAY = 86_400_000
KEEP_DAYS = 2
BATCH = 200


def backlog(engine: Engine, now: int) -> dict[str, int | None]:
    """Read-only visibility of bodies awaiting their next bounded pass."""
    with engine.connect() as db:
        row = db.execute(
            text(
                "SELECT count(*),min(i.generated_at_ms) FROM screenings s "
                "JOIN imports i ON i.id=s.snapshot_id WHERE i.generated_at_ms<:cutoff "
                "AND i.id!=(SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT "
                "1)"
            ),
            {"cutoff": now - KEEP_DAYS * DAY},
        ).one()
    return {"pending_rows": int(row[0]), "oldest_pending_ms": row[1]}


def busy(db: Connection) -> bool:
    return bool(
        db.execute(
            text(
                "SELECT EXISTS(SELECT 1 FROM fetch_runs WHERE status='running') OR "
                "EXISTS(SELECT 1 FROM film_enrichment_runs WHERE status='running')"
            )
        ).scalar_one()
    )


def candidates(db: Connection, now: int) -> list[str]:
    return list(
        db.execute(
            text(
                "SELECT id FROM imports WHERE generated_at_ms<:cutoff AND "
                "id!=(SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1) "
                "AND EXISTS (SELECT 1 FROM screenings WHERE snapshot_id=imports.id) "
                "ORDER BY generated_at_ms"
            ),
            {"cutoff": now - KEEP_DAYS * DAY},
        ).scalars()
    )


def run(
    engine: Engine, now: int, *, apply: bool = False, budget_seconds: float = 30
) -> dict[str, Any]:
    started = time.monotonic()
    removed = expired = archived = 0
    with engine.connect() as db:
        require_schema(db)
        selected = candidates(db, now)
        count = db.execute(
            text(
                "SELECT count(*) FROM screenings WHERE snapshot_id IN "
                "(SELECT id FROM imports WHERE generated_at_ms<:cutoff AND "
                "id!=(SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1))"
            ),
            {"cutoff": now - KEEP_DAYS * DAY},
        ).scalar_one()
    result: dict[str, Any] = dict(
        status="dry_run",
        candidate_snapshots=len(selected),
        candidate_rows=count,
        removed_rows=0,
        expired_snapshots=0,
        history_rows_preserved=0,
    )
    if not apply:
        return result
    # Oldest bodies first. Every deleted batch has its source/film history saved
    # in the SAME transaction. Restarting after interruption is idempotent.
    for snapshot in selected:
        while time.monotonic() - started < budget_seconds:
            with engine.begin() as db:
                require_schema(db)
                if busy(db):
                    result["status"] = "deferred_busy"
                    break
                # Revalidate under the write lock, not just against the dry-run list.
                if snapshot not in candidates(db, now):
                    break
                rows = list(
                    db.execute(
                        text(
                            "SELECT s.*,f.film_id,f.payload_id,f.enriched_at_ms "
                            "FROM screenings s "
                            "LEFT JOIN screening_films f ON "
                            "f.snapshot_id=s.snapshot_id AND f.ordinal=s.ordinal "
                            "WHERE s.snapshot_id=:snapshot ORDER BY s.ordinal "
                            "LIMIT :batch"
                        ),
                        {"snapshot": snapshot, "batch": BATCH},
                    ).mappings()
                )
                if not rows:
                    break
                seen = db.execute(
                    text("SELECT generated_at_ms FROM imports WHERE id=:id"),
                    {"id": snapshot},
                ).scalar_one()
                preserve(db, [dict(row) for row in rows], seen)
                marked = db.execute(
                    text(
                        "INSERT OR IGNORE INTO "
                        "snapshot_expirations(snapshot_id,expired_at_ms) VALUES "
                        "(:id,:now)"
                    ),
                    {"id": snapshot, "now": now},
                ).rowcount
                lower, upper = rows[0]["ordinal"], rows[-1]["ordinal"]
                params = {
                    "id": snapshot,
                    "lower": lower,
                    "upper": upper,
                    "count": len(rows),
                }
                db.execute(
                    text(
                        "DELETE FROM screening_films WHERE snapshot_id=:id AND "
                        "ordinal BETWEEN :lower AND :upper"
                    ),
                    params,
                )
                db.execute(
                    text(
                        "DELETE FROM screenings WHERE snapshot_id=:id AND ordinal "
                        "BETWEEN :lower AND :upper"
                    ),
                    params,
                )
                db.execute(
                    text(
                        "UPDATE snapshot_expirations SET "
                        "removed_rows=removed_rows+:count WHERE snapshot_id=:id"
                    ),
                    params,
                )
                removed += len(rows)
                archived += len(rows)
                expired += marked
            # Give the seat worker/API opportunities between short transactions.
            time.sleep(0.05)
        if (
            result["status"] == "deferred_busy"
            or time.monotonic() - started >= budget_seconds
        ):
            break
    result.update(
        removed_rows=removed, expired_snapshots=expired, history_rows_preserved=archived
    )
    if result["status"] != "deferred_busy":
        result["status"] = (
            "budget_reached"
            if time.monotonic() - started >= budget_seconds
            else "complete"
        )
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO retention_status VALUES "
                "(1,:now,:status,:removed,:expired) "
                "ON CONFLICT(id) DO UPDATE SET finished_at_ms=excluded.finished_at_ms, "
                "status=excluded.status,removed_rows=excluded.removed_rows,expired_snapshots=excluded.expired_snapshots"
            ),
            {
                "now": now,
                "status": result["status"],
                "removed": removed,
                "expired": expired,
            },
        )
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument(
        "--apply", action="store_true", help="Otherwise read-only dry run"
    )
    args = parser.parse_args()
    engine = database_engine(
        args.database or Settings.from_environment().database_path,
        readonly=not args.apply,
    )
    try:
        if args.apply:
            from .pilot_health import backup_health

            path = args.database or Settings.from_environment().database_path
            if (
                backup_health(path.parent / "backups", int(time.time() * 1000))[
                    "status"
                ]
                != "ok"
            ):
                raise RuntimeError("A recent verified local backup is required")
        print(
            json.dumps(run(engine, int(time.time() * 1000), apply=args.apply)),
            flush=True,
        )
    except Exception:
        # Only a safe summary reaches logs. A failed transaction has rolled back;
        # earlier committed batches remain valid and the next run resumes them.
        if args.apply:
            with engine.begin() as db:
                db.execute(
                    text(
                        "INSERT INTO retention_status VALUES (1,:now,'failed',0,0) "
                        "ON CONFLICT(id) DO UPDATE SET status='failed',"
                        "finished_at_ms=:now"
                    ),
                    {"now": int(time.time() * 1000)},
                )
        print(
            json.dumps({"status": "failed", "cause": "retention_operation_failed"}),
            flush=True,
        )
        raise SystemExit(2) from None
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
