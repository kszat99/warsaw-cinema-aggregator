"""Reviewed, evidence-based film-link reconciliation; never alter seat observations."""

import argparse
import hashlib
import importlib
import json
import time
from pathlib import Path
from typing import Any

from sqlalchemy import Engine, text

from .database import database_engine, require_schema
from .discovery import read_batches
from .settings import Settings

evidence_for: Any = importlib.import_module("cinema_agg.film_identity").evidence_for


def corrected_payload(
    payload: dict[str, Any], reference: dict[str, Any], old_id: int
) -> tuple[str, dict[str, Any]] | None:
    metadata = payload.get("metadata", {})
    if metadata.get("tmdb_id") not in (None, old_id):
        return None
    evidence = evidence_for(reference, metadata)
    if not evidence or not (
        evidence["director_match"] and evidence["original_title_match"]
    ):
        return None
    # Require independent people, not a title-only or year-only reconciliation.
    if len(evidence["matching_actors"]) < 2:
        return None
    sources = dict(metadata.get("field_sources", {}))
    director_source = sources.get("director", metadata.get("source_url", ""))
    cast_source = sources.get("cast", metadata.get("source_url", ""))
    if (
        not director_source
        or not cast_source
        or "themoviedb.org" in director_source
        or "themoviedb.org" in cast_source
    ):
        return None
    updated = dict(metadata)
    for field, url in list(sources.items()):
        if f"/movie/{old_id}" in str(url):
            updated.pop(field, None)
            sources.pop(field)
    new_id = reference["id"]
    source_url = f"https://www.themoviedb.org/movie/{new_id}"
    release = reference.get("release_date") or ""
    updated.update(
        tmdb_id=new_id,
        original_title=reference["original_title"],
        release_date=release or None,
        release_year=int(release[:4]) if release else None,
        identity_evidence={
            **evidence,
            "method": "provider_director_cast_reconciliation_v1",
        },
    )
    for field in ("release_date", "release_year"):
        sources[field] = source_url
    if not updated.get("runtime_minutes"):
        updated.pop("runtime_scope", None)
    updated["field_sources"] = sources
    urls = [u for u in payload.get("source_urls", []) if f"/movie/{old_id}" not in u]
    result = {
        **payload,
        "metadata": updated,
        "identity_status": "tmdb_verified",
        "metadata_reason": None,
        "source_urls": sorted(set([*urls, source_url])),
    }
    # If a poster was explicitly sourced from the rejected candidate, use the
    # corrected identity's poster. Independent provider images remain unchanged.
    if payload.get("poster_source") == "tmdb":
        poster = reference.get("poster_path")
        result["poster_url"] = (
            f"https://image.tmdb.org/t/p/w500{poster}" if poster else None
        )
    return json.dumps(
        result, sort_keys=True, ensure_ascii=False, separators=(",", ":")
    ), evidence


def run(
    reader: Engine,
    writer: Engine,
    reference: dict[str, Any],
    old_id: int,
    now: int,
    *,
    apply: bool = False,
) -> dict[str, Any]:
    target = reference.get("id")
    if type(target) is not int or target <= 0 or target == old_id:
        raise ValueError("Invalid target identity")
    with reader.connect() as db:
        require_schema(db)
        new_film = db.execute(
            text("SELECT id FROM films WHERE tmdb_id=:id"), {"id": target}
        ).scalar_one()
        old_film = db.execute(
            text("SELECT id FROM films WHERE tmdb_id=:id"), {"id": old_id}
        ).scalar_one()
    payloads = read_batches(
        reader,
        "SELECT id AS page_key,id,payload FROM film_payloads WHERE id>:cursor ORDER BY "
        "id LIMIT 500",
    )
    replacements = {}
    for row in payloads:
        correction = corrected_payload(json.loads(row["payload"]), reference, old_id)
        if correction:
            body, evidence = correction
            replacements[row["id"]] = dict(
                payload=body,
                payload_id=hashlib.sha256(body.encode()).hexdigest(),
                evidence=evidence,
                previous_tmdb_id=json.loads(row["payload"])
                .get("metadata", {})
                .get("tmdb_id"),
            )
    scopes = {
        "screening_films": read_batches(
            reader,
            "SELECT rowid AS page_key,* FROM screening_films WHERE rowid>:cursor ORDER "
            "BY rowid LIMIT 500",
            0,
        ),
        "history_films": read_batches(
            reader,
            "SELECT rowid AS page_key,* FROM history_films WHERE rowid>:cursor ORDER "
            "BY rowid LIMIT 500",
            0,
        ),
    }
    counts = {scope: 0 for scope in scopes}
    for scope, rows in scopes.items():
        for row in rows:
            if (
                row["film_id"] not in {old_film, new_film}
                or row["payload_id"] not in replacements
            ):
                continue
            replacement = replacements[row["payload_id"]]
            if row["film_id"] == new_film and replacement["previous_tmdb_id"] != old_id:
                continue  # Provisional history is already correctly attributed.
            key = (
                {k: row[k] for k in ("snapshot_id", "ordinal")}
                if scope == "screening_films"
                else {"history_id": row["history_id"]}
            )
            encoded_key = json.dumps(key, sort_keys=True, separators=(",", ":"))
            if not apply:
                counts[scope] += 1
                continue
            with writer.begin() as db:
                db.execute(
                    text("INSERT OR IGNORE INTO film_payloads VALUES(:id,:payload)"),
                    dict(id=replacement["payload_id"], payload=replacement["payload"]),
                )
                params = {
                    **key,
                    "old": row["film_id"],
                    "old_payload": row["payload_id"],
                    "new": new_film,
                    "new_payload": replacement["payload_id"],
                }
                if scope == "screening_films":
                    changed = db.execute(
                        text(
                            "UPDATE screening_films SET "
                            "film_id=:new,payload_id=:new_payload WHERE "
                            "snapshot_id=:snapshot_id "
                            "AND ordinal=:ordinal AND film_id=:old AND "
                            "payload_id=:old_payload"
                        ),
                        params,
                    ).rowcount
                else:
                    exists = db.execute(
                        text(
                            "SELECT 1 FROM history_films WHERE history_id=:history_id "
                            "AND film_id=:old AND payload_id=:old_payload"
                        ),
                        params,
                    ).scalar()
                    if not exists:
                        continue
                    db.execute(
                        text(
                            "INSERT INTO history_films "
                            "VALUES(:history_id,:new,:new_payload,:first,:last) "
                            "ON CONFLICT(history_id,film_id,payload_id) DO UPDATE SET "
                            "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms),last_seen_ms=max(last_seen_ms,excluded.last_seen_ms)"
                        ),
                        {
                            **params,
                            "first": row["first_seen_ms"],
                            "last": row["last_seen_ms"],
                        },
                    )
                    changed = db.execute(
                        text(
                            "DELETE FROM history_films WHERE history_id=:history_id "
                            "AND film_id=:old AND payload_id=:old_payload"
                        ),
                        params,
                    ).rowcount
                if not changed:
                    continue
                fingerprint = hashlib.sha256(
                    f"{scope}|{encoded_key}|{row['film_id']}|{row['payload_id']}|{new_film}|{replacement['payload_id']}".encode()
                ).hexdigest()
                db.execute(
                    text(
                        "INSERT OR IGNORE INTO film_link_corrections "
                        "VALUES(:id,:scope,:key,:old,:old_payload,:new,:new_payload,:now,:evidence)"
                    ),
                    {
                        **params,
                        "id": fingerprint,
                        "scope": scope,
                        "key": encoded_key,
                        "now": now,
                        "evidence": json.dumps(replacement["evidence"], sort_keys=True),
                    },
                )
                counts[scope] += 1
    if apply and any(counts.values()):
        with writer.begin() as db:
            db.execute(
                text("UPDATE films SET updated_at_ms=:now WHERE id IN (:old,:new)"),
                dict(now=now, old=old_film, new=new_film),
            )
            db.execute(
                text(
                    "UPDATE discovery_lists SET revision=NULL WHERE kind IN "
                    "('popular','arrivals')"
                )
            )
            # Preserve earliest observed discovery when correcting an identity;
            # do not make an already known film look newly discovered today.
            db.execute(
                text(
                    "INSERT INTO film_discovery SELECT "
                    ":new,min(first_seen),max(last_seen),min(starts),"
                    "'retained_screening_evidence' FROM ("
                    "SELECT h.first_seen_ms AS first_seen,h.last_seen_ms AS "
                    "last_seen,h.starts_at_ms AS starts "
                    "FROM history_films f JOIN screening_history h ON "
                    "h.id=f.history_id WHERE f.film_id=:new "
                    "UNION ALL SELECT "
                    "i.generated_at_ms,i.generated_at_ms,s.starts_at_ms FROM "
                    "screening_films f "
                    "JOIN screenings s ON s.snapshot_id=f.snapshot_id AND "
                    "s.ordinal=f.ordinal "
                    "JOIN imports i ON i.id=s.snapshot_id WHERE f.film_id=:new) HAVING "
                    "count(*)>0 "
                    "ON CONFLICT(film_id) DO UPDATE SET "
                    "first_seen_ms=min(first_seen_ms,excluded.first_seen_ms),"
                    "last_seen_ms=max(last_seen_ms,excluded.last_seen_ms),first_screening_ms=min(first_screening_ms,excluded.first_screening_ms)"
                ),
                dict(old=old_film, new=new_film),
            )
    return dict(
        status="applied" if apply else "dry_run",
        old_tmdb_id=old_id,
        new_tmdb_id=target,
        matched_payloads=len(replacements),
        **counts,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument("--reference", type=Path, required=True)
    parser.add_argument("--from-tmdb-id", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    path = args.database or Settings.from_environment().database_path
    if args.apply:
        from .pilot_health import backup_health

        if (
            backup_health(path.parent / "backups", int(time.time() * 1000))["status"]
            != "ok"
        ):
            raise RuntimeError("A recent verified local backup is required")
    reader, writer = (
        database_engine(path, readonly=True),
        database_engine(path, readonly=False),
    )
    try:
        print(
            json.dumps(
                run(
                    reader,
                    writer,
                    json.loads(args.reference.read_text(encoding="utf8")),
                    args.from_tmdb_id,
                    int(time.time() * 1000),
                    apply=args.apply,
                )
            ),
            flush=True,
        )
    finally:
        reader.dispose()
        writer.dispose()


if __name__ == "__main__":
    main()
