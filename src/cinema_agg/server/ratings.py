"""Durable latest ratings: first lookup on identity discovery, then paced nights."""

import argparse
import hashlib
import importlib
import json
import os
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import Engine, text

from .database import database_engine, require_schema
from .rating_sources import fetch
from .settings import Settings

MINUTE = 60_000
DAY = 1440 * MINUTE
WARSAW = ZoneInfo("Europe/Warsaw")
SOURCES = ("tmdb", "letterboxd", "filmweb")


def next_night(identity: int, source: str, now: int) -> int:
    today = datetime.fromtimestamp(now / 1000, WARSAW).date()
    slot = (
        int(hashlib.sha256(f"{source}:{identity}".encode()).hexdigest()[:8], 16) % 360
    )
    # Local-midnight-to06:00 window, spread independently per source and film.
    start = datetime.combine(today + timedelta(days=1), datetime.min.time(), WARSAW)
    return int((start + timedelta(minutes=slot)).timestamp() * 1000)


def plan(engine: Engine, now: int) -> int:
    with engine.connect() as db:
        require_schema(db)
        snapshot = db.execute(
            text("SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1")
        ).scalar()
        revision = str(
            (
                snapshot,
                db.execute(text("SELECT max(updated_at_ms) FROM films")).scalar(),
            )
        )
        previous = db.execute(
            text("SELECT plan_revision FROM rating_worker_state WHERE id=1")
        ).scalar()
        if previous == revision:
            return 0
        # Reuse only metadata attached to the exact same screening revision.
        # A fresh publication need not have its own enrichment links yet.
        active = [
            dict(r)
            for r in db.execute(
                text(
                    "WITH ranked AS (SELECT f.tmdb_id,c.starts_at_ms,"
                    "row_number() OVER (PARTITION BY c.ordinal "
                    "ORDER BY sf.enriched_at_ms DESC,"
                    "sf.snapshot_id DESC) AS rank FROM screenings c "
                    "JOIN screenings old ON old.cinema_id=c.cinema_id "
                    "AND old.starts_at_ms=c.starts_at_ms "
                    "AND old.booking_url=c.booking_url "
                    "AND old.title_raw=c.title_raw "
                    "JOIN screening_films sf ON sf.snapshot_id=old.snapshot_id "
                    "AND sf.ordinal=old.ordinal "
                    "JOIN films f ON f.id=sf.film_id WHERE c.snapshot_id=:snapshot "
                    "AND c.starts_at_ms>=:now AND c.starts_at_ms<:end "
                    "AND f.tmdb_id IS NOT NULL "
                    ") SELECT tmdb_id,max(starts_at_ms) AS until_ms "
                    "FROM ranked WHERE rank=1 GROUP BY tmdb_id"
                ),
                {"snapshot": snapshot, "now": now, "end": now + 14 * DAY},
            ).mappings()
        ]
    with engine.begin() as db:
        # Publication and metadata enrichment can finish at different times.
        # Keep eligibility until the last known screening instead of resetting
        # it when a new publication temporarily lacks film links.
        for row in active:
            for source in SOURCES:
                db.execute(
                    text(
                        "INSERT INTO film_ratings(tmdb_id,source,first_seen_ms,"
                        "active_until_ms,next_attempt_ms) "
                        "VALUES(:id,:source,:now,:until,:now) "
                        "ON CONFLICT(tmdb_id,source) "
                        "DO UPDATE SET "
                        "active_until_ms=max(film_ratings.active_until_ms,"
                        "excluded.active_until_ms)"
                    ),
                    {
                        "id": row["tmdb_id"],
                        "source": source,
                        "now": now,
                        "until": row["until_ms"],
                    },
                )
        db.execute(
            text("UPDATE rating_worker_state SET plan_revision=:r WHERE id=1"),
            {"r": revision},
        )
    return len(active)


def claim(engine: Engine, source: str, now: int) -> dict[str, Any] | None:
    hour = datetime.fromtimestamp(now / 1000, WARSAW).hour
    with engine.begin() as db:
        provider = (
            db.execute(
                text("SELECT * FROM rating_provider_state WHERE source=:s"),
                {"s": source},
            )
            .mappings()
            .one()
        )
        if (
            provider["cooldown_until_ms"] > now
            or provider["last_request_ms"] > now - MINUTE
        ):
            return None
        row = (
            db.execute(
                text(
                    "SELECT * FROM film_ratings WHERE source=:s "
                    "AND active_until_ms>=:now "
                    "AND next_attempt_ms<=:now AND (checked_at_ms IS NULL OR :night=1 "
                    "OR checked_at_ms<:stale OR (:s='filmweb' AND "
                    "description_checked_at_ms IS NULL)) "
                    "ORDER BY CASE WHEN checked_at_ms<:stale THEN 0 "
                    "WHEN outcome='resolved' OR (:s='filmweb' AND source_url IS NOT "
                    "NULL AND description_checked_at_ms IS NULL) THEN 1 "
                    "WHEN checked_at_ms IS NULL THEN 2 ELSE 3 END,"
                    "next_attempt_ms,first_seen_ms,tmdb_id LIMIT 1"
                ),
                {
                    "s": source,
                    "now": now,
                    "night": int(hour < 6),
                    "stale": now - 2 * DAY,
                },
            )
            .mappings()
            .first()
        )
        if not row:
            return None
        # Persist a lease and the shared site budget before releasing the write lock.
        db.execute(
            text(
                "UPDATE rating_provider_state SET last_request_ms=:now WHERE source=:s"
            ),
            {"now": now, "s": source},
        )
        db.execute(
            text(
                "UPDATE film_ratings SET last_attempt_ms=:now,next_attempt_ms=:lease "
                "WHERE source=:s AND tmdb_id=:id"
            ),
            {"now": now, "lease": now + 15 * MINUTE, "s": source, "id": row["tmdb_id"]},
        )
        job = dict(row)
        if source == "filmweb":
            from .filmweb_ratings import context

            job["filmweb_expected"] = context(db, job["tmdb_id"])
            state = db.execute(
                text("SELECT state_json FROM filmweb_matches WHERE tmdb_id=:id"),
                {"id": job["tmdb_id"]},
            ).scalar()
            job["filmweb_state"] = json.loads(state) if state else None
        return job


def retry_after(value: Any, now: int) -> int:
    if not isinstance(value, str):
        return 0
    if value.isdigit():
        return now + min(int(value), 30 * 86400) * 1000
    try:
        return int(parsedate_to_datetime(value).timestamp() * 1000)
    except (ValueError, TypeError, OverflowError):
        return 0


def finish(
    engine: Engine, job: dict[str, Any], result: dict[str, Any], now: int
) -> None:
    outcome = result["outcome"]
    failures = job["failures"] + 1
    if outcome == "resolved" and failures > 3 and job["source"] != "filmweb":
        outcome = "invalid_data"  # Persistent redirect loop: no minute-by-minute retry.
    next_due = (
        now + (60 if outcome == "resolved" else 3600 if failures < 3 else 86400) * 1000
    )
    if outcome == "success":
        failures, next_due = 0, next_night(job["tmdb_id"], job["source"], now)
    elif outcome == "described":
        failures = 0
        next_due = (
            next_night(job["tmdb_id"], job["source"], now)
            if job.get("checked_at_ms")
            else now + MINUTE
        )
    elif outcome == "not_published":
        failures, next_due = 0, next_night(job["tmdb_id"], job["source"], now)
    elif outcome == "not_found":
        next_due = now + 7 * DAY
    elif outcome == "identity_unverified":
        failures, next_due = 0, now + 7 * DAY
    elif outcome == "resolved" and job["source"] == "filmweb":
        failures = 0  # Each persisted candidate step advances a bounded search.
    elif outcome in {"blocked", "configuration_error"}:
        next_due = max(now + DAY, retry_after(result.get("retry_after"), now))
    with engine.begin() as db:
        if job["source"] == "filmweb" and "filmweb_description" in result:
            from .filmweb_ratings import film_id

            description = result["filmweb_description"]
            db.execute(
                text(
                    "INSERT INTO film_descriptions VALUES "
                    "(:id,:fw,:text,'pl',:url,:author,:now) "
                    "ON CONFLICT(tmdb_id) DO UPDATE SET filmweb_id=excluded.filmweb_id,"
                    "text=excluded.text,source_url=excluded.source_url,author=excluded.author,"
                    "checked_at_ms=excluded.checked_at_ms"
                ),
                {
                    "id": job["tmdb_id"],
                    "fw": film_id(result["source_url"]),
                    "text": description["text"],
                    "url": result["source_url"],
                    "author": description["author"],
                    "now": now,
                },
            )
            db.execute(
                text(
                    "UPDATE film_ratings SET description_checked_at_ms=:now WHERE "
                    "tmdb_id=:id AND source='filmweb'"
                ),
                {"now": now, "id": job["tmdb_id"]},
            )
        # Failed updates never overwrite the last valid score, counts or checked time.
        if outcome == "success":
            db.execute(
                text(
                    "UPDATE film_ratings SET score=:score,votes=:votes,"
                    "reviews=:reviews,"
                    "checked_at_ms=:now,source_url=:url,histogram_json=:histogram "
                    "WHERE tmdb_id=:id AND source=:s"
                ),
                {
                    "score": result["score"],
                    "votes": result["votes"],
                    "reviews": result["reviews"],
                    "now": now,
                    "url": result["source_url"],
                    "histogram": json.dumps(result["histogram"])
                    if "histogram" in result
                    else None,
                    "id": job["tmdb_id"],
                    "s": job["source"],
                },
            )
        elif outcome == "resolved":
            db.execute(
                text(
                    "UPDATE film_ratings SET source_url=:url "
                    "WHERE tmdb_id=:id AND source=:s"
                ),
                {"url": result["source_url"], "id": job["tmdb_id"], "s": job["source"]},
            )
        if "filmweb_state" in result:
            db.execute(
                text(
                    "INSERT INTO filmweb_matches VALUES (:id,:state) ON "
                    "CONFLICT(tmdb_id) "
                    "DO UPDATE SET state_json=excluded.state_json"
                ),
                {
                    "id": job["tmdb_id"],
                    "state": json.dumps(result["filmweb_state"], ensure_ascii=False),
                },
            )
        if outcome in {"blocked", "configuration_error"}:
            db.execute(
                text(
                    "UPDATE rating_provider_state SET cooldown_until_ms=:next "
                    "WHERE source=:s"
                ),
                {"next": next_due, "s": job["source"]},
            )
        transient = outcome in {
            "timeout",
            "network_error",
            "upstream_error",
            "invalid_data",
        }
        # A film-specific histogram inconsistency must not pause unrelated films.
        # Transport errors, access blocks and malformed responses remain global.
        isolated = outcome == "invalid_data" and result.get("failure_scope") == "film"
        provider_failures = (
            db.execute(
                text("SELECT failures FROM rating_provider_state WHERE source=:s"),
                {"s": job["source"]},
            ).scalar_one()
            + 1
            if transient and not isolated
            else 0
        )
        db.execute(
            text("UPDATE rating_provider_state SET failures=:n WHERE source=:s"),
            {"n": provider_failures, "s": job["source"]},
        )
        if provider_failures >= 3:
            pause = min(
                6 * 60 * MINUTE, 15 * MINUTE * 2 ** min(provider_failures - 3, 5)
            )
            db.execute(
                text(
                    "UPDATE rating_provider_state SET cooldown_until_ms=:until "
                    "WHERE source=:s"
                ),
                {"until": now + pause, "s": job["source"]},
            )
        db.execute(
            text(
                "UPDATE film_ratings SET outcome=:outcome,failures=:failures,"
                "next_attempt_ms=:next "
                "WHERE tmdb_id=:id AND source=:s"
            ),
            {
                # Description freshness never masquerades as a new rating sample.
                "outcome": (job["outcome"] if job.get("checked_at_ms") else "resolved")
                if outcome == "described"
                else outcome,
                "failures": failures,
                "next": next_due,
                "id": job["tmdb_id"],
                "s": job["source"],
            },
        )


def tick(path: Path, client: httpx.Client, key: str) -> dict[str, Any]:
    engine = database_engine(path, readonly=False)
    now = int(datetime.now(UTC).timestamp() * 1000)
    try:
        active = plan(engine, now)
        outcomes = {}
        for source in SOURCES:
            current = int(datetime.now(UTC).timestamp() * 1000)
            job = claim(engine, source, current)
            if not job:
                continue
            try:
                if source == "filmweb":
                    from .filmweb_ratings import fetch as filmweb_fetch

                    result = filmweb_fetch(client, job)
                else:
                    result = fetch(
                        client, source, job["tmdb_id"], job["source_url"], key
                    )
            except httpx.HTTPError as error:
                from .seat_providers import transport_details

                result = {
                    "outcome": "timeout"
                    if isinstance(error, httpx.TimeoutException)
                    else "network_error",
                    "diagnostics": transport_details(error),
                }
            except (ValueError, TypeError, KeyError):
                result = {"outcome": "invalid_data"}
            finish(engine, job, result, int(datetime.now(UTC).timestamp() * 1000))
            if result["outcome"] in {
                "invalid_data",
                "timeout",
                "network_error",
                "upstream_error",
                "blocked",
            }:
                print(
                    json.dumps(
                        {
                            "event": "rating_poll_failure",
                            "source": source,
                            "tmdb_id": job["tmdb_id"],
                            "source_url": job.get("source_url"),
                            "outcome": result["outcome"],
                            "failure_scope": result.get("failure_scope", "provider"),
                            "http_status": result.get("http_status"),
                            "diagnostics": result.get("diagnostics"),
                        }
                    ),
                    flush=True,
                )
            outcomes[source] = result["outcome"]
        with engine.begin() as db:
            db.execute(
                text("UPDATE rating_worker_state SET heartbeat_ms=:now WHERE id=1"),
                {"now": int(datetime.now(UTC).timestamp() * 1000)},
            )
        return {
            "event": "rating_poll",
            "planned_active_films": active,
            "outcomes": outcomes,
        }
    finally:
        engine.dispose()


def health(path: Path, now: int) -> dict[str, Any]:
    if not path.with_name("ratings-enabled").exists():
        return {"status": "not_configured"}
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            heartbeat = db.execute(
                text("SELECT heartbeat_ms FROM rating_worker_state WHERE id=1")
            ).scalar_one()
            rows = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT source,count(*) AS active,"
                        "sum(checked_at_ms IS NOT NULL) AS collected,"
                        "coalesce(sum((checked_at_ms<:stale OR "
                        "(checked_at_ms IS NULL AND first_seen_ms<:stale)) "
                        "AND outcome NOT IN "
                        "('not_found','not_published','identity_unverified')),0) AS "
                        "stale,"
                        "sum(outcome='identity_unverified') AS unmatched,"
                        "sum(source='filmweb' AND description_checked_at_ms IS NOT "
                        "NULL) AS descriptions_checked,"
                        "sum(outcome='configuration_error') AS configuration_errors "
                        "FROM film_ratings WHERE active_until_ms>=:now GROUP BY source"
                    ),
                    {"now": now, "stale": now - 2 * DAY},
                ).mappings()
            ]
            providers = [
                dict(r)
                for r in db.execute(
                    text("SELECT * FROM rating_provider_state")
                ).mappings()
            ]
            stale_records = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT source,tmdb_id,source_url,outcome,next_attempt_ms FROM "
                        "film_ratings "
                        "WHERE active_until_ms>=:now AND "
                        "coalesce(checked_at_ms,first_seen_ms)<:stale "
                        "AND outcome NOT IN "
                        "('not_found','not_published','identity_unverified') "
                        "ORDER BY coalesce(checked_at_ms,first_seen_ms) LIMIT 5"
                    ),
                    {"now": now, "stale": now - 2 * DAY},
                ).mappings()
            ]
        attention = (
            not heartbeat
            or now - heartbeat > 15 * MINUTE
            or any(r["stale"] or r["configuration_errors"] for r in rows)
            or any(r["cooldown_until_ms"] > now for r in providers)
        )
        return {
            "status": "attention" if attention else "ok",
            "heartbeat_ms": heartbeat,
            "sources": rows,
            "providers": providers,
            "stale_records": stale_records,
        }
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    path = args.database or Settings.from_environment().database_path
    fcntl = importlib.import_module("fcntl")
    with path.with_suffix(".ratings.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"event": "rating_poll_already_running"}))
            return
        with httpx.Client(timeout=12, follow_redirects=False) as client:
            print(
                json.dumps(
                    tick(path, client, os.environ.get("TMDB_API_KEY", "").strip())
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
