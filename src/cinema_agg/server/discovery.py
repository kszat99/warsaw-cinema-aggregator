"""Bounded background discovery publication from durable evidence, never requests."""

import argparse
import hashlib
import importlib
import json
import os
import time
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import Engine, text
from sqlalchemy.exc import OperationalError

from .booking_identity import job_identity
from .contracts import utc_datetime
from .database import database_engine, require_schema, sqlite_busy
from .discovery_views import DiscoveryFilm
from .public_projection import confirmed_tmdb_id, film_view
from .screening_history import history_row
from .seat_providers import OFFSETS
from .settings import Settings

DAY = 86_400_000
WARSAW = ZoneInfo("Europe/Warsaw")


def windows(now: int) -> tuple[int, int]:
    today = datetime.fromtimestamp(now / 1000, WARSAW).date()
    midnight = datetime.combine(today, datetime.min.time(), WARSAW)
    return (
        int((midnight - timedelta(days=7)).timestamp() * 1000),
        int(midnight.timestamp() * 1000),
    )


def revision(engine: Engine, now: int) -> tuple[str | None, str]:
    with engine.connect() as db:
        require_schema(db)
        snapshot = db.execute(
            text("SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1")
        ).scalar()
        updated = db.execute(text("SELECT max(updated_at_ms) FROM films")).scalar()
    return snapshot, hashlib.sha256(
        f"{snapshot}|{updated}|{now // 3600_000}".encode()
    ).hexdigest()


def read_batches(
    engine: Engine, query: str, cursor: Any = "", **params: Any
) -> list[dict[str, Any]]:
    """Limit each read transaction to 500 rows even under CPU limits."""
    result: list[dict[str, Any]] = []
    while True:
        with engine.connect() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    text(query), {**params, "cursor": cursor}
                ).mappings()
            ]
        if not rows:
            return result
        cursor = rows[-1]["page_key"]
        for row in rows:
            row.pop("page_key")
        result.extend(rows)


def observation_rows(engine: Engine, start: int, end: int) -> list[dict[str, Any]]:
    # Seek by the existing attempt-time index: rowid-only pagination otherwise
    # scans weeks of old attempts before reaching the requested seven-day window.
    result: list[dict[str, Any]] = []
    cursor_time, cursor_id = start - DAY, 0
    while True:
        with engine.connect() as db:
            rows = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT o.rowid AS "
                        "page_key,j.cinema_id,j.starts_at_ms,j.cinema_event,j.provider,j.offset_minutes,"
                        "o.unavailable,o.attempted_at_ms,o.finished_at_ms FROM "
                        "seat_observations o INDEXED BY ix_observation_attempt "
                        "JOIN seat_jobs j ON o.job_id=j.id WHERE "
                        "(o.attempted_at_ms,o.rowid)>(:cursor_time,:cursor_id) "
                        "AND o.attempted_at_ms<:upper AND j.starts_at_ms>=:start AND "
                        "j.starts_at_ms<:end "
                        "AND j.purpose='scheduled' AND o.outcome='success' AND "
                        "o.capacity>0 AND o.unavailable>=0 "
                        "AND o.available+o.unavailable=o.capacity AND o.finished_at_ms "
                        "IS NOT NULL "
                        "AND o.attempted_at_ms>=j.due_at_ms AND "
                        "o.attempted_at_ms<=j.deadline_ms "
                        "ORDER BY o.attempted_at_ms,o.rowid LIMIT 500"
                    ),
                    dict(
                        cursor_time=cursor_time,
                        cursor_id=cursor_id,
                        upper=end + DAY,
                        start=start,
                        end=end,
                    ),
                ).mappings()
            ]
        if not rows:
            return result
        cursor_time, cursor_id = rows[-1]["attempted_at_ms"], rows[-1]["page_key"]
        result.extend(rows)


def evidence(
    engine: Engine, snapshot: str | None, now: int
) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    """Copy compact records, then parse/deduplicate outside the read transaction."""
    history = read_batches(
        engine,
        "SELECT h.id AS "
        "page_key,h.payload,h.first_seen_ms,h.last_seen_ms,l.film_id,l.payload_id,"
        "l.last_seen_ms AS enriched_at_ms FROM screening_history h LEFT JOIN "
        "history_films l "
        "ON l.rowid=(SELECT rowid FROM history_films WHERE history_id=h.id "
        "ORDER BY last_seen_ms DESC,film_id,payload_id LIMIT 1) "
        "WHERE h.id>:cursor AND h.starts_at_ms>=:cutoff ORDER BY h.id LIMIT 500",
        cutoff=windows(now)[0],
    )
    recent = read_batches(
        engine,
        "SELECT s.rowid AS page_key,s.*,i.generated_at_ms AS "
        "seen,f.film_id,f.payload_id,f.enriched_at_ms "
        "FROM screenings s JOIN imports i ON i.id=s.snapshot_id LEFT JOIN "
        "screening_films f "
        "ON f.snapshot_id=s.snapshot_id AND f.ordinal=s.ordinal "
        "WHERE s.rowid>:cursor ORDER BY s.rowid LIMIT 500",
        0,
    )
    payloads: dict[str, str] = {}
    wanted = sorted({r["payload_id"] for r in [*history, *recent] if r["payload_id"]})
    for offset in range(0, len(wanted), 100):
        params = {
            f"p{i}": value for i, value in enumerate(wanted[offset : offset + 100])
        }
        with engine.connect() as db:
            query = (
                "SELECT id,payload FROM film_payloads WHERE id IN ("
                + ",".join(":" + key for key in params)
                + ")"
            )
            payloads.update({r[0]: r[1] for r in db.execute(text(query), params)})
    records: dict[str, dict[str, Any]] = {}
    for row in history:
        source = json.loads(row["payload"])
        item = {
            **source,
            **{k: row[k] for k in ("film_id", "payload_id", "enriched_at_ms")},
            "first_seen_ms": row["first_seen_ms"],
            "last_seen_ms": row["last_seen_ms"],
            "current_film_id": None,
            "current": False,
        }
        records[history_row(source, 0)["id"]] = item
    for row in recent:
        source = {
            k: v
            for k, v in row.items()
            if k
            not in {
                "snapshot_id",
                "ordinal",
                "seen",
                "film_id",
                "payload_id",
                "enriched_at_ms",
            }
        }
        identity = history_row(source, 0)["id"]
        old = records.get(identity)
        incoming = {
            **source,
            **{k: row[k] for k in ("film_id", "payload_id", "enriched_at_ms")},
            "first_seen_ms": row["seen"],
            "last_seen_ms": row["seen"],
            "current": row["snapshot_id"] == snapshot,
            "current_film_id": (
                row["film_id"] if row["snapshot_id"] == snapshot else None
            ),
        }
        if old:
            if (old["enriched_at_ms"] or 0) > (incoming["enriched_at_ms"] or 0):
                incoming.update(
                    {k: old[k] for k in ("film_id", "payload_id", "enriched_at_ms")}
                )
            incoming.update(
                first_seen_ms=min(old["first_seen_ms"], row["seen"]),
                last_seen_ms=max(old["last_seen_ms"], row["seen"]),
                current=old["current"] or incoming["current"],
            )
            if old["current"] and row["snapshot_id"] != snapshot:
                incoming["current_film_id"] = old["current_film_id"]
        records[identity] = incoming
    metadata: dict[str, dict[str, Any]] = {}
    with engine.connect() as db:
        canonical = {
            r[0]: r[1] for r in db.execute(text("SELECT id,tmdb_id FROM films"))
        }
    for item in records.values():
        if not item["film_id"] or item["payload_id"] not in payloads:
            continue
        if film := film_view({**item, "film_payload": payloads[item["payload_id"]]}):
            if film.tmdb_id and canonical.get(film.id) not in (None, film.tmdb_id):
                continue
            previous = metadata.get(film.id)
            candidate = {
                "view": film,
                "updated": item["enriched_at_ms"] or 0,
                "quality": bool(
                    film.tmdb_id and film.identity_status == "tmdb_verified"
                ),
            }
            if not previous or (candidate["quality"], candidate["updated"]) > (
                previous["quality"],
                previous["updated"],
            ):
                metadata[film.id] = candidate
    return list(records.values()), metadata


def summary(
    identity: str, metadata: dict[str, dict[str, Any]], active: set[str]
) -> DiscoveryFilm:
    film = metadata[identity]["view"]
    return DiscoveryFilm(
        film=film
        if film.runtime_scope != "cinema_film_page"
        else film.model_copy(update={"runtime_minutes": None, "runtime_scope": None}),
        film_id=identity,
        tmdb_id=film.tmdb_id,
        identity_status=film.identity_status,
        title=film.display_title or film.original_title or "Film",
        original_title=film.original_title,
        poster_url=film.poster_url,
        ratings_url=film.ratings_url,
        screenings_url=f"/api/v1/movies?film_id={identity}",
        has_upcoming_screenings=identity in active,
    )


def publish_list(
    engine: Engine,
    kind: str,
    items: list[DiscoveryFilm],
    now: int,
    start: int,
    end: int,
    snapshot: str | None,
    token: str | None = None,
    excluded: int = 0,
) -> None:
    # Validate and serialize before taking the writer lock; API reads just this payload.
    payload = json.dumps(
        [i.model_dump(mode="json") for i in items[:10]], ensure_ascii=True
    )
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE discovery_lists SET generated_at_ms=:now,last_attempt_ms=:now,"
                "window_start_ms=:start,window_end_ms=:end,source_snapshot=:snapshot,"
                "payload=:payload,revision=:revision,error_type=NULL,"
                "excluded_screenings=:excluded WHERE kind=:kind"
            ),
            dict(
                now=now,
                start=start,
                end=end,
                snapshot=snapshot,
                payload=payload,
                revision=token,
                kind=kind,
                excluded=excluded,
            ),
        )


def build_local(
    engine: Engine, now: int, reader: Engine | None = None
) -> dict[str, Any]:
    try:
        return _build_local(engine, now, reader)
    except OperationalError as error:
        if not sqlite_busy(error):
            raise
        # No network requests are made here. Resume on the next timer tick.
        return {"status": "database_busy"}


def _build_local(
    engine: Engine, now: int, reader: Engine | None = None
) -> dict[str, Any]:
    reader = reader or engine
    snapshot, token = revision(reader, now)
    with reader.connect() as db:
        previous = db.execute(
            text(
                "SELECT revision,error_type FROM discovery_lists WHERE kind IN "
                "('popular','arrivals')"
            )
        ).all()
    if len(previous) == 2 and all(
        row[0] == token and row[1] is None for row in previous
    ):
        return {"status": "unchanged"}
    rows, metadata = evidence(reader, snapshot, now)
    confirmed = {
        data["view"].tmdb_id: identity
        for identity, data in metadata.items()
        if data["quality"]
    }
    active = {
        r["current_film_id"]
        for r in rows
        if r["current"]
        and r["starts_at_ms"] >= now
        and r["current_film_id"] in metadata
    }
    for row in rows:
        target = confirmed.get(confirmed_tmdb_id(row))
        old = metadata.get(row["film_id"])
        if target and (not old or not old["quality"]):
            row["film_id"] = target
    facts: dict[str, dict[str, Any]] = {}
    for row in rows:
        identity = row["film_id"]
        if identity not in metadata:
            continue
        current = facts.setdefault(
            identity,
            dict(
                film=identity,
                first=row["first_seen_ms"],
                last=row["last_seen_ms"],
                screening=row["starts_at_ms"],
            ),
        )
        current.update(
            first=min(current["first"], row["first_seen_ms"]),
            last=max(current["last"], row["last_seen_ms"]),
            screening=min(current["screening"], row["starts_at_ms"]),
        )
    values = list(facts.values())
    for offset in range(0, len(values), 100):
        with engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO film_discovery "
                    "VALUES(:film,:first,:last,:screening,"
                    "'retained_screening_evidence') "
                    "ON CONFLICT(film_id) DO UPDATE SET "
                    "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms),"
                    "last_seen_ms=max(last_seen_ms,excluded.last_seen_ms),"
                    "first_screening_ms=min(first_screening_ms,excluded.first_screening_ms)"
                ),
                values[offset : offset + 100],
            )
    start, end = windows(now)
    # One event key regardless of repeated publication/revision/title changes.
    events: dict[tuple[str, int, str], set[str]] = defaultdict(set)
    known_events: set[tuple[str, int, str]] = set()
    for row in rows:
        if start <= row["starts_at_ms"] < end and row["booking_url"]:
            try:
                _, event = job_identity(row["cinema_id"], row["booking_url"])
            except ValueError:
                continue
            key = (row["cinema_id"], row["starts_at_ms"], event)
            known_events.add(key)
            if row["film_id"] in metadata:
                events[key].add(row["film_id"])
    # Conflicting film identities on an event are excluded rather than guessed.
    eligible = {k: next(iter(v)) for k, v in events.items() if len(v) == 1}
    observations = observation_rows(reader, start, end)
    with reader.connect() as db:
        discoveries = [
            dict(r) for r in db.execute(text("SELECT * FROM film_discovery")).mappings()
        ]
    last: dict[tuple[str, int, str], dict[str, Any]] = {}
    for row in observations:
        key = (row["cinema_id"], row["starts_at_ms"], row["cinema_event"])
        if key not in eligible or row["offset_minutes"] not in OFFSETS.get(
            row["provider"], ()
        ):
            continue
        if key not in last or row["attempted_at_ms"] >= last[key]["attempted_at_ms"]:
            last[key] = row
    counts: dict[str, list[dict[str, Any]]] = defaultdict(list)
    known: dict[str, int] = defaultdict(int)
    for key, identity in eligible.items():
        known[identity] += 1
        if key in last:
            counts[identity].append(last[key])
    popular = []
    for identity, samples in counts.items():
        popular.append(
            summary(identity, metadata, active).model_copy(
                update=dict(
                    unavailable_seats=sum(s["unavailable"] for s in samples),
                    measured_screenings=len(samples),
                    known_screenings=known[identity],
                    earliest_sample_at=utc_datetime(
                        min(s["attempted_at_ms"] for s in samples)
                    ),
                    latest_sample_at=utc_datetime(
                        max(s["attempted_at_ms"] for s in samples)
                    ),
                )
            )
        )
    popular.sort(
        key=lambda f: (-(f.unavailable_seats or 0), f.title.casefold(), f.film_id or "")
    )
    arrivals = []
    for row in discoveries:
        if row["film_id"] in active and now - 7 * DAY <= row["first_seen_ms"] <= now:
            arrivals.append(
                summary(row["film_id"], metadata, active).model_copy(
                    update=dict(
                        first_seen_at=utc_datetime(row["first_seen_ms"]),
                        first_seen_provenance=row["provenance"],
                    )
                )
            )
    arrivals.sort(
        key=lambda f: (
            -(f.first_seen_at.timestamp() if f.first_seen_at else 0),
            f.title.casefold(),
        )
    )
    if revision(reader, now) != (snapshot, token):
        return {"status": "deferred_source_changed"}
    publish_list(
        engine,
        "popular",
        popular,
        now,
        start,
        end,
        snapshot,
        token,
        excluded=len(known_events) - len(eligible),
    )
    publish_list(engine, "arrivals", arrivals, now, now - 7 * DAY, now, snapshot, token)
    return dict(
        status="published",
        evidence_rows=len(rows),
        films=len(facts),
        popular=min(10, len(popular)),
        arrivals=min(10, len(arrivals)),
        ambiguous_events=len(events) - len(eligible),
    )


def health(path: Path, now: int) -> dict[str, Any]:
    if not path.with_name("discovery-enabled").exists():
        return {"status": "not_configured"}
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            heartbeat = db.execute(
                text("SELECT heartbeat_ms FROM discovery_worker WHERE id=1")
            ).scalar_one()
            rows = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT kind,generated_at_ms,last_attempt_ms,error_type FROM "
                        "discovery_lists"
                    )
                ).mappings()
            ]
        with engine.connect() as db:
            upcoming_started = db.execute(
                text("SELECT cycle_started_ms FROM discovery_upcoming WHERE id=1")
            ).scalar_one()
        stale = [
            r["kind"]
            for r in rows
            if r["error_type"]
            or (
                r["generated_at_ms"]
                and now - r["generated_at_ms"]
                > (36 if r["kind"] == "upcoming" else 2) * 3600_000
            )
        ]
        if (
            upcoming_started
            and now - upcoming_started > 48 * 3600_000
            and not any(r["generated_at_ms"] for r in rows if r["kind"] == "upcoming")
        ):
            stale.append("upcoming_initial_collection")
        return dict(
            status="attention" if stale or now - heartbeat > 15 * 60_000 else "ok",
            heartbeat_ms=heartbeat,
            problem_lists=stale,
            lists=rows,
        )
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    path = args.database or Settings.from_environment().database_path
    fcntl = importlib.import_module("fcntl")
    with path.with_suffix(".discovery.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        engine = database_engine(path, readonly=False)
        reader = database_engine(path, readonly=True)
        now = int(time.time() * 1000)
        try:
            try:
                result = build_local(engine, now, reader)
            except Exception:
                with engine.begin() as db:
                    db.execute(
                        text(
                            "UPDATE discovery_lists SET "
                            "last_attempt_ms=:now,error_type='build_failed' WHERE kind "
                            "IN ('popular','arrivals')"
                        ),
                        {"now": now},
                    )
                result = {"status": "build_failed"}
            from .discovery_upcoming import step

            with httpx.Client(timeout=12, follow_redirects=False) as client:
                upcoming = step(
                    engine,
                    client,
                    os.environ.get("TMDB_API_KEY", "").strip(),
                    int(time.time() * 1000),
                )
            with engine.begin() as db:
                db.execute(
                    text("UPDATE discovery_worker SET heartbeat_ms=:now WHERE id=1"),
                    {"now": int(time.time() * 1000)},
                )
            print(
                json.dumps(
                    dict(event="discovery_poll", local=result, upcoming=upcoming)
                ),
                flush=True,
            )
        finally:
            engine.dispose()
            reader.dispose()


if __name__ == "__main__":
    main()
