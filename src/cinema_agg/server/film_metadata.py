"""Source-preserving, deterministic film facets shared by API and review tools."""

import re
from collections.abc import Iterable
from typing import Any

from .public_contracts import FilmView

GENRES = {
    "animowany": "animacja",
    "animation": "animacja",
    "drama": "dramat",
    "dokument": "dokumentalny",
    "documentary": "dokumentalny",
    "crime": "kryminał",
    "kryminalny": "kryminał",
    "comedy": "komedia",
    "action": "akcja",
    "family": "familijny",
    "romance": "romans",
    "sci-fi": "science fiction",
    "science-fiction": "science fiction",
    "fantastyka naukowa": "science fiction",
    "adventure": "przygodowy",
}
EVENTS = {
    "marathon": r"\bmaraton(?:y|u|em)?\b",
    "collection": r"\b(?:zestaw|blok|pakiet) (?:filmów|krótkich|animacji)\b",
    "stage": (r"\b(?:royal ballet and opera|metropolitan opera|"
              r"national theatre live|transmisja opery)\b"),
    "concert": r"\b(?:koncert na żywo|transmisja koncertu)\b",
}
TYPES = {
    "film",
    "short",
    "collection",
    "marathon",
    "stage",
    "concert",
    "festival",
    "special",
}
STABLE = (
    "original_title",
    "director",
    "genres",
    "cast",
    "production_year",
    "release_year",
)


def facets(title: str, director: str | None, genres: str | None) -> dict[str, Any]:
    people = [
        x.strip()
        for x in re.split(r"[,;/&]|\s+(?:i|and)\s+", director or "", flags=re.I)
        if x.strip()
    ]
    tags = [
        " ".join(x.casefold().split())
        for x in re.split(r"[,;/|]", genres or "")
        if x.strip()
    ]
    kind = next(
        (name for name, pattern in EVENTS.items() if re.search(pattern, title, re.I)),
        "film",
    )
    if kind == "film":
        kind = next(
            (
                k
                for t, k in (
                    ("maraton", "marathon"),
                    ("koncert", "concert"),
                    ("opera", "stage"),
                    ("balet", "stage"),
                    ("wystawa", "special"),
                    ("krótkometrażowy", "short"),
                )
                if t in tags
            ),
            kind,
        )
    return dict(
        directors=list(dict.fromkeys(people)),
        genre_keys=list(dict.fromkeys(GENRES.get(t, t) for t in tags)),
        event_type=kind,
    )


def combine_verified(primary: FilmView, candidates: Iterable[FilmView]) -> FilmView:
    """Fill unanimous gaps on one verified ID, excluding cut-specific fields."""
    if not primary.tmdb_id or primary.identity_status != "tmdb_verified":
        return primary
    peers = [
        f
        for f in candidates
        if f.tmdb_id == primary.tmdb_id and f.identity_status == "tmdb_verified"
    ]
    sources = primary.field_sources.copy()
    changes: dict[str, Any] = {}
    for key in STABLE:
        if getattr(primary, key):
            continue
        donors = [f for f in peers if getattr(f, key) and f.field_sources.get(key)]
        if len({getattr(f, key) for f in donors}) == 1:
            changes[key] = getattr(donors[0], key)
            sources[key] = donors[0].field_sources[key]
    if not changes:
        return primary
    changes.update(
        facets(
            primary.display_title or "",
            changes.get("director", primary.director),
            changes.get("genres", primary.genres),
        )
    )
    changes["missing_fields"] = [k for k in primary.missing_fields if k not in changes]
    changes["field_sources"] = sources
    changes["source_urls"] = list(
        dict.fromkeys([*primary.source_urls, *sources.values()])
    )
    return primary.model_copy(update=changes)
