"""Exact scope fingerprints and verification provenance; no provider requests."""

import argparse
import hashlib
import json
import time
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, text

from .contracts import utc_datetime
from .database import database_engine, require_schema
from .schedule_sources import CONFIRMED_CLOSED, VERIFIED_OUTCOMES
from .settings import Settings

ScopeManifest = dict[tuple[str, str], tuple[str, int]]
EMPTY = hashlib.sha256(b"[]").hexdigest()
WARSAW = ZoneInfo("Europe/Warsaw")


def manifest(rows: Sequence[Mapping[str, Any]]) -> ScopeManifest:
    grouped: dict[tuple[str, str], list[str]] = defaultdict(list)
    for row in rows:
        key = (
            str(row["cinema_id"]),
            utc_datetime(row["starts_at_ms"]).astimezone(WARSAW).date().isoformat(),
        )
        # Include scrape time: equality of titles/counts alone is not verification.
        payload = {k: v for k, v in row.items() if k not in {"snapshot_id", "ordinal"}}
        if isinstance(payload.get("tags"), str):
            payload["tags"] = json.loads(payload["tags"])
        grouped[key].append(
            json.dumps(
                payload, sort_keys=True, ensure_ascii=True, separators=(",", ":")
            )
        )
    return {
        key: (
            hashlib.sha256(
                json.dumps(sorted(values), separators=(",", ":")).encode()
            ).hexdigest(),
            len(values),
        )
        for key, values in grouped.items()
    }


def inherit(
    db: Connection, snapshot: str, baseline: str | None, scopes: ScopeManifest
) -> None:
    if baseline is None or not scopes:
        return
    dates = [key[1] for key in scopes]
    previous = db.execute(
        text("SELECT * FROM snapshot_scope_evidence WHERE snapshot_id=:id"),
        {"id": baseline},
    ).mappings()
    copied = []
    for row in previous:
        key = (str(row["cinema_id"]), str(row["target_date"]))
        if min(dates) <= key[1] <= max(dates) and scopes.get(key, (EMPTY, 0)) == (
            row["scope_sha256"],
            row["stored_count"],
        ):
            copied.append({**row, "snapshot_id": snapshot})
    if copied:
        db.execute(
            text(
                "INSERT OR IGNORE INTO snapshot_scope_evidence VALUES "
                "(:snapshot_id,:cinema_id,:target_date,:outcome,:observed_at_ms,"
                ":scope_sha256,:stored_count,:source_snapshot_id,:verified_at_ms,:source_kind)"
            ),
            copied,
        )


def publish(
    db: Connection,
    snapshot: str,
    scopes: ScopeManifest,
    results: Sequence[Mapping[str, Any]],
    kind: str,
) -> None:
    for result in results:
        key = (str(result["cinema_id"]), str(result["target_date"]))
        digest, count = scopes.get(key, (EMPTY, 0))
        old = (
            db.execute(
                text(
                    "SELECT * FROM snapshot_scope_evidence WHERE snapshot_id=:id "
                    "AND cinema_id=:cinema AND target_date=:day"
                ),
                {"id": snapshot, "cinema": key[0], "day": key[1]},
            )
            .mappings()
            .first()
        )
        outcome = result["outcome"]
        accepted = outcome in VERIFIED_OUTCOMES
        if accepted and (
            count != result["count"] or (count == 0) != (outcome == CONFIRMED_CLOSED)
        ):
            raise ValueError("Accepted scope does not match published row count")
        values = dict(
            snapshot_id=snapshot,
            cinema_id=key[0],
            target_date=key[1],
            outcome=result["outcome"],
            observed_at_ms=result.get("observed_at_ms"),
            scope_sha256=digest,
            stored_count=count,
            source_snapshot_id=snapshot
            if accepted
            else old["source_snapshot_id"]
            if old
            else None,
            verified_at_ms=result.get("observed_at_ms")
            if accepted
            else old["verified_at_ms"]
            if old
            else None,
            source_kind=kind if accepted else old["source_kind"] if old else None,
        )
        db.execute(
            text(
                "INSERT OR REPLACE INTO snapshot_scope_evidence VALUES "
                "(:snapshot_id,:cinema_id,:target_date,:outcome,:observed_at_ms,"
                ":scope_sha256,:stored_count,:source_snapshot_id,:verified_at_ms,:source_kind)"
            ),
            values,
        )


def horizon_attempts(
    db: Connection, results: Sequence[Mapping[str, Any]], snapshot: str | None
) -> None:
    if results:
        db.execute(
            text(
                "INSERT INTO horizon_scope_attempts VALUES "
                "(:id,:snapshot,:cinema,:day,:outcome,:observed,:count,:previous)"
            ),
            [
                dict(
                    id=uuid4().hex,
                    snapshot=snapshot,
                    cinema=r["cinema_id"],
                    day=r["target_date"],
                    outcome=r["outcome"],
                    observed=r.get("observed_at_ms"),
                    count=r.get("count", 0),
                    previous=r.get("previous_count", 0),
                )
                for r in results
            ],
        )


def backfill(path: Path) -> dict[str, int]:
    """Recover only exact published regular evidence, never guess from horizon JSON."""
    reader = database_engine(path, readonly=True)
    writer = database_engine(path, readonly=False)
    processed = mismatched = 0
    previous = None
    try:
        with reader.connect() as db:
            require_schema(db)
            snapshots = list(
                db.execute(
                    text(
                        "SELECT id FROM imports WHERE id NOT IN "
                        "(SELECT snapshot_id FROM snapshot_expirations) ORDER BY "
                        "generated_at_ms"
                    )
                ).scalars()
            )
        for snapshot in snapshots:
            with reader.connect() as db:
                rows = [
                    dict(r)
                    for r in db.execute(
                        text("SELECT * FROM screenings WHERE snapshot_id=:id"),
                        {"id": snapshot},
                    ).mappings()
                ]
                results = [
                    dict(r)
                    for r in db.execute(
                        text(
                            "SELECT f.* FROM fetch_results f JOIN fetch_runs r ON "
                            "r.id=f.run_id "
                            "WHERE r.snapshot_id=:id AND r.status IN "
                            "('complete','partial') "
                            "ORDER BY r.finished_at_ms"
                        ),
                        {"id": snapshot},
                    ).mappings()
                ]
            scopes = manifest(rows)  # Hash outside the write transaction.
            safe = []
            for result in results:
                key = (result["cinema_id"], result["target_date"])
                if (
                    result["outcome"] in VERIFIED_OUTCOMES
                    and scopes.get(key, (EMPTY, 0))[1] != result["count"]
                ):
                    mismatched += 1
                    continue
                safe.append(result)
            with writer.begin() as db:
                if db.execute(
                    text("SELECT 1 FROM snapshot_expirations WHERE snapshot_id=:id"),
                    {"id": snapshot},
                ).first():
                    continue
                # Never overwrite evidence written by the new atomic publishers.
                if not db.execute(
                    text(
                        "SELECT 1 FROM snapshot_scope_evidence WHERE "
                        "snapshot_id=:id LIMIT 1"
                    ),
                    {"id": snapshot},
                ).first():
                    inherit(db, snapshot, previous, scopes)
                    publish(db, snapshot, scopes, safe, "regular")
                    processed += 1
            previous = snapshot
            time.sleep(0.05)
        return dict(processed_snapshots=processed, mismatched_scopes=mismatched)
    finally:
        reader.dispose()
        writer.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Backfill exact regular-publication evidence without network calls"
    )
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    print(
        json.dumps(backfill(args.database or Settings.from_environment().database_path))
    )


if __name__ == "__main__":
    main()
