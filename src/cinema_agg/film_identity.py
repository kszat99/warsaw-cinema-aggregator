"""Bounded candidate verification using independent cinema identity evidence."""

import asyncio
import re

import httpx

from .posters import title_key


def people(value):
    return {title_key(p) for p in re.split(r"[,;]", value or "") if p.strip()}


def evidence_for(movie, source):
    """Year conflicts require director AND two actors, never runtime alone."""
    if title_key(movie.get("original_title") or "") != title_key(
        source.get("original_title") or ""
    ):
        return None
    crew = movie.get("credits", {}).get("crew", [])
    directors = {
        title_key(p["name"])
        for p in crew
        if p.get("job") == "Director" and p.get("name")
    }
    expected = people(source.get("director"))
    if not expected or not expected.issubset(directors):
        return None
    actors = {
        title_key(p["name"])
        for p in movie.get("credits", {}).get("cast", [])
        if p.get("name")
    }
    overlap = people(source.get("cast")) & actors
    year = source.get("production_year")
    release = str(movie.get("release_date") or "")[:4]
    same_year = bool(year and release == str(year))
    if not same_year and len(overlap) < 2:
        return None
    return {
        "tmdb_id": movie["id"],
        "original_title_match": True,
        "director_match": True,
        "matching_actors": sorted(overlap),
        "year_conflict": bool(year and not same_year),
        "method": "cinema_title_director_cast_v1",
    }


async def verify_candidates(client, candidates, source, api_key):
    accepted = {}
    seen = set()
    for candidate in candidates[:5]:
        identity = candidate.get("id")
        if type(identity) is not int or identity <= 0 or identity in seen:
            continue
        seen.add(identity)
        if title_key(candidate.get("original_title") or "") != title_key(
            source.get("original_title") or ""
        ):
            continue
        try:
            response = await client.get(
                f"https://api.themoviedb.org/3/movie/{identity}",
                params={
                    "api_key": api_key,
                    "language": "pl-PL",
                    "append_to_response": "credits",
                },
                follow_redirects=False,
            )
            response.raise_for_status()
            if response.status_code != 200 or len(response.content) > 2_000_000:
                return None
            movie = response.json()
            if movie.get("id") != identity:
                return None
            evidence = evidence_for(movie, source)
            if evidence:
                accepted[identity] = evidence
        except (httpx.HTTPError, ValueError, TypeError, KeyError, AttributeError):
            # An unread candidate could be a competing match. Do not accept another.
            return None
        await asyncio.sleep(0.3)
    return next(iter(accepted.values())) if len(accepted) == 1 else None
