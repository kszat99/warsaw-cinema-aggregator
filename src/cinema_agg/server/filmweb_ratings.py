"""Verify title, year and director before ratings with one read per claim."""

import json
import re
import unicodedata
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
from bs4 import BeautifulSoup
from sqlalchemy import Connection, text

from .rating_sources import MAX_BYTES, USER_AGENT, validated_score

ROOT = "https://www.filmweb.pl"


class RatingPayloadError(ValueError):
    """A specific film's rating payload failed validation after a valid HTTP read."""

    def __init__(self, code: str, details: dict[str, Any]):
        super().__init__(code)
        self.details = {"code": code, **details}


def normalized(value: Any) -> str:
    if not isinstance(value, str):
        return ""
    value = unicodedata.normalize("NFKD", value.casefold().replace("ł", "l"))
    return " ".join(
        "".join(
            c if c.isalnum() else " " for c in value if not unicodedata.combining(c)
        ).split()
    )


def context(db: Connection, identity: int) -> dict[str, Any]:
    rows = db.execute(text(
        "SELECT p.payload FROM films f JOIN screening_films sf ON sf.film_id=f.id "
        "JOIN film_payloads p ON p.id=sf.payload_id WHERE f.tmdb_id=:id "
        "ORDER BY sf.enriched_at_ms DESC LIMIT 20"
    ), {"id": identity}).scalars().all()
    choices = []
    for raw in rows:
        payload = json.loads(raw)
        meta = payload.get("metadata", {})
        choices.append(
            dict(
                title=payload.get("display_title"),
                original_title=meta.get("original_title"),
                year=meta.get("production_year"),
                director=meta.get("director"),
            )
        )
    return max(choices, key=lambda x: sum(bool(v) for v in x.values()), default={})


def film_id(url: str) -> int:
    parsed = urlsplit(url)
    query = parse_qs(parsed.query)
    value = query.get("Id", [""])[0]
    if (parsed.scheme != "https" or parsed.netloc != "www.filmweb.pl"
            or parsed.path != "/film" or parsed.fragment or set(query) != {"Id"}
            or len(query["Id"]) != 1 or not re.fullmatch(r"[1-9][0-9]{0,9}", value)):
        raise ValueError("Unapproved Filmweb film URL")
    return int(value)


def rating(data: Any, identity: int) -> dict[str, Any]:
    if (
        not isinstance(data, dict)
        or type(data.get("id")) is not int
        or data["id"] != identity
    ):
        raise ValueError("Filmweb rating identity mismatch")
    score, votes = validated_score(data.get("rate"), data.get("count"), 10)
    buckets: list[int] = []
    for i in range(1, 11):
        # Filmweb omits zero-valued buckets. Require the total to corroborate
        # these zeros; explicit nulls, negatives and other malformed values fail.
        value = data.get(f"countVote{i}", 0)
        if type(value) is not int or not 0 <= value <= 1_000_000_000:
            raise RatingPayloadError("invalid_histogram_bucket", {"bucket": i})
        buckets.append(value)
    if sum(buckets) != votes:
        raise RatingPayloadError(
            "histogram_total_mismatch",
            {"votes": votes, "histogram_total": sum(buckets)},
        )
    return dict(outcome="success", score=score, votes=votes, reviews=None,
                source_url=f"{ROOT}/film?Id={identity}", histogram=buckets)


def synopsis(data: dict[str, Any]) -> dict[str, Any]:
    raw_plot = data.get("plot")
    plot: dict[str, Any] = raw_plot if isinstance(raw_plot, dict) else {}
    value = plot.get("synopsis") or data.get("plotOrDescriptionSynopsis")
    body = BeautifulSoup(value, "lxml") if isinstance(value, str) else None
    if body:
        for node in body.select("script,style"):
            node.decompose()
    content = " ".join(body.get_text(" ", strip=True).split()) if body else ""
    if len(content) > 4000:
        raise ValueError("Filmweb short synopsis exceeds storage limit")
    author = plot.get("author")
    return {
        "text": content or None,
        "author": author[:200] if isinstance(author, str) else None,
    }


def read(
    client: httpx.Client, path: str, params: dict[str, str] | None = None
) -> tuple[Any, dict[str, Any] | None]:
    with client.stream(
        "GET",
        ROOT + path,
        params=params,
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
    ) as response:
        code = response.status_code
        if code != 200:
            return None, dict(
                outcome="blocked"
                if code in {403, 429}
                else "not_found"
                if code == 404
                else "upstream_error",
                http_status=code,
                retry_after=response.headers.get("Retry-After"),
            )
        raw = bytearray()
        for chunk in response.iter_bytes():
            raw.extend(chunk)
            if len(raw) > MAX_BYTES:
                raise ValueError("Oversized Filmweb response")
        return json.loads(raw), None


def fetch(client: httpx.Client, job: dict[str, Any]) -> dict[str, Any]:
    if job.get("source_url"):
        identity = film_id(job["source_url"])
        if job.get("description_checked_at_ms") is None:
            data, failure = read(client, f"/api/v1/film/{identity}/preview")
            if failure:
                return failure
            if (
                not isinstance(data, dict)
                or type(data.get("id")) is not int
                or data["id"] != identity
            ):
                raise ValueError("Filmweb description identity mismatch")
            return dict(outcome="described", source_url=job["source_url"],
                        filmweb_description=synopsis(data))
        data, failure = read(client, f"/api/v1/film/{identity}/rating")
        if failure:
            return failure
        try:
            return rating(data, identity)
        except RatingPayloadError as error:
            return dict(outcome="invalid_data", failure_scope="film", http_status=200,
                        diagnostics=error.details)
    expected = job["filmweb_expected"]
    year = expected.get("year")
    directors = {
        normalized(n)
        for n in re.split(r"[,;/|]", expected.get("director") or "")
        if normalized(n)
    }
    aliases = {normalized(expected.get(k)) for k in ("title", "original_title")} - {""}
    has_year = type(year) is int and 1880 <= year <= 2200
    original = normalized(expected.get("original_title"))
    if not directors or not aliases or (not has_year and not original):
        return dict(
            outcome="identity_unverified",
            filmweb_state={
                "expected": expected,
                "stage": "unmatched",
                "reason": "missing_identity_metadata",
            },
        )
    state = job.get("filmweb_state") or {}
    # Metadata changes invalidate an unfinished search, never a verified mapping.
    if state.get("expected") != expected:
        state = {"expected": expected, "stage": "search"}
    if state["stage"] == "search":
        query = (
            expected["title"]
            if state.get("alternate_query")
            else expected.get("original_title") or expected["title"]
        )
        data, failure = read(client, "/api/v1/live/search", {"query": query})
        if failure:
            return failure
        hits = data["searchHits"]
        if not isinstance(hits, list):
            raise ValueError("Invalid Filmweb search response")
        ids = list(
            dict.fromkeys(
                h["id"]
                for h in hits
                if h.get("type") == "film"
                and normalized(h.get("matchedTitle")) in aliases
                and type(h.get("id")) is int
                and h["id"] > 0
            )
        )
        # Never choose the first of an unbounded or ambiguous candidate set.
        if (
            not ids
            and not state.get("alternate_query")
            and normalized(expected.get("title")) != normalized(query)
        ):
            state["alternate_query"] = True
            return dict(outcome="resolved", source_url=None, filmweb_state=state)
        if not ids or len(ids) > 4:
            return dict(
                outcome="identity_unverified",
                filmweb_state={
                    **state,
                    "stage": "unmatched",
                    "reason": "no_unique_candidate_set",
                },
            )
        state.update(stage="preview", candidates=ids, cursor=0, verified=[])
    elif state["stage"] == "preview":
        identity = state["candidates"][state["cursor"]]
        data, failure = read(client, f"/api/v1/film/{identity}/preview")
        if failure:
            return failure
        if not isinstance(data, dict) or data.get("id") != identity:
            raise ValueError("Filmweb preview identity mismatch")
        titles = {
            normalized(data.get(k, {}).get("title")) for k in ("title", "originalTitle")
        }
        actual_directors = {
            normalized(d.get("name")) for d in data.get("directors", [])
        }
        title_verified = (
            bool(titles & aliases)
            if has_year
            else original == normalized(data.get("originalTitle", {}).get("title"))
        )
        if (
            (not has_year or data.get("year") == year)
            and title_verified
            and directors & actual_directors
        ):
            state["verified"].append(identity)
            state.setdefault("descriptions", {})[str(identity)] = synopsis(data)
        state.setdefault("checked_candidates", []).append(
            {
                "id": identity,
                "year": data.get("year"),
                "title": data.get("title"),
                "original_title": data.get("originalTitle"),
                "directors": data.get("directors"),
                "matched": identity in state["verified"],
            }
        )
        state["cursor"] += 1
        if state["cursor"] == len(state["candidates"]):
            state["stage"] = "verified" if len(state["verified"]) == 1 else "unmatched"
            if state["stage"] == "verified":
                state["verification_basis"] = (
                    "title_year_director"
                    if has_year
                    else "original_title_director_unique_candidate"
                )
                chosen = state['verified'][0]
                result = dict(
                    outcome="resolved",
                    source_url=f"{ROOT}/film?Id={chosen}",
                    filmweb_state=state,
                )
                if str(chosen) in state.get("descriptions", {}):
                    result["filmweb_description"] = state["descriptions"][str(chosen)]
                return result
            return dict(outcome="identity_unverified", filmweb_state=state)
    else:
        # Bounded re-resolution after the normal unmatched retry interval.
        state = {"expected": expected, "stage": "search"}
    return dict(outcome="resolved", source_url=None, filmweb_state=state)
