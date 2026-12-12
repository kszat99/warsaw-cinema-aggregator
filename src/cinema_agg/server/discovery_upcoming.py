"""One persisted, paced TMDB discovery request per poll; staged publication."""

import json
import math
from datetime import datetime, timedelta
from typing import Any, cast

import httpx
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from .contracts import utc_datetime
from .database import sqlite_busy
from .discovery import WARSAW, publish_list
from .discovery_views import DiscoveryFilm
from .rating_sources import MAX_BYTES, USER_AGENT
from .ratings import retry_after


def candidates(data: Any) -> list[dict[str, Any]]:
    if not isinstance(data, dict) or not isinstance(data.get("results"), list):
        raise ValueError("Malformed discovery response")
    result = []
    for row in data["results"][:20]:
        if not isinstance(row, dict):
            raise ValueError("Malformed film")
        identity, title, popularity = (
            row.get("id"),
            row.get("title"),
            row.get("popularity"),
        )
        if type(popularity) not in {int, float}:
            raise ValueError("Invalid popularity")
        popularity = cast(float, popularity)
        if (
            type(identity) is not int
            or not 0 < identity < 2**31
            or not isinstance(title, str)
            or not title.strip()
            or type(popularity) not in {int, float}
            or not math.isfinite(popularity)
            or popularity < 0
        ):
            raise ValueError("Invalid discovery film")
        poster = row.get("poster_path")
        if poster and (
            not isinstance(poster, str)
            or not poster.startswith("/")
            or not all(c.isalnum() or c in "/._-" for c in poster)
        ):
            raise ValueError("Invalid poster path")
        original = row.get("original_title")
        result.append(
            dict(
                tmdb_id=identity,
                title=title[:1000],
                original_title=original[:1000] if isinstance(original, str) else None,
                popularity=float(popularity),
                poster_url=f"https://image.tmdb.org/t/p/w500{poster}"
                if poster
                else None,
            )
        )
    return result


def release_events(data: Any, identity: int) -> list[dict[str, Any]]:
    if (
        not isinstance(data, dict)
        or data.get("id") != identity
        or not isinstance(data.get("results"), list)
    ):
        raise ValueError("Release identity mismatch")
    events = []
    for group in data["results"]:
        if not isinstance(group, dict) or not isinstance(
            group.get("release_dates"), list
        ):
            raise ValueError("Malformed release group")
        country = group.get("iso_3166_1")
        if not isinstance(country, str) or len(country) != 2 or not country.isalpha():
            raise ValueError("Malformed release country")
        for row in group.get("release_dates", []):
            if not isinstance(row, dict):
                raise ValueError("Malformed release event")
            if row.get("type") not in {2, 3}:
                continue
            if not isinstance(row.get("release_date"), str):
                raise ValueError("Malformed release date")
            day = (
                datetime.fromisoformat(row["release_date"].replace("Z", "+00:00"))
                .date()
                .isoformat()
            )
            events.append(
                dict(
                    tmdb_id=identity,
                    country=country.upper(),
                    release_date=day,
                    release_type=row["type"],
                )
            )
    return events


def choose(
    film: dict[str, Any], events: list[dict[str, Any]], now: int
) -> DiscoveryFilm | None:
    today = datetime.fromtimestamp(now / 1000, WARSAW).date()
    polish = min(
        (
            e["release_date"]
            for e in events
            if e["country"] == "PL" and e["release_type"] == 3
        ),
        default=None,
    )
    international = min((e["release_date"] for e in events), default=None)
    effective = polish or international
    if (
        not effective
        or not today.isoformat() < effective <= (today + timedelta(days=90)).isoformat()
    ):
        return None
    return DiscoveryFilm(
        tmdb_id=film["tmdb_id"],
        identity_status="tmdb_verified",
        title=film["title"],
        original_title=film["original_title"],
        poster_url=film["poster_url"],
        polish_release_date=polish,
        international_release_date=international,
        display_release_date=effective,
        release_scope="poland" if polish else "international",
        release_checked_at=utc_datetime(now),
        source_url=f"https://www.themoviedb.org/movie/{film['tmdb_id']}",
    )


def reserve(engine: Engine, now: int) -> dict[str, Any] | None:
    with engine.begin() as db:
        state = dict(
            db.execute(text("SELECT * FROM discovery_upcoming WHERE id=1"))
            .mappings()
            .one()
        )
        provider = (
            db.execute(text("SELECT * FROM rating_provider_state WHERE source='tmdb'"))
            .mappings()
            .one()
        )
        if (
            state["next_due_ms"] > now
            or provider["last_request_ms"] > now - 60_000
            or provider["cooldown_until_ms"] > now
        ):
            return None
        db.execute(
            text(
                "UPDATE rating_provider_state SET last_request_ms=:now WHERE "
                "source='tmdb'"
            ),
            {"now": now},
        )
        db.execute(
            text("UPDATE discovery_upcoming SET next_due_ms=:lease WHERE id=1"),
            {"lease": now + 5 * 60_000},
        )
        db.execute(
            text(
                "UPDATE discovery_lists SET last_attempt_ms=:now WHERE kind='upcoming'"
            ),
            {"now": now},
        )
        return state


def request(
    client: httpx.Client, path: str, params: dict[str, Any], key: str
) -> tuple[Any, int, str | None]:
    if not key:
        return None, 401, None
    with client.stream(
        "GET",
        "https://api.themoviedb.org/3/" + path,
        params={"api_key": key, **params},
        headers={"User-Agent": USER_AGENT},
        follow_redirects=False,
    ) as response:
        if response.status_code != 200:
            return None, response.status_code, response.headers.get("Retry-After")
        content = bytearray()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content) > MAX_BYTES:
                raise ValueError("Oversized discovery response")
        return json.loads(content), 200, None


def step(engine: Engine, client: httpx.Client, key: str, now: int) -> str:
    try:
        return _step(engine, client, key, now)
    except OperationalError as error:
        if not sqlite_busy(error):
            raise
        # Never replay a network request or a partly completed stage immediately.
        # The next timer tick re-reads state and respects the persisted lease.
        return "database_busy"


def _step(engine: Engine, client: httpx.Client, key: str, now: int) -> str:
    state = reserve(engine, now)
    if state is None:
        return "waiting"
    stage = state["stage"]
    today = datetime.fromtimestamp(now / 1000, WARSAW).date()
    lower, upper = (
        (today + timedelta(days=1)).isoformat(),
        (today + timedelta(days=90)).isoformat(),
    )
    pool = json.loads(state["candidates"])
    collected = json.loads(state["collected"])
    path = "discover/movie"
    params: dict[str, Any] = dict(
        language="pl-PL",
        sort_by="popularity.desc",
        include_adult="false",
        include_video="false",
        with_release_type="2|3",
    )
    if stage == "poland":
        params.update(
            region="PL", **{"release_date.gte": lower, "release_date.lte": upper}
        )
    elif stage == "international":
        params.update(
            {"primary_release_date.gte": lower, "primary_release_date.lte": upper}
        )
    else:
        path, params = f"movie/{pool[state['position']]['tmdb_id']}/release_dates", {}
    try:
        data, code, retry = request(client, path, params, key)
        if code != 200:
            raise ValueError("Upstream status")
        if stage in {"poland", "international"}:
            added = candidates(data)
            combined = {f["tmdb_id"]: f for f in [*pool, *added]}
            pool = sorted(
                combined.values(), key=lambda f: (-f["popularity"], f["tmdb_id"])
            )
            next_stage = "international" if stage == "poland" else "details"
            position = 0
        else:
            film = pool[state["position"]]
            events = release_events(data, film["tmdb_id"])
            with engine.begin() as db:
                db.execute(
                    text("DELETE FROM film_release_events WHERE tmdb_id=:id"),
                    {"id": film["tmdb_id"]},
                )
                if events:
                    db.execute(
                        text(
                            "INSERT OR IGNORE INTO film_release_events "
                            "VALUES(:tmdb_id,:country,:release_date,:release_type,:now)"
                        ),
                        [{**event, "now": now} for event in events],
                    )
            if chosen := choose(film, events, now):
                with engine.connect() as db:
                    linked = db.execute(
                        text("SELECT id FROM films WHERE tmdb_id=:id"),
                        {"id": film["tmdb_id"]},
                    ).scalar()
                    active = (
                        db.execute(
                            text(
                                "SELECT 1 FROM screenings s JOIN screening_films f ON "
                                "f.snapshot_id=s.snapshot_id "
                                "AND f.ordinal=s.ordinal WHERE f.film_id=:film AND "
                                "s.starts_at_ms>=:now "
                                "AND s.snapshot_id=(SELECT id FROM imports ORDER BY "
                                "generated_at_ms DESC LIMIT 1) LIMIT 1"
                            ),
                            dict(film=linked, now=now),
                        ).scalar()
                        if linked
                        else None
                    )
                chosen = chosen.model_copy(
                    update=dict(
                        film_id=linked,
                        has_upcoming_screenings=bool(active),
                        screenings_url=f"/api/v1/movies?film_id={linked}"
                        if linked
                        else None,
                        ratings_url=f"/api/v1/films/{film['tmdb_id']}/ratings"
                        if linked
                        else None,
                    )
                )
                collected.append(chosen.model_dump(mode="json"))
            position, next_stage = state["position"] + 1, "details"
        complete = next_stage == "details" and (
            position >= len(pool) or len(collected) >= 10
        )
        next_due = now
        if complete:
            start = datetime.combine(
                today + timedelta(days=1), datetime.min.time(), WARSAW
            )
            end = datetime.combine(
                today + timedelta(days=91), datetime.min.time(), WARSAW
            )
            publish_list(
                engine,
                "upcoming",
                [DiscoveryFilm.model_validate(f) for f in collected],
                now,
                int(start.timestamp() * 1000),
                int(end.timestamp() * 1000),
                None,
            )
            next_due = int((start + timedelta(hours=2)).timestamp() * 1000)
            pool, collected, position, next_stage = [], [], 0, "poland"
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE discovery_upcoming SET "
                    "stage=:stage,next_due_ms=:due,candidates=:pool,"
                    "collected=:collected,position=:position,attempts=0,"
                    "cycle_started_ms=:started WHERE id=1"
                ),
                dict(
                    stage=next_stage,
                    due=next_due,
                    pool=json.dumps(pool),
                    collected=json.dumps(collected),
                    position=position,
                    started=now if stage == "poland" else state["cycle_started_ms"],
                ),
            )
            db.execute(
                text("UPDATE rating_provider_state SET failures=0 WHERE source='tmdb'")
            )
        return "published" if complete else next_stage
    except (httpx.HTTPError, ValueError, TypeError, KeyError):
        # Status is separate from exception text; request URLs/credentials never reach
        # logs.
        code = locals().get("code", 0)
        error = (
            f"tmdb_http_{code}"
            if code and code != 200
            else "tmdb_response_invalid"
            if code == 200
            else "tmdb_network_error"
        )
        exhausted = state["attempts"] >= 2
        pause = (
            max(now + DAY, retry_after(locals().get("retry"), now))
            if code in {401, 403, 429} or exhausted
            else now + 3600_000
        )
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE discovery_lists SET error_type=:error WHERE kind='upcoming'"
                ),
                {"error": error},
            )
            db.execute(
                text(
                    "UPDATE discovery_upcoming SET "
                    "next_due_ms=:due,attempts=attempts+1 WHERE id=1"
                ),
                {"due": pause},
            )
            if exhausted:
                db.execute(
                    text(
                        "UPDATE discovery_upcoming SET "
                        "stage='poland',candidates='[]',collected='[]',position=0,"
                        "attempts=0 WHERE id=1"
                    )
                )
            if code in {401, 403, 429}:
                db.execute(
                    text(
                        "UPDATE rating_provider_state SET cooldown_until_ms=:due WHERE "
                        "source='tmdb'"
                    ),
                    {"due": pause},
                )
        return "upstream_error"


DAY = 86_400_000
