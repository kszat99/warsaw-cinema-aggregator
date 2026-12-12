"""Small read-only rating adapters. No challenge bypasses or unbounded redirects."""

import json
import math
import re
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from bs4 import BeautifulSoup

USER_AGENT = "WarsawCinemaMetadata/0.1"
MAX_BYTES = 2_000_000


def letterboxd_url(value: str) -> str:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "letterboxd.com"
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"/film/[a-z0-9-]{1,180}/", parsed.path)
    ):
        raise ValueError("Unapproved Letterboxd film URL")
    return value


def validated_score(score: Any, votes: Any, maximum: int) -> tuple[float | None, int]:
    if type(votes) is not int or not 0 <= votes <= 1_000_000_000:
        raise ValueError("Invalid rating count")
    if votes == 0:
        return None, 0
    if type(score) not in {int, float} or not math.isfinite(score):
        raise ValueError("Invalid rating score")
    if not (0.5 if maximum == 5 else 0) <= score <= maximum:
        raise ValueError("Rating outside source scale")
    return float(score), votes


def tmdb_rating(data: Any, identity: int) -> dict[str, Any]:
    if not isinstance(data, dict) or data.get("id") != identity:
        raise ValueError("TMDB film identity mismatch")
    score, votes = validated_score(data.get("vote_average"), data.get("vote_count"), 10)
    return dict(
        score=score,
        votes=votes,
        reviews=None,
        source_url=f"https://www.themoviedb.org/movie/{identity}",
    )


def letterboxd_rating(html: str, identity: int, url: str) -> dict[str, Any]:
    letterboxd_url(url)
    soup = BeautifulSoup(html, "lxml")
    if (
        not soup.body
        or soup.body.get("data-tmdb-type") != "movie"
        or (soup.body.get("data-tmdb-id") != str(identity))
    ):
        raise ValueError("Letterboxd film identity not verified")
    movies: list[dict[str, Any]] = []
    for script in soup.find_all("script", type="application/ld+json"):
        raw = script.get_text()
        # Letterboxd wraps JSON-LD in CDATA comments. Never execute page scripts.
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end < start:
            continue
        try:
            data = json.loads(raw[start : end + 1])
        except ValueError:
            continue
        nodes = data.get("@graph", [data]) if isinstance(data, dict) else []
        movies.extend(
            n for n in nodes if isinstance(n, dict) and n.get("@type") == "Movie"
        )
    if len(movies) != 1:
        raise ValueError("No unique structured Movie rating")
    aggregate = movies[0].get("aggregateRating")
    if aggregate is None:
        return {"outcome": "not_published"}
    if not isinstance(aggregate, dict) or aggregate.get("bestRating") != 5:
        raise ValueError("Letterboxd aggregate rating missing")
    score, votes = validated_score(
        aggregate.get("ratingValue"), aggregate.get("ratingCount"), 5
    )
    reviews = aggregate.get("reviewCount")
    if reviews is not None and (
        type(reviews) is not int or not 0 <= reviews <= 1_000_000_000
    ):
        raise ValueError("Invalid review count")
    return dict(score=score, votes=votes, reviews=reviews, source_url=url)


def fetch(
    client: httpx.Client,
    source: str,
    identity: int,
    canonical_url: str | None,
    api_key: str,
) -> dict[str, Any]:
    if source not in {"tmdb", "letterboxd"}:
        raise ValueError("Unknown rating source")
    if source == "tmdb" and not api_key:
        return {"outcome": "configuration_error"}
    url = (
        f"https://api.themoviedb.org/3/movie/{identity}"
        if source == "tmdb"
        else letterboxd_url(canonical_url)
        if canonical_url
        else f"https://letterboxd.com/tmdb/{identity}/"
    )
    with client.stream(
        "GET",
        url,
        params={"api_key": api_key} if source == "tmdb" else None,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
    ) as response:
        code = response.status_code
        if source == "letterboxd" and code in {301, 302, 303, 307, 308}:
            return dict(
                outcome="resolved",
                source_url=letterboxd_url(
                    urljoin(url, response.headers.get("Location", ""))
                ),
            )
        if code != 200:
            return {
                "outcome": "blocked"
                if code in {403, 429}
                else "not_found"
                if code == 404
                else "configuration_error"
                if code == 401
                else "upstream_error",
                "http_status": code,
                "retry_after": response.headers.get("Retry-After"),
            }
        chunks = bytearray()
        for chunk in response.iter_bytes():
            chunks.extend(chunk)
            if len(chunks) > MAX_BYTES:
                raise ValueError("Oversized rating response")
        body = bytes(chunks).decode("utf-8")
        if source == "tmdb":
            result = tmdb_rating(json.loads(body), identity)
        else:
            result = letterboxd_rating(body, identity, canonical_url or "")
        return {"outcome": "success", **result}
