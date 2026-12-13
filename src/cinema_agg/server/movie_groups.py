"""Complete stored movie groups, with separate Ukrainian display versions."""

import hashlib
import json
import re
from collections import defaultdict
from datetime import date, datetime
from functools import lru_cache
from typing import Any, Literal, cast

from pydantic import BaseModel, Field
from sqlalchemy import Engine

from ..posters import film_title, title_key
from .contracts import ScreeningView, SnapshotView
from .film_metadata import combine_verified
from .public_contracts import FilmView
from .public_projection import confirmed_tmdb_id, film_view, public_url
from .repository import screenings_page


class GroupingChanged(Exception):
    """Enrichment changed membership between pages; restart with the latest token."""


class GroupingTooLarge(Exception):
    """A complete response exceeds the bounded grouping budget."""


class MovieScreening(ScreeningView):
    film: FilmView | None = Field(default=None, exclude=True)
    poster_url: str | None = Field(default=None, exclude=True)
    runtime_minutes: int | None = None
    runtime_scope: str | None = None


class MovieGroup(BaseModel):
    id: str
    title: str
    version: Literal["standard", "ukrainian"]
    grouping_reason: Literal[
        "verified_identity", "unique_verified_title", "provider_metadata", "venue_title"
    ]
    film: FilmView | None = None
    poster_url: str | None = None
    title_variants: list[str]
    screening_count: int
    screenings: list[MovieScreening]


class MoviePage(BaseModel):
    as_of: datetime
    timezone: str = "Europe/Warsaw"
    snapshot: SnapshotView | None
    collection: dict[str, object] | None = None
    grouping_revision: str
    total: int
    total_screenings: int
    limit: int
    offset: int
    next_offset: int | None
    movies: list[MovieGroup]


@lru_cache(maxsize=2048)
def clean_title(value: str) -> str:
    # Reuse exhibition suffix handling; strip ONLY recognised colon prefixes.
    # Never use the broader search cleaner which drops arbitrary bracket/dash text.
    value = re.sub(
        r"^(?:premiera|przedpremiera|pokaz przedpremierowy)\s*:\s*",
        "",
        value,
        flags=re.I,
    )
    previous = None
    while value != previous:
        previous, value = value, film_title(value)
    return value


def version(row: dict[str, Any]) -> Literal["standard", "ukrainian"]:
    tags = json.loads(row["tags"]) if isinstance(row["tags"], str) else row["tags"]
    if any(str(t).casefold() in {"ua", "ukr"} for t in tags) or str(
        row["language"]
    ).casefold() in {"ua", "uk", "ukr", "ukrainian"}:
        return "ukrainian"
    if re.search(
        r"(?:[-–|]\s*|[\[(]\s*)(?:ua|ukr)\b|\s(?:ua|ukr)\s*$"
        r"|po ukraińsku|ukraiński dubbing|dubbing ukraiński"
        r"|napisy ukraińskie|wersja ukraińska",
        row["title_raw"],
        re.I,
    ):
        return "ukrainian"
    return "standard"


@lru_cache(maxsize=2048)
def director_key(value: str) -> str:
    return "|".join(
        sorted(
            title_key(part)
            for part in re.split(r"[,;/&]|\bi\b|\band\b", value, flags=re.I)
            if part.strip()
        )
    )


def resolved_films(rows: list[dict[str, Any]]) -> dict[int, FilmView | None]:
    films = {r["ordinal"]: film_view(r) for r in rows}
    verified = {
        film.tmdb_id: film
        for film in films.values()
        if film and film.identity_status == "tmdb_verified" and film.tmdb_id
    }
    for row in rows:
        tmdb_id = confirmed_tmdb_id(row)
        target = verified.get(tmdb_id) if tmdb_id else None
        film = films[row["ordinal"]]
        if target and (not film or film.identity_status == "provisional"):
            # Preserve the screening's own runtime in its screening response.
            films[row["ordinal"]] = target
    return films


def identity_index(
    rows: list[dict[str, Any]], films: dict[int, FilmView | None]
) -> dict[int, tuple[str, str]]:
    known: dict[int, list[FilmView]] = defaultdict(list)
    provisional: dict[str, list[FilmView]] = defaultdict(list)
    for film in films.values():
        if film and film.identity_status == "tmdb_verified" and film.tmdb_id:
            known[film.tmdb_id].append(film)
        elif film:
            provisional[film.id].append(film)

    def summaries(
        groups: dict[Any, list[FilmView]],
    ) -> dict[Any, tuple[set[int], set[str]]]:
        return {
            key: (
                {f.production_year for f in values if f.production_year},
                {director_key(f.director) for f in values if f.director},
            )
            for key, values in groups.items()
        }

    known_facts, provisional_facts = summaries(known), summaries(provisional)
    aliases: dict[str, set[str]] = defaultdict(set)
    facts: dict[str, tuple[int | None, str]] = {}
    verified = {}
    for row in rows:
        film = films[row["ordinal"]]
        if not film or film.identity_status != "tmdb_verified" or not film.tmdb_id:
            continue
        years, directors = known_facts[film.tmdb_id]
        year = film.production_year or (next(iter(years)) if len(years) == 1 else None)
        director = (
            director_key(film.director)
            if film.director
            else next(iter(directors))
            if len(directors) == 1
            else ""
        )
        key = f"tmdb:{film.tmdb_id}|{year}|{director}"
        verified[row["ordinal"]] = key
        facts[key] = (year, director)
        for label in [
            clean_title(row["title_raw"]),
            film.display_title,
            film.original_title,
        ]:
            if label:
                aliases[title_key(clean_title(label))].add(key)
    # Provider-backed identities are useful even when TMDB has not verified them.
    # Anchor a title with a known director or year, filling only unambiguous
    # fields from the same stored film identity, then attach weaker
    # matching aliases only when the entire publication has one compatible anchor.
    for row in rows:
        film = films[row["ordinal"]]
        if (
            not film
            or row["ordinal"] in verified
            or not (film.production_year or film.director)
        ):
            continue
        years, directors = provisional_facts[film.id]
        year = film.production_year or (next(iter(years)) if len(years) == 1 else None)
        director = (
            director_key(film.director)
            if film.director
            else next(iter(directors))
            if len(directors) == 1
            else ""
        )
        labels = [
            clean_title(row["title_raw"]),
            film.display_title,
            film.original_title,
        ]
        possible = set().union(
            *(
                aliases.get(title_key(clean_title(label)), set())
                for label in labels
                if label
            )
        )
        possible = {
            k
            for k in possible
            if facts[k][0] in (None, year) and facts[k][1] in ("", director)
        }
        canonical = title_key(clean_title(film.display_title or row["title_raw"]))
        key = (
            next(iter(possible))
            if len(possible) == 1
            else f"metadata:{canonical}|{year}|{director}"
        )
        facts[key] = (year, director)
        for label in labels:
            if label:
                aliases[title_key(clean_title(label))].add(key)
    result = {}
    for row in rows:
        ordinal = row["ordinal"]
        film = films[ordinal]
        title = title_key(clean_title(row["title_raw"]))
        year = film.production_year if film else None
        director = director_key(film.director) if film and film.director else ""
        if ordinal in verified:
            key, reason = verified[ordinal], "verified_identity"
        else:
            candidates = set(aliases.get(title, set()))
            if film and film.original_title and year and director:
                candidates.update(
                    aliases.get(title_key(clean_title(film.original_title)), set())
                )
            candidates = {
                k
                for k in candidates
                if (not year or facts[k][0] in (None, year))
                and (not director or facts[k][1] in ("", director))
            }
            if len(candidates) == 1:
                key = next(iter(candidates))
                reason = (
                    "unique_verified_title"
                    if key.startswith("tmdb:")
                    else "provider_metadata"
                )
            elif year and director:
                key, reason = f"metadata:{title}|{year}|{director}", "provider_metadata"
            else:
                # Provisional enrichment IDs may be shared through title aliases.
                # Avoid asserting cross-venue identity when evidence is insufficient.
                key, reason = (
                    f"venue:{row['cinema_id']}|{title}|{year}|{director}",
                    "venue_title",
                )
        raw = key + "|" + version(row)
        result[ordinal] = (hashlib.sha256(raw.encode()).hexdigest(), reason)
    return result


def movies_page(
    engine: Engine,
    *,
    limit: int,
    offset: int,
    snapshot_id: str | None = None,
    grouping_revision: str | None = None,
    target_date: date | None = None,
    cinema_id: str | None = None,
    cinema_ids: list[str] | None = None,
    q: str | None = None,
    film_id: str | None = None,
    now: int | None = None,
) -> MoviePage:
    indexed: dict[str, list[dict[str, Any]]] = {}
    identities: dict[int, tuple[str, str]] = {}
    chosen: list[str] = []
    revision = ""
    metadata: dict[str, list[FilmView]] = defaultdict(list)

    def select(
        all_rows: list[dict[str, Any]], matched: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        nonlocal identities, chosen, revision
        if len(all_rows) > 10000:
            raise GroupingTooLarge
        films = resolved_films(all_rows)
        identities = identity_index(all_rows, films)
        for row in all_rows:
            if film := films[row["ordinal"]]:
                metadata[identities[row["ordinal"]][0]].append(film)
        for row in matched:
            if film_id and not any(
                f.id == film_id for f in metadata[identities[row["ordinal"]][0]]
            ):
                continue
            indexed.setdefault(identities[row["ordinal"]][0], []).append(row)
        # Rows are ordered by start/ordinal; group ordering is earliest matching start.
        membership = [
            (key, [r["ordinal"] for r in rows]) for key, rows in indexed.items()
        ]
        revision = hashlib.sha256(
            json.dumps(
                [all_rows[0]["snapshot_id"] if all_rows else snapshot_id, membership],
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        if grouping_revision and grouping_revision != revision:
            raise GroupingChanged
        chosen = list(indexed)[offset : offset + limit]
        selected = [r for key in chosen for r in indexed[key]]
        if len(selected) > 5000:
            raise GroupingTooLarge
        return selected

    page = screenings_page(
        engine,
        limit=1,
        offset=0,
        snapshot_id=snapshot_id,
        target_date=target_date,
        cinema_id=cinema_id,
        cinema_ids=cinema_ids,
        q=q,
        now=now,
        group_selection=select,
    )
    groups = []
    views = {int(r.id.split(":")[1]): r for r in page.screenings}
    for key in chosen:
        members = [views[r["ordinal"]] for r in indexed[key]]
        candidates = metadata[key]
        candidates.sort(
            key=lambda f: (
                f.identity_status == "tmdb_verified",
                -len(f.missing_fields),
                f.enriched_at,
            ),
            reverse=True,
        )
        film = combine_verified(candidates[0], candidates) if candidates else None
        # Provider-specific cut runtimes belong to individual screenings.
        group_film = (
            film.model_copy(
                update={
                    "runtime_minutes": None,
                    "runtime_scope": None,
                    "missing_fields": sorted(
                        set(film.missing_fields) | {"runtime_minutes"}
                    ),
                }
            )
            if film and film.runtime_scope == "cinema_film_page"
            else film
        )
        groups.append(
            MovieGroup(
                id=key,
                title=film.display_title
                if version(indexed[key][0]) != "ukrainian"
                and film
                and film.display_title
                else clean_title(members[0].title_raw),
                version=version(indexed[key][0]),
                grouping_reason=cast(
                    Literal[
                        "verified_identity",
                        "unique_verified_title",
                        "provider_metadata",
                        "venue_title",
                    ],
                    identities[indexed[key][0]["ordinal"]][1],
                ),
                film=group_film,
                poster_url=film.poster_url
                if film and film.poster_url
                else public_url(members[0].poster_url),
                title_variants=sorted({r.title_raw for r in members}),
                screening_count=len(members),
                screenings=[
                    MovieScreening(
                        **r.model_dump(),
                        runtime_minutes=r.film.runtime_minutes
                        if r.film
                        else r.duration_min,
                        runtime_scope=r.film.runtime_scope if r.film else None,
                    )
                    for r in members
                ],
            )
        )
    return MoviePage(
        as_of=page.as_of,
        snapshot=page.snapshot,
        collection=page.collection,
        grouping_revision=revision or hashlib.sha256(b"empty").hexdigest(),
        total=len(indexed),
        total_screenings=sum(len(rows) for rows in indexed.values()),
        limit=limit,
        offset=offset,
        next_offset=offset + limit if offset + limit < len(indexed) else None,
        movies=groups,
    )
