"""Read stored snapshots only; no upstream requests or schema mutation."""

import json
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import Engine, text

from .contracts import ScreeningPage, ScreeningView, SnapshotView, utc_datetime
from .database import require_schema
from .public_contracts import TicketPriceView
from .public_projection import availability_batch, film_view
from .ticket_prices import batch as prices_batch


class SnapshotNotFound(Exception):
    """Requested snapshot is absent."""


def screenings_page(
    engine: Engine,
    *,
    limit: int,
    offset: int,
    cinema_id: str | None = None,
    snapshot_id: str | None = None,
    target_date: date | None = None,
    cinema_ids: list[str] | None = None,
    q: str | None = None,
    now: int | None = None,
    include_public: bool = True,
    ordinal: int | None = None,
    group_selection: Callable[
        [list[dict[str, Any]], list[dict[str, Any]]], list[dict[str, Any]]
    ]
    | None = None,
) -> ScreeningPage:
    now = now if now is not None else int(datetime.now(UTC).timestamp() * 1000)
    with engine.connect() as connection, connection.begin():
        require_schema(connection)
        snapshot_query = (
            "SELECT * FROM imports WHERE id NOT IN (SELECT snapshot_id FROM "
            "snapshot_expirations)"
        )
        if snapshot_id is not None:
            snapshot_query += " AND id = :snapshot_id"
        snapshot_query += " ORDER BY generated_at_ms DESC LIMIT 1"
        snapshot = (
            connection.execute(
                text(snapshot_query),
                {"snapshot_id": snapshot_id},
            )
            .mappings()
            .first()
        )
        run_query = "SELECT * FROM fetch_runs"
        if snapshot_id is not None:
            run_query += " WHERE snapshot_id=:snapshot_id"
        run_query += " ORDER BY started_at_ms DESC LIMIT 1"
        run = (
            connection.execute(
                text(run_query),
                {
                    "snapshot_id": snapshot_id,
                },
            )
            .mappings()
            .first()
        )
        collection = None
        if run is not None:
            results = connection.execute(
                text(
                    "SELECT cinema_id, target_date, outcome, count, previous_count, "
                    "duration_ms, error_type, observed_at_ms FROM fetch_results "
                    "WHERE run_id=:id ORDER BY cinema_id, target_date"
                ),
                {"id": run["id"]},
            ).mappings()
            collection = {
                "run_id": run["id"],
                "status": run["status"],
                "snapshot_id": run["snapshot_id"],
                "started_at": utc_datetime(run["started_at_ms"]).isoformat(),
                "finished_at": utc_datetime(run["finished_at_ms"]).isoformat()
                if run["finished_at_ms"] is not None
                else None,
                "results": [dict(result) for result in results],
            }
        if snapshot is None:
            if snapshot_id is not None:
                raise SnapshotNotFound
            return ScreeningPage(
                as_of=utc_datetime(now),
                collection=collection,
                snapshot=None,
                total=0,
                limit=limit,
                offset=offset,
                next_offset=None,
                screenings=[],
            )
        params: dict[str, object] = {
            "snapshot_id": snapshot["id"],
            "limit": limit,
            "offset": offset,
        }
        condition = "s.snapshot_id = :snapshot_id"
        if ordinal is not None:
            condition += " AND s.ordinal = :ordinal"
            params["ordinal"] = ordinal
        if cinema_id is not None:
            condition += " AND s.cinema_id = :cinema_id"
            params["cinema_id"] = cinema_id
        if cinema_ids:
            names = [f"cinema_{i}" for i in range(len(cinema_ids))]
            params.update(zip(names, cinema_ids, strict=True))
            condition += (
                " AND s.cinema_id IN (" + ",".join(":" + n for n in names) + ")"
            )
        if target_date is not None:
            zone = ZoneInfo("Europe/Warsaw")
            start = datetime.combine(target_date, datetime.min.time(), zone)
            end = datetime.combine(
                target_date + timedelta(days=1), datetime.min.time(), zone
            )
            params.update(
                day_start=int(start.timestamp() * 1000),
                day_end=int(end.timestamp() * 1000),
            )
            condition += " AND s.starts_at_ms>=:day_start AND s.starts_at_ms<:day_end"
        if q:
            driver = connection.connection.driver_connection
            assert driver is not None
            driver.create_function(
                "public_casefold",
                1,
                lambda v: str(v or "").casefold(),
                deterministic=True,
            )
            params["q"] = (
                "%"
                + q.casefold().replace("!", "!!").replace("%", "!%").replace("_", "!_")
                + "%"
            )
            condition += (
                " AND (public_casefold(s.title_raw) LIKE :q ESCAPE '!' "
                "OR public_casefold(s.title_norm) LIKE :q ESCAPE '!' "
                "OR public_casefold(json_extract(CASE WHEN json_valid(p.payload) "
                "THEN p.payload ELSE '{}' END,'$.metadata.original_title')) "
                "LIKE :q ESCAPE '!')"
            )
        joined = (
            "screenings s LEFT JOIN screening_films f ON f.snapshot_id=s.snapshot_id "
            "AND f.ordinal=s.ordinal LEFT JOIN film_payloads p ON p.id=f.payload_id"
        )
        if not include_public and not q:
            joined = "screenings s"
        selection = (
            "s.*,f.film_id,f.enriched_at_ms,p.payload AS film_payload"
            if include_public or q
            else "s.*,NULL AS film_id,NULL AS enriched_at_ms,NULL AS film_payload"
        )
        total = int(
            connection.execute(
                text("SELECT count(*) FROM " + joined + " WHERE " + condition),
                params,
            ).scalar_one()
        )
        rows = [
            dict(row)
            for row in connection.execute(
                text(
                    "SELECT "
                    + selection
                    + " FROM "
                    + joined
                    + " WHERE "
                    + condition
                    + " ORDER BY s.starts_at_ms, s.ordinal LIMIT :limit OFFSET :offset"
                ),
                params,
            ).mappings()
        ]
        if group_selection is not None:
            # Build identity aliases from the whole pinned publication, rather
            # than letting a cinema/date filter hide a conflicting film identity.
            all_rows = [
                dict(r)
                for r in connection.execute(
                    text(
                        "SELECT "
                        + selection
                        + " FROM "
                        + joined
                        + (
                            " WHERE s.snapshot_id=:snapshot_id ORDER BY "
                            "s.starts_at_ms,s.ordinal LIMIT 10001"
                        )
                    ),
                    params,
                ).mappings()
            ]
            matching = set(
                connection.execute(
                    text("SELECT s.ordinal FROM " + joined + " WHERE " + condition),
                    params,
                ).scalars()
            )
            rows = [r for r in all_rows if r["ordinal"] in matching]
        projected = {}
        prices = {}
        if include_public and group_selection is None:
            for first in range(0, len(rows), 200):
                prices.update(prices_batch(connection, rows[first : first + 200], now))
                projected.update(
                    availability_batch(connection, rows[first : first + 200], now)
                )
    if group_selection is not None:
        # CPU-heavy identity resolution must not keep SQLite read locks open.
        rows = group_selection(all_rows, rows)
        with engine.connect() as connection, connection.begin():
            require_schema(connection)
            if connection.execute(
                text("SELECT 1 FROM snapshot_expirations WHERE snapshot_id=:id"),
                {"id": snapshot["id"]},
            ).first():
                raise SnapshotNotFound
            if include_public:
                for first in range(0, len(rows), 200):
                    prices.update(
                        prices_batch(connection, rows[first : first + 200], now)
                    )
                    projected.update(
                        availability_batch(connection, rows[first : first + 200], now)
                    )
    # Release the read transaction before JSON/Pydantic rendering.
    screenings = [
        ScreeningView(
            id=f"{row['snapshot_id']}:{row['ordinal']}",
            screening_key=projected[row["ordinal"]][0] if include_public else None,
            schedule_status=projected[row["ordinal"]][1]
            if include_public
            else "listed",
            availability=projected[row["ordinal"]][2] if include_public else None,
            ticket_price=prices.get(row["ordinal"], TicketPriceView()),
            temporal_status="started" if row["starts_at_ms"] <= now else "upcoming",
            booking_link_kind=booking_link_kind(
                row["booking_url"],
                projected[row["ordinal"]][0] if include_public else None,
            ),
            film=film_view(row),
            cinema_id=row["cinema_id"],
            cinema_name=row["cinema_name"],
            title_raw=row["title_raw"],
            title_norm=row["title_norm"],
            starts_at=utc_datetime(row["starts_at_ms"]),
            scraped_at=utc_datetime(row["scraped_at_ms"]),
            duration_min=row["duration_min"],
            language=row["language"],
            tags=json.loads(row["tags"]),
            booking_url=row["booking_url"],
            poster_url=row["poster_url"]
            or (film.poster_url if (film := film_view(row)) else None),
        )
        for row in rows
    ]
    return ScreeningPage(
        as_of=utc_datetime(now),
        collection=collection,
        snapshot=SnapshotView(
            id=snapshot["id"],
            generated_at=utc_datetime(snapshot["generated_at_ms"]),
            imported_at=utc_datetime(snapshot["imported_at_ms"]),
            source_timezone=snapshot["source_timezone"],
            row_count=snapshot["row_count"],
        ),
        total=total,
        limit=limit,
        offset=offset,
        next_offset=offset + limit if offset + limit < total else None,
        screenings=screenings,
    )


def booking_link_kind(
    url: str | None, key: str | None
) -> Literal["direct", "repertoire", "details", "unknown"]:
    if key is not None:
        return "direct"
    path = urlsplit(url or "").path.casefold()
    if "repertuar" in path or "repertoire" in path:
        return "repertoire"
    if "/film" in path:
        return "details"
    return "unknown"
