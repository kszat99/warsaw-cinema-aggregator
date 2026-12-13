"""Paced metadata collection; cinema traffic never holds a production DB transaction."""

import argparse
import asyncio
import hashlib
import importlib
import json
import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, bindparam, text

from .contracts import utc_datetime
from .database import database_engine, require_schema
from .settings import Settings

# Legacy enrichment modules are reused without widening the server typing boundary.
without_descriptions: Any = importlib.import_module(
    "cinema_agg.film_store"
).without_descriptions
Screening: Any = importlib.import_module("cinema_agg.models").Screening
_posters = importlib.import_module("cinema_agg.posters")
PosterService: Any = _posters.PosterService
enrich_posters: Any = _posters.enrich_posters
film_title: Any = _posters.film_title
title_key: Any = _posters.title_key
ProviderFilmService: Any = importlib.import_module(
    "cinema_agg.provider_enrichment"
).ProviderFilmService
TMDBFilmService: Any = importlib.import_module("cinema_agg.tmdb_films").TMDBFilmService

DAY = 86_400_000


def select_work(
    engine: Engine, now: int, limit: int
) -> tuple[str | None, list[dict[str, Any]]]:
    """Copy one snapshot and release its read lock before parsing or HTTP."""
    with engine.begin() as db:
        require_schema(db)
        snapshot = db.execute(text(
            "SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1"
        )).scalar_one_or_none()
        if snapshot is None:
            return None, []
        rows = [dict(row) for row in db.execute(text(
            "SELECT s.*, f.enriched_at_ms FROM screenings s LEFT JOIN screening_films "
            "f "
            "ON s.snapshot_id=f.snapshot_id AND s.ordinal=f.ordinal "
            "WHERE s.snapshot_id=:snapshot AND s.starts_at_ms>=:now "
            "AND s.starts_at_ms<:last ORDER BY s.starts_at_ms,s.ordinal"
        ), {"snapshot": snapshot, "now": now, "last": now + 14 * DAY}).mappings()]
    # Groups lacking a current publication first; include all screenings of each
    # selected title, preserving conservative year/edition checks in enrichment.
    wanted: set[str] = set()
    for row in rows:
        if row["enriched_at_ms"] is None or now - row["enriched_at_ms"] >= DAY:
            wanted.add(title_key(film_title(row["title_raw"])))
            if len(wanted) >= limit:
                break
    return snapshot, [
        r for r in rows if title_key(film_title(r["title_raw"])) in wanted
    ]


def _link_payload(
    group: dict[str, Any], metadata: dict[str, Any], own: dict[str, Any]
) -> str:
    specific = {**metadata, "field_sources": dict(metadata.get("field_sources", {}))}
    # Film grouping must not transfer a provider's cut/runtime to another venue.
    for field in ("runtime_minutes", "provider_release_date"):
        if (
            field == "runtime_minutes"
            and metadata.get("runtime_scope") == "base_film"
            and not own.get(field)
        ):
            continue
        specific.pop(field, None)
        specific["field_sources"].pop(field, None)
        if own.get(field):
            specific[field] = own[field]
            specific["field_sources"][field] = own.get("field_sources", {}).get(
                field, own["source_url"]
            )
    if own.get("runtime_minutes"):
        specific["runtime_scope"] = own.get("runtime_scope", "cinema_film_page")
    elif not specific.get("runtime_minutes"):
        specific.pop("runtime_scope", None)
    return json.dumps(
        {
            "display_title": group["title"],
            "poster_url": group.get("url"),
            "poster_source": group.get("source"),
            "poster_reason": group.get("reason"),
            "metadata": specific,
            "identity_status": "tmdb_verified"
            if metadata.get("tmdb_id")
            else "provisional",
            "metadata_reason": group.get("metadata_reason"),
            "source_urls": [s["source_url"] for s in group.get("metadata_sources", [])],
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def reuse_catalogue(engine: Engine, groups: list[dict[str, Any]]) -> None:
    """Reuse durable TMDB facts only for a newly confirmed matching ID."""
    by_url: dict[str, list[dict[str, Any]]] = {}
    for group in groups:
        metadata = group.get("film_metadata") or {}
        identity = metadata.get("tmdb_id")
        if type(identity) is int and identity > 0:
            url = f"https://www.themoviedb.org/movie/{identity}"
            by_url.setdefault(url, []).append(metadata)
    if not by_url:
        return
    query = text(
        "SELECT source_url,payload FROM film_sources WHERE source_url IN :urls"
    ).bindparams(bindparam("urls", expanding=True))
    with engine.connect() as db:
        records = db.execute(query, {"urls": list(by_url)}).all()
    for url, raw in records:
        if not raw:
            continue
        try:
            record = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(record, dict) or record.get("source_url") != url:
            continue
        for metadata in by_url[url]:
            if record.get("tmdb_id") != metadata["tmdb_id"]:
                continue
            stable = ("original_title", "director", "cast", "genres", "release_year")
            for field in stable:
                if not metadata.get(field) and record.get(field):
                    metadata[field] = record[field]
                    metadata.setdefault("field_sources", {})[field] = url


def publish(
    engine: Engine,
    snapshot: str,
    selected: list[dict[str, Any]],
    groups: list[dict[str, Any]],
    now: int,
    sources: dict[str, Any] | None = None,
) -> int:
    """Promote provisional identities without overwriting verified conflicts."""
    linked = 0
    sources = sources or {}
    reuse_catalogue(engine, groups)
    for group in groups:
        metadata = without_descriptions(group.get("film_metadata") or {})
        tmdb_id = metadata.get("tmdb_id")
        key = group["film_key"]
        with engine.begin() as db:
            alias = (
                db.execute(
                    text(
                        "SELECT f.id,f.tmdb_id FROM film_aliases a JOIN films f ON "
                        "f.id=a.film_id "
                        "WHERE a.identity_key=:key"
                    ),
                    {"key": key},
                )
                .mappings()
                .first()
            )
            if alias and alias["tmdb_id"] is not None and not tmdb_id:
                # A title alias is not permission to adopt a verified same-title
                # film. Keep unknown provider identities in a separate namespace.
                discriminator = hashlib.sha256(
                    json.dumps(
                        [
                            metadata.get("director"),
                            metadata.get("production_year"),
                            metadata.get("original_title"),
                        ],
                        ensure_ascii=True,
                    ).encode()
                ).hexdigest()[:16]
                key += "|provisional:" + discriminator
                alias = (
                    db.execute(
                        text(
                            "SELECT f.id,f.tmdb_id FROM film_aliases a JOIN films f ON "
                            "f.id=a.film_id "
                            "WHERE a.identity_key=:key AND f.tmdb_id IS NULL"
                        ),
                        {"key": key},
                    )
                    .mappings()
                    .first()
                )
            # Exact-title-only aliases are provisional, not proof of identity.
            if alias and tmdb_id and alias["tmdb_id"] not in (None, tmdb_id):
                key += f"|tmdb:{tmdb_id}"
                alias = None
            verified = (
                db.execute(
                    text("SELECT id FROM films WHERE tmdb_id=:id"), {"id": tmdb_id}
                ).scalar_one_or_none()
                if tmdb_id
                else None
            )
            identity = verified or (alias["id"] if alias else uuid.uuid4().hex)
            db.execute(
                text(
                    "INSERT INTO films VALUES (:id,:tmdb,:now,:now) ON CONFLICT(id) "
                    "DO UPDATE SET tmdb_id=COALESCE(films.tmdb_id,excluded.tmdb_id), "
                    "updated_at_ms=excluded.updated_at_ms"
                ),
                {"id": identity, "tmdb": tmdb_id, "now": now},
            )
            db.execute(
                text(
                    "INSERT INTO film_aliases VALUES (:key,:id) "
                    "ON CONFLICT(identity_key) "
                    "DO UPDATE SET film_id=excluded.film_id"
                ),
                {"key": key, "id": identity},
            )
            for source in group.get("metadata_sources", []):
                db.execute(
                    text(
                        "INSERT INTO film_sources VALUES (:url,:checked,:payload) "
                        "ON CONFLICT(source_url) DO UPDATE SET "
                        "checked_at_ms=excluded.checked_at_ms, "
                        "payload=excluded.payload WHERE "
                        "excluded.checked_at_ms>=film_sources.checked_at_ms"
                    ),
                    {
                        "url": source["source_url"],
                        "checked": int(source.get("checked_at", now / 1000) * 1000),
                        "payload": json.dumps(
                            without_descriptions(source), ensure_ascii=False
                        ),
                    },
                )
        references = group["screening_ordinals"]
        for offset in range(0, len(references), 50):
            payloads: dict[str, str] = {}
            links = []
            for i in references[offset : offset + 50]:
                row = selected[i]
                own = sources.get(f"{row['cinema_id']}|{row['title_raw']}", {})
                payload = _link_payload(group, metadata, own)
                payload_id = hashlib.sha256(payload.encode("utf-8")).hexdigest()
                payloads[payload_id] = payload
                links.append(
                    {
                        "snapshot": snapshot,
                        "ordinal": selected[i]["ordinal"],
                        "film": identity,
                        "now": now,
                        "payload_id": payload_id,
                    }
                )
            with engine.begin() as db:
                db.execute(
                    text(
                        "INSERT INTO film_payloads VALUES (:id,:payload) "
                        "ON CONFLICT(id) "
                        "DO NOTHING"
                    ),
                    [{"id": key, "payload": value} for key, value in payloads.items()],
                )
                db.execute(
                    text(
                        "INSERT INTO screening_films VALUES "
                        "(:snapshot,:ordinal,:film,:now,:payload_id) "
                        "ON CONFLICT(snapshot_id,ordinal) DO UPDATE SET "
                        "film_id=excluded.film_id, "
                        "enriched_at_ms=excluded.enriched_at_ms,payload_id=excluded.payload_id"
                    ),
                    links,
                )
                db.execute(
                    text(
                        "INSERT INTO film_discovery SELECT "
                        ":film,generated_at_ms,generated_at_ms,:starts,"
                        "'retained_screening_evidence' FROM imports WHERE id=:snapshot "
                        "ON CONFLICT(film_id) DO UPDATE SET "
                        "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms),"
                        "last_seen_ms=max(last_seen_ms,excluded.last_seen_ms),"
                        "first_screening_ms=min(first_screening_ms,excluded.first_screening_ms)"
                    ),
                    {
                        "film": identity,
                        "snapshot": snapshot,
                        "starts": min(
                            selected[i]["starts_at_ms"]
                            for i in references[offset : offset + 50]
                        ),
                    },
                )
            linked += len(links)
    return linked


async def run(path: Path, cache: Path, limit: int = 40) -> dict[str, Any]:
    now = int(time.time() * 1000)
    reader = database_engine(path, readonly=True)
    try:
        snapshot, selected = select_work(reader, now, limit)
    finally:
        reader.dispose()
    writer = database_engine(path, readonly=False)
    run_id = uuid.uuid4().hex
    try:
        with writer.begin() as db:
            require_schema(db)
            db.execute(
                text(
                    "UPDATE film_enrichment_runs SET status='interrupted', "
                    "finished_at_ms=:now, error_type='InterruptedRun' WHERE "
                    "status='running'"
                ),
                {"now": now},
            )
            db.execute(text(
                "INSERT INTO film_enrichment_runs "
                "(id,status,snapshot_id,started_at_ms) "
                "VALUES (:id,'running',:snapshot,:now)"
            ), {"id": run_id, "snapshot": snapshot, "now": now})
        print(
            json.dumps(
                {
                    "event": "film_enrichment_started",
                    "run_id": run_id,
                    "selected_screenings": len(selected),
                }
            ),
            flush=True,
        )
        try:
            warnings: list[dict[str, Any]] = []
            groups: list[dict[str, Any]] = []
            linked = 0
            if selected and snapshot:
                cache.mkdir(parents=True, exist_ok=True)
                screenings = [Screening(
                    cinema_id=r["cinema_id"], cinema_name=r["cinema_name"],
                    title_raw=r["title_raw"], title_norm=r["title_norm"],
                    starts_at=utc_datetime(r["starts_at_ms"]),
                    scraped_at=utc_datetime(r["scraped_at_ms"]),
                    duration_min=r["duration_min"], language=r["language"],
                    tags=json.loads(r["tags"]), booking_url=r["booking_url"],
                    poster_url=r["poster_url"],
                ) for r in selected]
                details = ProviderFilmService(cache / "film-details-cache.json")
                sources = await details.enrich(screenings)
                posters = PosterService(
                    os.environ.get("TMDB_API_KEY", "").strip(),
                    cache / "poster-cache.json",
                )
                groups = await enrich_posters(screenings, posters, film_details=sources)
                fallback = TMDBFilmService(cache / "tmdb-film-details-cache.json")
                await fallback.enrich(groups, posters)
                posters.save_cache()
                warnings = [*details.errors, *fallback.errors]
                linked = publish(
                    writer, snapshot, selected, groups, int(time.time() * 1000), sources
                )
            with writer.begin() as db:
                db.execute(text(
                    "UPDATE film_enrichment_runs SET "
                    "status='complete',finished_at_ms=:now, "
                    "screening_count=:count,film_count=:films,warnings_count=:warnings,"
                    " "
                    "warnings_json=:evidence WHERE id=:id"
                ), {"id": run_id, "now": int(time.time() * 1000), "count": linked,
                    "films": len(groups), "warnings": len(warnings),
                    "evidence": json.dumps(warnings[:100], ensure_ascii=False)})
            return {
                "status": "complete",
                "screenings": linked,
                "film_groups": len(groups),
                "warnings": len(warnings),
                "tmdb_configured": bool(os.environ.get("TMDB_API_KEY")),
            }
        except BaseException as error:
            with writer.begin() as db:
                db.execute(
                    text(
                        "UPDATE film_enrichment_runs SET "
                        "status='failed',finished_at_ms=:now, "
                        "error_type=:error WHERE id=:id"
                    ),
                    {
                        "id": run_id,
                        "now": int(time.time() * 1000),
                        "error": type(error).__name__,
                    },
                )
            raise
    finally:
        writer.dispose()


def metadata_health(path: Path, now: int) -> dict[str, Any]:
    engine = database_engine(path, readonly=True)
    try:
        with engine.begin() as db:
            latest = db.execute(text(
                "SELECT * FROM film_enrichment_runs ORDER BY started_at_ms DESC LIMIT 1"
            )).mappings().first()
            if not latest:
                return {"status": "not_started"}
            state = dict(latest)
            previous = db.execute(text(
                "SELECT status,error_type FROM film_enrichment_runs WHERE id!=:id "
                "ORDER BY started_at_ms DESC LIMIT 1"
            ), {"id": state["id"]}).mappings().first()
            if (
                state["status"] == "running"
                and previous
                and previous["status"] != "complete"
            ):
                state["previous_problem"] = previous["status"]
                state["error_type"] = previous["error_type"]
            warnings = json.loads(state.pop("warnings_json", "[]"))
            if any(w.get("error_type") == "KeyUnavailable" for w in warnings):
                state["status"] = "configuration_error"
                state["error_type"] = "TMDBKeyUnavailable"
            age = now - (state["finished_at_ms"] or state["started_at_ms"])
            if state["status"] == "running" and age > 35 * 60_000:
                state["status"] = "stuck"
            elif state["status"] == "complete" and age > 6 * 60 * 60_000:
                state["status"] = "stale"
            state["age_minutes"] = round(age / 60_000, 1)
            return state
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--cache", type=Path)
    parser.add_argument("--limit", type=int, default=40)
    args = parser.parse_args()
    if not 1 <= args.limit <= 200:
        parser.error("limit must be between 1 and 200 title groups")
    path = args.database or Settings.from_environment().database_path
    try:
        result = asyncio.run(
            run(path, args.cache or path.parent / "film-cache", args.limit)
        )
    except Exception as error:
        print(
            json.dumps(
                {"event": "film_enrichment_failed", "error_type": type(error).__name__}
            )
        )
        raise SystemExit(1) from None
    print(
        json.dumps(
            {
                "event": "film_enrichment_finished",
                "timestamp": datetime.now(UTC).isoformat(),
                **result,
            }
        )
    )


if __name__ == "__main__":
    main()
