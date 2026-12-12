"""Small read-only discovery snapshots; public requests never build rankings."""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from sqlalchemy import Engine, text

from .contracts import utc_datetime
from .database import require_schema
from .public_contracts import FilmView


class DiscoveryFilm(BaseModel):
    film: FilmView | None = None
    film_id: str | None = None
    tmdb_id: int | None = None
    identity_status: Literal["tmdb_verified", "provisional"]
    title: str
    original_title: str | None = None
    poster_url: str | None = None
    ratings_url: str | None = None
    screenings_url: str | None = None
    has_upcoming_screenings: bool = False
    first_seen_at: datetime | None = None
    first_seen_provenance: str | None = None
    unavailable_seats: int | None = None
    measured_screenings: int | None = None
    known_screenings: int | None = None
    earliest_sample_at: datetime | None = None
    latest_sample_at: datetime | None = None
    polish_release_date: str | None = None
    international_release_date: str | None = None
    display_release_date: str | None = None
    release_scope: Literal["poland", "international"] | None = None
    release_checked_at: datetime | None = None
    source_url: str | None = None


class DiscoveryList(BaseModel):
    kind: Literal["popular", "arrivals", "upcoming"]
    status: Literal["not_ready", "ok", "stale", "update_failed"]
    generated_at: datetime | None = None
    last_attempt_at: datetime | None = None
    source_snapshot: str | None = None
    window_start: datetime | None = None
    window_end: datetime | None = None
    partial_coverage: bool = False
    excluded_screenings: int = 0
    items: list[DiscoveryFilm] = Field(default_factory=list)


class DiscoveryPage(BaseModel):
    as_of: datetime
    timezone: str = "Europe/Warsaw"
    scope: str = "all_tracked_cinemas"
    lists: list[DiscoveryList]


def discovery_page(engine: Engine, now: int) -> DiscoveryPage:
    with engine.connect() as db:
        require_schema(db)
        rows = [
            dict(r)
            for r in db.execute(
                text("SELECT * FROM discovery_lists ORDER BY kind")
            ).mappings()
        ]
    lists = []
    for row in rows:
        generated = row["generated_at_ms"]
        lifetime = 36 * 3600_000 if row["kind"] == "upcoming" else 2 * 3600_000
        status: Literal["not_ready", "ok", "stale", "update_failed"] = (
            "update_failed"
            if row["error_type"]
            else "not_ready"
            if not generated
            else "stale"
            if now - generated > lifetime
            else "ok"
        )
        items = [
            DiscoveryFilm.model_validate(item) for item in json.loads(row["payload"])
        ]
        lists.append(
            DiscoveryList(
                kind=row["kind"],
                status=status,
                generated_at=utc_datetime(generated) if generated else None,
                last_attempt_at=utc_datetime(row["last_attempt_ms"])
                if row["last_attempt_ms"]
                else None,
                source_snapshot=row["source_snapshot"],
                window_start=utc_datetime(row["window_start_ms"])
                if row["window_start_ms"]
                else None,
                window_end=utc_datetime(row["window_end_ms"])
                if row["window_end_ms"]
                else None,
                excluded_screenings=row["excluded_screenings"],
                partial_coverage=bool(row["excluded_screenings"])
                or any(
                    (i.measured_screenings or 0) < (i.known_screenings or 0)
                    for i in items
                ),
                items=items,
            )
        )
    return DiscoveryPage(as_of=utc_datetime(now), lists=lists)
