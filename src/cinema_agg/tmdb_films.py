"""Verified-title TMDB metadata fallback, independent of cinema poster availability."""

import asyncio
import json
import time
from pathlib import Path

import httpx

from .film_store import without_descriptions

from .posters import choose_match, film_title
from .film_identity import people, verify_candidates


class TMDBFilmService:
    def __init__(self, cache_path):
        self.cache_path = Path(cache_path)
        try:
            self.cache = without_descriptions(json.loads(self.cache_path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            self.cache = {}
        if not isinstance(self.cache, dict):
            self.cache = {}
        self.errors = []

    async def enrich(self, rows, posters):
        if not posters.api_key:
            self.errors.append(
                {"stage": "tmdb_metadata", "error_type": "KeyUnavailable"}
            )
            return
        failed = set()
        async with httpx.AsyncClient(timeout=15) as client:
            for row in rows:
                previous = row.get("film_metadata") or {}
                title = film_title(row["title"])
                year = str(previous.get("production_year") or row.get("year") or "")
                lookup = title + (f" ({year})" if year else "")
                decision = await posters.resolve(
                    lookup, original_title=previous.get("original_title")
                )
                evidence = None
                checked_details = {}
                identity = decision.get("tmdb_id")
                original = previous.get("original_title")
                director = previous.get("director")
                cast = previous.get("cast")
                fields = previous.get("field_sources", {})
                independent = all(
                    "themoviedb.org" not in str(fields.get(k, previous.get("source_url", "")))
                    for k in ("director", "cast", "original_title", "production_year")
                )
                if (
                    not identity and independent
                    and not decision.get("truncated", len(decision.get("candidates", [])) >= 5)
                    and ((original and director) or (director and cast)
                         or (original and year and cast))
                ):
                    evidence_key = "evidence-v2:" + json.dumps(
                        [
                            title,
                            [c.get("id") for c in decision.get("candidates", [])],
                            previous.get("original_title"),
                            previous.get("director"),
                            previous.get("cast"),
                            year,
                        ],
                        ensure_ascii=False,
                    )
                    saved = self.cache.get(evidence_key, {})
                    if time.time() - saved.get("checked_at", 0) < 7 * 86400:
                        evidence = saved.get("evidence")
                    else:
                        evidence = await verify_candidates(
                            client,
                            decision.get("candidates", []),
                            {**previous, "cinema_title": title,
                             "production_year": previous.get("production_year") or year or None},
                            posters.api_key,
                            details=checked_details,
                        )
                        if evidence:
                            self.cache[evidence_key] = {
                                "checked_at": time.time(),
                                "evidence": evidence,
                            }
                    if evidence:
                        identity = evidence["tmdb_id"]
                if type(identity) is not int or identity <= 0:
                    row["metadata_reason"] = decision.get(
                        "reason", "No unique exact match"
                    )
                    self.errors.append(
                        {
                            "stage": "tmdb_identity",
                            "title": title,
                            "reason": decision.get("reason", "No unique exact match"),
                        }
                    )
                    continue
                if identity in failed:
                    continue
                key = str(identity)
                metadata = self.cache.get(key)
                if (
                    not metadata
                    or "genres" not in metadata
                    or time.time() - metadata.get("checked_at", 0) > 7 * 86400
                ):
                    try:
                        movie = checked_details.get(identity)
                        if movie is None:
                            response = await client.get(
                                f"https://api.themoviedb.org/3/movie/{identity}",
                                params={
                                    "api_key": posters.api_key,
                                    "language": "pl-PL",
                                    "append_to_response": "credits",
                                },
                                follow_redirects=False,
                            )
                            response.raise_for_status()
                            if (
                                response.status_code != 200
                                or len(response.content) > 2_000_000
                            ):
                                raise ValueError("Unexpected TMDB detail response")
                            movie = response.json()
                        if (
                            movie.get("id") != identity
                            or not isinstance(movie.get("title"), str)
                            or not isinstance(movie.get("original_title"), str)
                        ):
                            raise ValueError("TMDB detail identity mismatch")
                        runtime = movie.get("runtime")
                        release = movie.get("release_date") or ""
                        if release and (
                            len(release) != 10 or not release[:4].isdigit()
                        ):
                            raise ValueError("Invalid TMDB release date")
                        metadata = {
                            "tmdb_id": identity,
                            "display_title": movie.get("title"),
                            "original_title": movie.get("original_title"),
                            "release_date": release or None,
                            "release_year": int(release[:4]) if release else None,
                            "runtime_minutes": runtime
                            if type(runtime) is int and 0 < runtime <= 1440
                            else None,
                            "runtime_scope": "base_film",
                            "genres": ", ".join(
                                g["name"]
                                for g in movie.get("genres", [])
                                if isinstance(g, dict)
                                and isinstance(g.get("name"), str)
                            )
                            or None,
                            "director": ", ".join(
                                p["name"]
                                for p in movie.get("credits", {}).get("crew", [])
                                if p.get("job") == "Director" and p.get("name")
                            )
                            or None,
                            "cast": ", ".join(
                                p["name"]
                                for p in movie.get("credits", {}).get("cast", [])[:6]
                                if p.get("name")
                            )
                            or None,
                            "source_url": f"https://www.themoviedb.org/movie/{identity}",
                            "cinema_id": "TMDB",
                            "checked_at": time.time(),
                        }
                        self.cache[key] = metadata
                        await asyncio.sleep(0.3)
                    except (
                        httpx.HTTPError,
                        ValueError,
                        TypeError,
                        KeyError,
                        AttributeError,
                    ) as error:
                        failed.add(identity)
                        self.errors.append(
                            {
                                "stage": "tmdb_metadata",
                                "title": title,
                                "error_type": type(error).__name__,
                            }
                        )
                        continue
                # Title-only acceptance must not override independent provider people.
                # Validate cached details too; field completeness is not identity proof.
                director_source = previous.get("field_sources", {}).get("director", previous.get("source_url", ""))
                if (previous.get("director") and metadata.get("director")
                    and director_source
                    and "themoviedb.org" not in director_source
                    and not people(previous["director"]) & people(metadata["director"])):
                    row["metadata_reason"] = "Cinema director conflicts with TMDB candidate"
                    self.errors.append({"stage": "tmdb_identity", "title": title,
                                        "reason": row["metadata_reason"]})
                    # Remove stale identity-specific fields if input already carried
                    # this candidate. Keep independent provider metadata/poster.
                    if previous.get("tmdb_id") == identity:
                        cleaned = dict(previous)
                        cleaned.pop("tmdb_id", None)
                        cleaned.pop("identity_evidence", None)
                        field_sources = dict(cleaned.get("field_sources", {}))
                        for field, url in list(field_sources.items()):
                            if f"/movie/{identity}" in str(url):
                                cleaned.pop(field, None)
                                field_sources.pop(field, None)
                        cleaned["field_sources"] = field_sources
                        for field in ("release_date", "release_year"):
                            cleaned.pop(field, None)
                        row["film_metadata"] = cleaned
                    continue
                # Revalidate cached identity too; a poster alone isn't identity evidence.
                matching = {
                    "id": identity,
                    "title": metadata.get("display_title"),
                    "original_title": metadata.get("original_title"),
                    "release_date": metadata.get("release_date") or "",
                    "poster_path": "/identity",
                }
                if not evidence and not choose_match(
                    [matching],
                    [title, previous.get("original_title") or title],
                    year or None,
                ):
                    row["metadata_reason"] = "Detail title/year mismatch"
                    self.errors.append(
                        {
                            "stage": "tmdb_identity",
                            "title": title,
                            "reason": "Detail title/year mismatch",
                        }
                    )
                    continue
                combined = {
                    **metadata,
                    **{
                        k: v
                        for k, v in previous.items()
                        if v is not None and v != "" and v != [] and v != {}
                    },
                }
                if evidence:
                    combined["identity_evidence"] = evidence
                    if evidence["year_conflict"]:
                        combined["conflicts"] = [
                            {
                                "field": "year",
                                "cinema_value": previous.get("production_year"),
                                "tmdb_release_year": metadata.get("release_year"),
                                "source_url": previous.get("source_url"),
                            }
                        ]
                    if not row.get("url"):
                        candidate = next(
                            c for c in decision["candidates"] if c["id"] == identity
                        )
                        row.update(
                            url=candidate["url"],
                            source="tmdb",
                            reason="Title and independent credits verified automatically",
                        )
                combined["field_sources"] = {
                    k: (
                        previous.get("field_sources", {}).get(k, previous["source_url"])
                        if previous.get(k)
                        else metadata["source_url"]
                    )
                    for k in (
                        "original_title",
                        "production_year",
                        "release_year",
                        "director",
                        "runtime_minutes",
                        "cast",
                        "genres",
                    )
                    if combined.get(k) is not None
                }
                # Do not relabel cinema runtime as base-film runtime.
                if previous.get("runtime_minutes"):
                    combined["runtime_scope"] = previous.get(
                        "runtime_scope", "cinema_film_page"
                    )
                row["film_metadata"] = combined
                row.setdefault("metadata_sources", []).append(metadata)
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self.cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )
