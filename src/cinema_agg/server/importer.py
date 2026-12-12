"""All-or-nothing local legacy import, independent of cinema collection."""

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from sqlalchemy import Connection, text

from .contracts import LegacySnapshot, utc_milliseconds
from .database import database_engine, require_schema
from .publication_evidence import ScopeManifest, inherit, manifest

MAX_SOURCE_BYTES = 50 * 1024 * 1024


def import_snapshot(
    path: Path, source: Path, source_timezone: str
) -> dict[str, object]:
    ZoneInfo(
        source_timezone
    )  # Validate even when every timestamp already has an offset.
    with source.open("rb") as handle:
        raw = handle.read(MAX_SOURCE_BYTES + 1)
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("Source exceeds 50 MiB.")
    data = LegacySnapshot.model_validate_json(raw)
    prepared = prepare_snapshot(data, raw, source_timezone)
    engine = database_engine(path, readonly=False)
    try:
        with engine.begin() as connection:
            return store_prepared_snapshot(connection, prepared)
    finally:
        engine.dispose()


@dataclass(frozen=True)
class PreparedSnapshot:
    source_hash: str
    snapshot_id: str
    generated: int
    source_timezone: str
    rows: list[dict[str, object]]
    scopes: ScopeManifest


def prepare_snapshot(
    data: LegacySnapshot, raw: bytes, source_timezone: str
) -> PreparedSnapshot:
    """Validate/serialize all rows before taking a live SQLite write transaction."""
    source_hash = hashlib.sha256(raw).hexdigest()
    snapshot_id = hashlib.sha256(raw + b"\0" + source_timezone.encode()).hexdigest()
    generated = utc_milliseconds(data.generated_at, source_timezone)
    rows: list[dict[str, object]] = []
    for ordinal, screening in enumerate(data.screenings):
        row = screening.model_dump(exclude={"starts_at", "scraped_at", "tags"})
        row.update(
            snapshot_id=snapshot_id,
            ordinal=ordinal,
            starts_at_ms=utc_milliseconds(screening.starts_at, source_timezone),
            scraped_at_ms=utc_milliseconds(screening.scraped_at, source_timezone),
            tags=json.dumps(screening.tags, ensure_ascii=True),
        )
        rows.append(row)
    return PreparedSnapshot(
        source_hash, snapshot_id, generated, source_timezone, rows, manifest(rows)
    )


def store_snapshot(
    connection: Connection, data: LegacySnapshot, raw: bytes, source_timezone: str
) -> dict[str, object]:
    """Compatibility wrapper; collectors should prepare outside their transaction."""
    return store_prepared_snapshot(
        connection, prepare_snapshot(data, raw, source_timezone)
    )


def store_prepared_snapshot(
    connection: Connection, prepared: PreparedSnapshot
) -> dict[str, object]:
    source_hash = prepared.source_hash
    snapshot_id = prepared.snapshot_id
    generated = prepared.generated
    source_timezone = prepared.source_timezone
    rows = prepared.rows
    require_schema(connection)
    exists = connection.execute(
        text("SELECT id FROM imports WHERE id = :id"),
        {"id": snapshot_id},
    ).scalar_one_or_none()
    if exists is not None:
        return {
            "status": "already_imported",
            "snapshot_id": snapshot_id,
            "rows": len(rows),
        }
    baseline = connection.execute(
        text("SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1")
    ).scalar_one_or_none()
    latest = connection.execute(
        text("SELECT max(generated_at_ms) FROM imports")
    ).scalar()
    if latest is not None and generated <= latest:
        raise ValueError("Source must be newer than the latest imported snapshot.")
    connection.execute(
        text(
            "INSERT INTO imports "
            "(id, source_sha256, source_timezone, generated_at_ms, "
            "imported_at_ms, row_count) "
            "VALUES (:id, :sha, :zone, :generated, :imported, :rows)"
        ),
        {
            "id": snapshot_id,
            "sha": source_hash,
            "zone": source_timezone,
            "generated": generated,
            "imported": utc_milliseconds(datetime.now(UTC), "UTC"),
            "rows": len(rows),
        },
    )
    connection.execute(
        text(
            "INSERT INTO screenings "
            "(snapshot_id, ordinal, cinema_id, cinema_name, title_raw, "
            "title_norm, starts_at_ms, scraped_at_ms, duration_min, "
            "language, tags, booking_url, poster_url) "
            "VALUES (:snapshot_id, :ordinal, :cinema_id, :cinema_name, "
            ":title_raw, :title_norm, "
            ":starts_at_ms, :scraped_at_ms, :duration_min, :language, :tags, "
            ":booking_url, :poster_url)"
        ),
        rows,
    )
    inherit(connection, snapshot_id, baseline, prepared.scopes)
    if baseline is not None:
        # A fresh publication can reuse enrichment for an identical screening.
        # Scrape time is observation provenance; all source details must match.
        connection.execute(
            text(
                "INSERT INTO screening_films "
                "(snapshot_id,ordinal,film_id,payload_id,enriched_at_ms) "
                "SELECT "
                "s.snapshot_id,s.ordinal,min(f.film_id),min(f.payload_id),"
                "max(f.enriched_at_ms) "
                "FROM screenings s JOIN screenings p ON p.snapshot_id=:baseline "
                "AND p.cinema_id=s.cinema_id AND p.starts_at_ms=s.starts_at_ms "
                "AND p.cinema_name=s.cinema_name AND p.title_raw=s.title_raw "
                "AND p.title_norm=s.title_norm AND p.duration_min IS s.duration_min "
                "AND p.language IS s.language AND p.tags=s.tags "
                "AND p.booking_url IS s.booking_url AND p.poster_url IS s.poster_url "
                "JOIN screening_films f ON f.snapshot_id=p.snapshot_id AND "
                "f.ordinal=p.ordinal "
                "WHERE s.snapshot_id=:snapshot AND s.starts_at_ms>=:generated "
                "GROUP BY s.ordinal "
                "HAVING count(DISTINCT f.film_id)=1 AND count(DISTINCT f.payload_id)=1"
            ),
            {"snapshot": snapshot_id, "baseline": baseline, "generated": generated},
        )
    return {"status": "imported", "snapshot_id": snapshot_id, "rows": len(rows)}
