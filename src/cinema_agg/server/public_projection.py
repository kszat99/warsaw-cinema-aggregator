"""Read-only, indexed projections of stored films and exact screening revisions."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any, Literal
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import Connection, text

from .booking_identity import job_identity
from .contracts import utc_datetime
from .elektronik_probe import SALES_ENDED_MESSAGE
from .film_metadata import facets
from .multikino_probe import SOLD_OUT_ERROR_HTML
from .public_contracts import (
    AttemptView,
    AvailabilityView,
    FilmView,
    FreshnessView,
    ObservationView,
)
from .seat_providers import PROVIDERS

VALID = {"success", "availability_only", "sales_unavailable", "closed"}
OUTCOMES = VALID | {
    "network_error",
    "upstream_error",
    "invalid_data",
    "blocked",
    "timeout",
    "worker_interrupted",
}
TRANSPORTS = {
    "dns_error",
    "connect_error",
    "tls_error",
    "read_timeout",
    "connect_timeout",
    "connection_reset",
    "network_error",
}


def public_url(value: Any) -> str | None:
    """Source links never expose credentials/query tokens or non-web schemes."""
    if not isinstance(value, str) or len(value) > 8192:
        return None
    try:
        p = urlsplit(value)
        if (
            p.scheme not in {"https", "http"}
            or not p.hostname
            or p.username is not None
            or p.password is not None
            or any(ord(c) < 33 for c in value)
        ):
            return None
        return urlunsplit((p.scheme, p.netloc, p.path, "", ""))
    except ValueError:
        return None


def label(value: Any) -> str | None:
    return value[:1000] if isinstance(value, str) and value.strip() else None


def positive(value: Any, maximum: int) -> int | None:
    return value if type(value) is int and 0 < value <= maximum else None


def confirmed_tmdb_id(row: Mapping[str, Any]) -> int | None:
    # The catalogue confirms director, cast and year for this exact asset code.
    # https://www.cinema-city.pl/filmy/lalka/8384o2r
    if (
        PROVIDERS.get(row["cinema_id"]) == "cinema_city"
        and row["title_raw"].strip().casefold() == "lalka"
        and public_url(row.get("poster_url"))
        == "https://www.cinema-city.pl/xmedia-cw/repo/feats/posters/8384O2R.jpg"
    ):
        return 1321666
    return None


def film_view(row: Mapping[str, Any]) -> FilmView | None:
    if not row.get("film_id") or not row.get("film_payload"):
        return None
    try:
        payload = json.loads(row["film_payload"])
        metadata = payload.get("metadata", {})
        if not isinstance(metadata, dict):
            return None
        fields = {
            k: label(metadata.get(k))
            for k in ("original_title", "director", "cast", "genres")
        }
        runtime = positive(metadata.get("runtime_minutes"), 1440)
        sources = metadata.get("field_sources", {})
        source_urls = payload.get("source_urls", [])
        return FilmView(
            id=row["film_id"],
            enriched_at=utc_datetime(row["enriched_at_ms"]),
            identity_status="tmdb_verified"
            if payload.get("identity_status") == "tmdb_verified"
            else "provisional",
            display_title=label(payload.get("display_title")),
            original_title=fields["original_title"],
            director=fields["director"],
            genres=fields["genres"],
            cast=fields["cast"],
            runtime_minutes=runtime,
            runtime_scope=metadata.get("runtime_scope")
            if metadata.get("runtime_scope") in {"base_film", "cinema_film_page"}
            else None,
            **facets(
                label(payload.get("display_title")) or "",
                fields["director"], fields["genres"],
            ),
            release_year=positive(metadata.get("release_year"), 2200),
            production_year=positive(metadata.get("production_year"), 2200),
            tmdb_id=positive(metadata.get("tmdb_id"), 2**31 - 1),
            ratings_url=f"/api/v1/films/{identity}/ratings" if (
                identity := positive(metadata.get("tmdb_id"), 2**31-1)
            ) else None,
            poster_url=public_url(payload.get("poster_url")),
            field_sources={
                k: url
                for k, v in sources.items()
                if k in {*fields, "runtime_minutes", "production_year", "release_year"}
                and (url := public_url(v))
            }
            if isinstance(sources, dict)
            else {},
            source_urls=[url for v in source_urls[:20] if (url := public_url(v))]
            if isinstance(source_urls, list)
            else [],
            missing_fields=[
                k
                for k, v in {**fields, "runtime_minutes": runtime}.items()
                if v is None
            ],
        )
    except (ValueError, TypeError, AttributeError):
        return None


def identity(row: Mapping[str, Any]) -> tuple[str, str, str, int] | None:
    provider = PROVIDERS.get(row["cinema_id"])
    if provider is None:
        return None
    try:
        cinema, event = job_identity(row["cinema_id"], row["booking_url"] or "")
        # Multikino/Helios URLs carry a venue: reject a cross-venue booking.
        if provider == "multikino" and cinema != row["cinema_id"]:
            return None
        return provider, cinema, event, row["starts_at_ms"]
    except (ValueError, TypeError):
        return None


def screening_key(key: tuple[str, str, str, int] | None) -> str | None:
    return (
        hashlib.sha256(json.dumps(key, separators=(",", ":")).encode()).hexdigest()
        if key
        else None
    )


def counts_valid(row: Mapping[str, Any]) -> bool:
    a, u, c = (row.get(k) for k in ("available", "unavailable", "capacity"))
    return (
        type(a) is int
        and type(u) is int
        and type(c) is int
        and a >= 0
        and u >= 0
        and 0 < c <= 5000
        and a + u == c
    )


def attempt(row: Mapping[str, Any]) -> AttemptView:
    outcome = row["outcome"]
    if outcome == "success" and not counts_valid(row):
        outcome = "invalid_data"
    code = row.get("transport") if row.get("transport") in TRANSPORTS else outcome
    if outcome not in OUTCOMES:
        outcome, code = "unknown_error", "unsupported_response"
    return AttemptView(
        id=row["id"],
        attempted_at=utc_datetime(row["attempted_at_ms"]),
        finished_at=utc_datetime(row["finished_at_ms"]),
        purpose="scheduled" if row["purpose"] == "scheduled" else "diagnostic",
        offset_minutes=row["offset_minutes"],
        outcome=outcome,
        explanation_code=str(code),
    )


def observation(row: Mapping[str, Any]) -> ObservationView | None:
    a = attempt(row)
    if a.outcome not in VALID:
        return None
    kind: Any = {
        "success": "seat_counts",
        "availability_only": "booking_only",
        "sales_unavailable": "sales_unavailable",
        "closed": "closed_confirmed",
    }[a.outcome]
    if a.outcome == "sales_unavailable":
        if row.get("sold_out_confirmed") or row.get("sold_out"):
            kind = "sold_out_confirmed"
        elif row.get("finished"):
            kind = "closed_confirmed"
    return ObservationView(
        **a.model_dump(),
        kind=kind,
        remaining_tickets=row.get("remaining_tickets") if (
            kind == "booking_only" and type(row.get("remaining_tickets")) is int
            and 0 <= row["remaining_tickets"] <= 1_000_000
        ) else None,
        **(
            {k: row[k] for k in ("available", "unavailable", "capacity")}
            if kind == "seat_counts"
            else {}
        ),
    )


def availability(
    jobs: list[dict[str, Any]], rows: list[dict[str, Any]], now: int, supported: bool
) -> AvailabilityView:
    rows.sort(key=lambda r: (r["attempted_at_ms"], r["id"]), reverse=True)
    latest = attempt(rows[0]) if rows else None
    scheduled_rows = [r for r in rows if r["purpose"] == "scheduled"]
    last_scheduled = attempt(scheduled_rows[0]) if scheduled_rows else None
    valid = next((v for r in rows if (v := observation(r))), None)
    counts = next(
        (v for r in rows if (v := observation(r)) and v.kind == "seat_counts"), None
    )
    active = [
        j
        for j in jobs
        if j["purpose"] == "scheduled"
        and supported
        and j["state"]
        not in {
            "superseded",
            "identity_conflict",
            "stale_source",
            "cutoff_skipped",
            "schedule_removed",
            "external_ticketing",
        }
    ]
    pending = sorted(
        (j for j in active if j["state"] in {"pending", "running"}),
        key=lambda j: j.get("retry_at_ms") or j["due_at_ms"],
    )
    due = sorted(
        (j for j in active if j["due_at_ms"] <= now),
        key=lambda j: (j["due_at_ms"], j["id"]),
        reverse=True,
    )
    window: Any = "not_scheduled" if not active else "not_due"
    if due:
        job = due[0]
        if job["state"] == "running":
            window = "running"
        elif job["state"] == "missed" or (
            job["state"] == "pending" and job["deadline_ms"] < now
        ):
            window = "missed"
        elif job["state"] == "pending":
            window = "pending"
        else:
            job_rows = [r for r in rows if r["job_id"] == job["id"]]
            window = "observed" if job_rows and observation(job_rows[0]) else "failed"
    state: Any = "unsupported" if not supported else "not_scheduled"
    if supported:
        if any(j["state"] == "running" for j in active):
            state = "running"
        elif window in {"missed", "pending", "failed"}:
            state = window
        elif latest:
            state = "observed" if valid and latest.id == valid.id else "failed"
        elif pending:
            state = "pending"
    reason: Any = "no_observation" if valid is None else "sampled"
    if window == "missed":
        reason = "update_overdue"
    elif window == "failed" or (latest and latest.outcome not in VALID):
        reason = "update_failed"
    elif valid and active and not pending:
        reason = "collection_finished"
    capability: Any = "unknown" if supported else "unsupported"
    if supported and valid and valid.kind == "booking_only":
        capability = "booking_only"
    elif supported and counts:
        capability = "seat_counts"
    status: Any = "unknown"
    if valid:
        status = {
            "seat_counts": "open_observed",
            "booking_only": "open_observed",
            "sales_unavailable": "sales_unavailable",
            "closed_confirmed": "closed_confirmed",
            "sold_out_confirmed": "sold_out_confirmed",
        }[valid.kind]
    next_job = pending[0] if pending else None
    return AvailabilityView(
        capability=capability,
        booking_status=status,
        latest_valid=valid,
        last_counts=counts,
        latest_attempt=latest,
        last_scheduled_attempt=last_scheduled,
        collection_state=state,
        next_check_at=utc_datetime(next_job.get("retry_at_ms") or next_job["due_at_ms"])
        if next_job
        else None,
        next_check_deadline_at=utc_datetime(next_job["deadline_ms"])
        if next_job
        else None,
        freshness=FreshnessView(
            observation_age_seconds=round(
                max(0, now - int(valid.attempted_at.timestamp() * 1000)) / 1000, 3
            )
            if valid
            else None,
            planned_window_state=window,
            reason=reason,
        ),
    )


def availability_batch(
    connection: Connection, rows: Sequence[Mapping[str, Any]], now: int
) -> dict[int, tuple[str | None, Literal["listed", "removed"], AvailabilityView]]:
    keys = {r["ordinal"]: identity(r) for r in rows}
    params: dict[str, Any] = {"now": now}
    values = []
    for r in rows:
        key = keys[r["ordinal"]]
        if key is None:
            continue
        slot = r["ordinal"]
        names = [f"p{slot}_{i}" for i in range(5)]
        params.update(zip(names, (r["cinema_id"], *key), strict=True))
        values.append(f"({slot}," + ",".join(":" + n for n in names) + ")")
    jobs: dict[int, list[dict[str, Any]]] = {}
    observations: dict[int, list[dict[str, Any]]] = {}
    removed: set[int] = set()
    excluded: set[int] = set()
    if values:
        cte = (
            "WITH requested(slot,catalog,provider,cinema,event,start) AS (VALUES "
            + ",".join(values)
            + "), selected AS ("
            "SELECT r.slot,j.* FROM requested r JOIN seat_jobs j "
            "ON j.provider=r.provider AND j.cinema_id=r.catalog "
            "AND j.provider_cinema=r.cinema AND j.cinema_event=r.event "
            "AND j.starts_at_ms=r.start) "
        )
        excluded = set(
            connection.execute(
                text(
                    cte
                    + "SELECT r.slot FROM requested r JOIN seat_tracking_exclusions x "
                    "ON x.cinema_id=r.catalog AND x.provider_cinema=r.cinema "
                    "AND x.cinema_event=r.event AND x.starts_at_ms=r.start "
                    "WHERE x.verified_at_ms<=:now"
                ),
                params,
            ).scalars()
        )
        for j in connection.execute(
            text(
                cte + "SELECT s.*, EXISTS(SELECT 1 FROM schedule_removals x "
                "WHERE x.job_id=s.id AND x.verified_ms<=:now) AS removed "
                "FROM selected s"
            ),
            params,
        ).mappings():
            jobs.setdefault(j["slot"], []).append(dict(j))
            if j["removed"]:
                removed.add(j["slot"])
        # Only allowlisted flags leave SQL; never return operational response text.
        safe_json = (
            "CASE WHEN json_valid(o.diagnostics_json) "
            "THEN o.diagnostics_json ELSE '{}' END"
        )
        diagnostic = (
            f"json_extract({safe_json}, '$.transport_error') AS transport_error"
            f", json_extract({safe_json}, '$.remaining_tickets') AS remaining_tickets"
        )
        legacy_ended = (
            "(s.provider IN ('bilety24_luna','bilety24_elektronik') "
            "AND o.outcome IN ('invalid_data','data_validation_error') "
            "AND o.http_status=200 "
            f"AND instr(json_extract({safe_json},'$.response_text'), "
            f"'{SALES_ENDED_MESSAGE}')>0)"
        )
        legacy_sold = (
            "(s.provider='multikino' AND o.outcome='upstream_error' "
            "AND o.http_status=400 "
            f"AND json_extract({safe_json},'$.phase')='seat_map' "
            f"AND instr(lower(json_extract({safe_json},'$.provider_message')), "
            f"'{SOLD_OUT_ERROR_HTML}')>0)"
        )
        for flag in ("sold_out_confirmed", "sold_out", "finished"):
            derived = (
                f" OR {legacy_sold}"
                if flag == "sold_out_confirmed"
                else f" OR {legacy_ended}"
                if flag == "finished"
                else ""
            )
            diagnostic += (
                f", (json_type({safe_json}, '$.{flag}')='true'{derived}) AS {flag}"
            )
        legacy = (
            "CASE WHEN o.outcome IN ('invalid_data','data_validation_error') "
            "AND o.http_status=200 AND ("
            "(s.provider IN ('bilety24_luna','bilety24_elektronik') "
            f"AND instr(json_extract({safe_json},'$.response_text'), "
            "'Sprzedaż nie jest aktywna')>0) "
            "OR (s.provider='msi_atlantic' "
            f"AND instr(json_extract({safe_json},'$.response_text'), "
            "'Aktualnie nie jest prowadzona rezerwacja i sprzedaż on-line')>0)) "
            f"THEN 'sales_unavailable' WHEN {legacy_ended} OR {legacy_sold} "
            "THEN 'sales_unavailable' ELSE o.outcome END"
        )
        query = (
            cte
            + ", completed AS ("
            + (
                "SELECT s.slot,s.purpose,s.offset_minutes,o.id,o.job_id,"
                "o.attempted_at_ms,o.finished_at_ms,"
                + legacy
                + " AS outcome,o.available,o.unavailable,o.capacity,"
                + diagnostic
                + " FROM selected s JOIN seat_observations o ON o.job_id=s.id "
                "WHERE o.outcome!='running' AND o.finished_at_ms IS NOT NULL "
                "AND o.finished_at_ms<=:now AND o.attempted_at_ms<=:now), ranked AS ("
                "SELECT c.*,ROW_NUMBER() OVER(PARTITION BY slot "
                "ORDER BY attempted_at_ms DESC,id DESC) AS latest_rank,"
                "ROW_NUMBER() OVER(PARTITION BY slot,purpose "
                "ORDER BY attempted_at_ms DESC,id DESC) AS purpose_rank,"
                "ROW_NUMBER() OVER(PARTITION BY slot,"
                "(outcome IN ('success','availability_only',"
                "'sales_unavailable','closed')) "
                "ORDER BY attempted_at_ms DESC,id DESC) AS valid_rank,"
                "ROW_NUMBER() OVER(PARTITION BY slot,"
                "(outcome='success' AND available>=0 "
                "AND unavailable>=0 AND capacity>0 AND capacity<=5000 "
                "AND available+unavailable=capacity) "
                "ORDER BY attempted_at_ms DESC,id DESC) AS counts_rank,"
                "ROW_NUMBER() OVER(PARTITION BY job_id "
                "ORDER BY attempted_at_ms DESC,id DESC) AS job_rank FROM completed c) "
                "SELECT * FROM ranked WHERE latest_rank=1 OR purpose_rank=1 "
                "OR valid_rank=1 OR counts_rank=1 OR job_rank=1"
            )
        )
        for o in connection.execute(text(query), params).mappings():
            data = dict(o)
            data["transport"] = data.pop("transport_error")
            observations.setdefault(o["slot"], []).append(data)
    return {
        r["ordinal"]: (
            screening_key(keys[r["ordinal"]]),
            "removed" if r["ordinal"] in removed else "listed",
            availability(
                jobs.get(r["ordinal"], []),
                observations.get(r["ordinal"], []),
                now,
                r["cinema_id"] in PROVIDERS and r["ordinal"] not in excluded,
            ),
        )
        for r in rows
    }
