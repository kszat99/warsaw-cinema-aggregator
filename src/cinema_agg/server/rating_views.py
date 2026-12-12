"""Read stored source ratings; embed references are not invented histogram data."""

import json
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import Engine, text

from .contracts import utc_datetime
from .database import require_schema


class HistogramView(BaseModel):
    kind: Literal["not_exposed", "external_embed", "buckets", "not_available"]
    url: str | None = None
    buckets: list[int] | None = None
    first_rating: int | None = None
    rating_step: int | None = None


class DescriptionView(BaseModel):
    text: str
    language: Literal["pl"] = "pl"
    source: Literal["filmweb"] = "filmweb"
    source_url: str
    author: str | None = None
    checked_at: datetime


class RatingView(BaseModel):
    source: Literal["tmdb", "letterboxd", "filmweb"]
    score: float | None = None
    scale_max: int
    votes: int | None = None
    reviews: int | None = None
    checked_at: datetime | None = None
    stale: bool = False
    update_state: str
    source_url: str
    histogram: HistogramView
    description: DescriptionView | None = None


class RatingsView(BaseModel):
    tmdb_id: int
    as_of: datetime
    ratings: list[RatingView]


def ratings_view(engine: Engine, identity: int, now: int) -> RatingsView | None:
    with engine.connect() as db:
        require_schema(db)
        if not db.execute(
            text("SELECT 1 FROM films WHERE tmdb_id=:id"), {"id": identity}
        ).first():
            return None
        rows = {
            r["source"]: dict(r)
            for r in db.execute(
                text("SELECT * FROM film_ratings WHERE tmdb_id=:id"), {"id": identity}
            ).mappings()
        }
        description = (
            db.execute(
                text("SELECT * FROM film_descriptions WHERE tmdb_id=:id"),
                {"id": identity},
            )
            .mappings()
            .first()
        )
    values = []
    for source in ("tmdb", "letterboxd", "filmweb"):
        row: dict[str, Any] = rows.get(source, {})
        checked = row.get("checked_at_ms")
        values.append(
            RatingView(
                source=source,
                score=row.get("score"),
                scale_max=5 if source == "letterboxd" else 10,
                votes=row.get("votes"),
                reviews=row.get("reviews"),
                checked_at=utc_datetime(checked) if checked else None,
                stale=bool(checked and now - checked > 36 * 3600_000),
                update_state=row.get("outcome", "pending_identity_registration"),
                description=DescriptionView(
                    text=description["text"],
                    source_url=description["source_url"],
                    author=description["author"],
                    checked_at=utc_datetime(description["checked_at_ms"]),
                )
                if source == "filmweb" and description and description["text"]
                else None,
                source_url=row.get("source_url")
                or (
                    f"https://www.themoviedb.org/movie/{identity}"
                    if source == "tmdb"
                    else f"https://letterboxd.com/tmdb/{identity}/"
                    if source == "letterboxd"
                    else "https://www.filmweb.pl/"
                ),
                histogram=HistogramView(kind="not_exposed")
                if source == "tmdb"
                else HistogramView(
                    kind="external_embed",
                    url=f"https://embed.letterboxd.com/tmdb/{identity}/embed-histogram/",
                )
                if source == "letterboxd"
                else HistogramView(
                    kind="buckets" if row.get("histogram_json") else "not_available",
                    buckets=json.loads(row["histogram_json"])
                    if row.get("histogram_json")
                    else None,
                    first_rating=1 if row.get("histogram_json") else None,
                    rating_step=1 if row.get("histogram_json") else None,
                ),
            )
        )
    return RatingsView(tmdb_id=identity, as_of=utc_datetime(now), ratings=values)
