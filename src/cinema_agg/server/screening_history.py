"""Content-addressed source revisions, independent of publication row ordinals."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

from sqlalchemy import Connection, text


def history_row(row: Mapping[str, Any], seen: int) -> dict[str, Any]:
    # Do not merge by movie title. Changes to venue/start/link/metadata are revisions.
    # Scrape timestamps and snapshot ordinals are observation provenance, not identity.
    payload = {
        k: v
        for k, v in row.items()
        if k
        not in {
            "snapshot_id",
            "ordinal",
            "scraped_at_ms",
            "film_id",
            "payload_id",
            "enriched_at_ms",
        }
    }
    if isinstance(payload.get("tags"), str):
        payload["tags"] = json.loads(payload["tags"])
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return dict(
        id=hashlib.sha256(raw.encode()).hexdigest(),
        payload=raw,
        cinema_id=row["cinema_id"],
        starts_at_ms=row["starts_at_ms"],
        booking_url=row["booking_url"],
        seen=seen,
    )


def preserve(
    connection: Connection, rows: Sequence[Mapping[str, Any]], seen: int
) -> None:
    if not rows:
        return
    prepared = [history_row(row, seen) for row in rows]
    connection.execute(
        text(
            "INSERT INTO screening_history VALUES "
            "(:id,:cinema_id,:starts_at_ms,:booking_url,:payload,:seen,:seen) "
            "ON CONFLICT(id) DO UPDATE SET "
            "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms), "
            "last_seen_ms=max(last_seen_ms,excluded.last_seen_ms)"
        ),
        prepared,
    )
    films = [
        dict(
            history_id=item["id"],
            film_id=row["film_id"],
            payload_id=row["payload_id"],
            seen=row["enriched_at_ms"],
        )
        for row, item in zip(rows, prepared, strict=True)
        if row.get("film_id") is not None
    ]
    if films:
        connection.execute(
            text(
                "INSERT INTO history_films VALUES "
                "(:history_id,:film_id,:payload_id,:seen,:seen) "
                "ON CONFLICT(history_id,film_id,payload_id) DO UPDATE SET "
                "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms),last_seen_ms=max(last_seen_ms,excluded.last_seen_ms)"
            ),
            films,
        )
