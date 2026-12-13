"""Derive screening-specific failure episodes without discarding observations."""

import json
from datetime import datetime
from typing import Any
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import Connection, text

from .elektronik_probe import SALES_ENDED_MESSAGE
from .multikino_probe import SOLD_OUT_ERROR_HTML
from .schedule_changes import WARSAW
from .seat_providers import EXPECTED_CUTOFF_OUTCOMES, OFFSETS, cinema_name


def classify_saved_availability(row: Any) -> dict[str, Any]:
    """Correct report interpretation from explicit evidence; raw rows stay unchanged."""
    result = dict(row)
    if (
        result.get("provider") == "multikino"
        and result.get("outcome") == "upstream_error"
        and result.get("http_status") == 400
    ):
        details = json.loads(result.get("diagnostics_json") or "{}")
        message = details.get("provider_message")
        # Match the public SQL projection's narrow historical rule. New probes
        # normalize text before storing explicit flags; old evidence stays literal.
        if (
            details.get("phase") == "seat_map"
            and isinstance(message, str)
            and SOLD_OUT_ERROR_HTML in message.lower()
        ):
            details.update(
                original_outcome=result["outcome"],
                original_reason=details.get("reason"),
                reason="Multikino explicitly reports seats sold out",
                sold_out_confirmed=True,
            )
            result.update(
                outcome="sales_unavailable", diagnostics_json=json.dumps(details)
            )
            return result
    if (
        result.get("provider") == "helios"
        and result.get("http_status") == 400
        and result.get("outcome") == "upstream_error"
    ):
        details = json.loads(result.get("diagnostics_json") or "{}")
        try:
            message = json.loads(details.get("response_text", ""))["error"]["message"]
            if isinstance(message, str) and message.startswith(
                "Krótkie prace utrzymaniowe."
            ):
                details.update(
                    reason="Helios reports temporary maintenance",
                    provider_maintenance=True,
                    provider_message=message[:500],
                )
                result["diagnostics_json"] = json.dumps(details)
        except (ValueError, KeyError, TypeError):
            pass
    if result["outcome"] not in {"invalid_data", "data_validation_error"}:
        return result
    if result.get("http_status") != 200:
        return result
    phrases = {
        "bilety24_luna": ("Sprzedaż nie jest aktywna", SALES_ENDED_MESSAGE),
        "bilety24_elektronik": ("Sprzedaż nie jest aktywna", SALES_ENDED_MESSAGE),
        "msi_atlantic": (
            "Aktualnie nie jest prowadzona rezerwacja i sprzedaż on-line",
        ),
    }
    details = json.loads(result.get("diagnostics_json") or "{}")
    raw_visible = details.get("response_text", "")
    visible = " ".join(raw_visible.casefold().split())
    phrase = next(
        (
            p
            for p in phrases.get(result["provider"], ())
            if (
                p in raw_visible
                if p == SALES_ENDED_MESSAGE
                else p.casefold() in visible
            )
        ),
        None,
    )
    if phrase:
        details.update(
            original_outcome=result["outcome"],
            original_reason=details.get("reason"),
            reason=(
                "Provider explicitly reports ticket sales have ended"
                if phrase == SALES_ENDED_MESSAGE
                else "Provider explicitly reports ticket sales unavailable"
            ),
            provider_message=phrase,
            sold_out_confirmed=False,
            finished=phrase == SALES_ENDED_MESSAGE,
        )
        result.update(outcome="sales_unavailable", diagnostics_json=json.dumps(details))
    return result


def classification(incident: dict[str, Any], now: int) -> str:
    """One current state for the terminal, summary and notification evaluator."""
    for flag in ("tracking_excluded", "schedule_changed", "expected_cutoff"):
        if incident.get(flag):
            return flag
    if incident.get("recovery"):
        return "recovered"
    if incident["starts_at_ms"] < now:
        return "historical_missing_snapshot"
    for flag in ("verification_pending", "retry_pending"):
        if incident.get(flag):
            return flag
    return "active"


def incidents(
    connection: Connection, now: int, *, since: int | None = None
) -> list[dict[str, Any]]:
    # Identify candidate events using the attempt index. Replay the entire event
    # so a window boundary never changes a fingerprint or hides a prior success.
    offsets = [offset for values in OFFSETS.values() for offset in values]
    earliest = 0 if since is None else since - (max(offsets) - min(offsets)) * 60_000
    # SQLite otherwise reorders these joins to scan every observation in
    # timestamp order. Drive indexed lookups from the small failure set.
    rows = connection.execute(
        text(
            "WITH failures AS ("
            "SELECT job_id FROM seat_observations "
            "WHERE attempted_at_ms BETWEEN :earliest AND :now "
            "AND outcome NOT IN ('success','availability_only','closed','running') "
            # Revisit old queued transitions even after a long evaluator outage.
            "UNION SELECT o.job_id FROM alert_state a JOIN seat_observations o "
            "ON o.id=substr(a.fingerprint,6) WHERE a.fingerprint LIKE 'seat:%' "
            "AND a.state NOT IN ('resolved','superseded') AND o.attempted_at_ms<=:now"
            "), failed_events AS ("
            "SELECT DISTINCT j.provider,j.provider_cinema,j.cinema_event,"
            "j.starts_at_ms FROM failures f CROSS JOIN seat_jobs j ON j.id=f.job_id "
            "WHERE j.purpose='scheduled') "
            "SELECT j.provider,j.cinema_id,j.provider_cinema,"
            "j.cinema_event,j.starts_at_ms,j.title,"
            "j.id AS job_id,j.offset_minutes,"
            "o.id,o.attempted_at_ms,o.finished_at_ms,o.outcome,o.available,"
            "o.unavailable,o.capacity,o.http_status,o.diagnostics_json "
            "FROM failed_events e CROSS JOIN seat_jobs j ON j.provider=e.provider "
            "AND j.provider_cinema=e.provider_cinema AND j.cinema_event=e.cinema_event "
            "AND j.starts_at_ms=e.starts_at_ms "
            "CROSS JOIN seat_observations o ON o.job_id=j.id "
            "WHERE j.purpose='scheduled' "
            "AND o.outcome!='running' AND o.attempted_at_ms<=:now "
            "ORDER BY o.attempted_at_ms,o.id"
        ),
        {"now": now, "earliest": earliest},
    ).mappings()
    result: list[dict[str, Any]] = []
    active: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    last_success: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    prestart_success: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for saved_row in rows:
        row = classify_saved_availability(saved_row)
        key = (
            row["provider"],
            row["provider_cinema"],
            row["cinema_event"],
            row["starts_at_ms"],
        )
        if row["outcome"] in {"success", "availability_only"}:
            last_success[key] = dict(row)
            if (
                row["finished_at_ms"] is not None
                and row["finished_at_ms"] < row["starts_at_ms"]
            ):
                prestart_success[key] = dict(row)
            incident = active.pop(key, None)
            if incident is not None:
                incident["recovery"] = dict(row)
            continue
        if row["outcome"] == "closed":
            continue  # Explicit sales closure is not a transport failure or recovery.
        prior = last_success.get(key)
        details = json.loads(row.get("diagnostics_json") or "{}")
        kultura_late_session = (
            row["provider"] == "msi_kultura"
            and details.get("reason")
            == "Seat page unavailable; closure not established"
            and details.get("path") == "/MSI/SessionExpired.aspx"
        )
        if row["provider"] == "msi_kultura":
            prior = prestart_success.get(key)
        expected = (
            row["outcome"] in EXPECTED_CUTOFF_OUTCOMES.get(row["provider"], set())
            and (row["provider"] != "msi_kultura" or kultura_late_session)
            and row["offset_minutes"] >= 0
            and row["attempted_at_ms"] >= row["starts_at_ms"]
            and prior is not None
            and prior["offset_minutes"] in {-5, -2}
            and prior["attempted_at_ms"] < row["starts_at_ms"]
            and prior["finished_at_ms"] is not None
            and prior["finished_at_ms"] < row["starts_at_ms"]
        )
        if key not in active:
            incident = {
                "fingerprint": "seat:" + row["id"],
                "title": row["title"],
                "cinema_id": row["cinema_id"],
                "provider": row["provider"],
                "starts_at_ms": row["starts_at_ms"],
                "first_failure_ms": row["attempted_at_ms"],
                "last_failure_ms": row["attempted_at_ms"],
                "last_outcome": row["outcome"],
                "failures": 0,
                "failed_attempt_ids": [],
                "failed_outcomes": [],
                "failed_job_ids": [],
                "recovery": None,
                "expected_cutoff": expected,
                "last_prestart_success": prior,
            }
            active[key] = incident
            result.append(incident)
        active[key]["expected_cutoff"] = active[key]["expected_cutoff"] and expected
        active[key]["failures"] += 1
        active[key]["failed_attempt_ids"].append(row["id"])
        active[key]["failed_outcomes"].append(row["outcome"])
        active[key]["failed_job_ids"].append(row["job_id"])
        active[key]["last_failure_ms"] = row["attempted_at_ms"]
        active[key]["last_offset_minutes"] = row["offset_minutes"]
        active[key]["last_outcome"] = row["outcome"]
        active[key]["last_http_status"] = row["http_status"]
        active[key]["last_diagnostics_json"] = row["diagnostics_json"]
    if since is not None:
        outstanding = set(
            connection.execute(
                text(
                    "SELECT fingerprint FROM alert_state "
                    "WHERE fingerprint LIKE 'seat:%' "
                    "AND state NOT IN ('resolved','superseded')"
                )
            ).scalars()
        )
        result = [
            i
            for i in result
            if i["starts_at_ms"] >= since
            or i["last_failure_ms"] >= since
            or (i["recovery"] and i["recovery"]["attempted_at_ms"] >= since)
            or i["fingerprint"] in outstanding
        ]
    if not result:
        return []
    removals = {
        row["job_id"]: dict(row)
        for row in connection.execute(
            text("SELECT * FROM schedule_removals")
        ).mappings()
    }
    from .seat_pilot import job_identity

    exclusions = set(
        connection.execute(
            text(
                "SELECT cinema_id,provider_cinema,cinema_event,starts_at_ms "
                "FROM seat_tracking_exclusions WHERE verified_at_ms<=:now"
            ),
            {"now": now},
        ).tuples()
    )

    for incident in result:
        job = (
            connection.execute(
                text(
                    "SELECT provider_cinema,cinema_event,state,retry_at_ms,deadline_ms "
                    "FROM seat_jobs WHERE id=:id"
                ),
                {"id": incident["failed_job_ids"][-1]},
            )
            .mappings()
            .one()
        )
        incident["retry_pending"] = bool(
            job["state"] == "pending"
            and job["retry_at_ms"] is not None
            and now <= job["deadline_ms"]
            and job["retry_at_ms"] <= job["deadline_ms"]
            and not incident["recovery"]
        )
        incident["next_retry_ms"] = (
            job["retry_at_ms"] if incident["retry_pending"] else None
        )
        urls = connection.execute(
            text(
                "SELECT DISTINCT booking_url FROM screenings "
                "WHERE cinema_id=:cinema AND starts_at_ms=:start "
                "UNION SELECT booking_url FROM screening_history "
                "WHERE cinema_id=:cinema AND starts_at_ms=:start"
            ),
            {"cinema": incident["cinema_id"], "start": incident["starts_at_ms"]},
        ).scalars()
        incident["tracking_excluded"] = (
            incident["cinema_id"],
            job["provider_cinema"],
            job["cinema_event"],
            incident["starts_at_ms"],
        ) in exclusions
        for url in urls:
            if not url:
                continue
            try:
                if job_identity(incident["cinema_id"], url) != (
                    job["provider_cinema"],
                    job["cinema_event"],
                ):
                    continue
                parts = urlsplit(url)
                allowed = {
                    "cinemaId",
                    "screeningId",
                    "event_id",
                    "typetran",
                    "organizerId",
                    "showId",
                    "id",
                    "lang",
                    "x-cinema",
                }
                query = urlencode(
                    [(k, v) for k, v in parse_qsl(parts.query) if k in allowed]
                )
                fragment = parts.fragment.partition("?")[0]
                if "?" in parts.fragment:
                    fragment += "?" + urlencode(
                        [
                            (k, v)
                            for k, v in parse_qsl(parts.fragment.partition("?")[2])
                            if k in allowed
                        ]
                    )
                incident["booking_url"] = urlunsplit(
                    (parts.scheme, parts.netloc, parts.path, query, fragment)
                )
                break
            except ValueError:
                continue
        incident["schedule_changed"] = all(
            job in removals for job in incident["failed_job_ids"]
        )
        day = (
            datetime.fromtimestamp(incident["starts_at_ms"] / 1000, WARSAW)
            .date()
            .isoformat()
        )
        request = (
            connection.execute(
                text(
                    "SELECT * FROM schedule_refresh_requests "
                    "WHERE cinema_id=:cinema AND target_date=:day"
                ),
                {"cinema": incident["cinema_id"], "day": day},
            )
            .mappings()
            .first()
        )
        incident["verification_pending"] = bool(
            incident["last_outcome"] == "screening_missing"
            and set(incident["failed_outcomes"]) == {"screening_missing"}
            and not incident["schedule_changed"]
            and not incident["recovery"]
            and request
            and request["state"] in {"pending", "running"}
            and request["requested_ms"] >= incident["first_failure_ms"]
            and now - incident["first_failure_ms"] < 15 * 60_000
        )
        if incident["last_outcome"] == "screening_missing" and request:
            incident["verification_outcome"] = (
                "Fresh repertoire still lists this booking"
                if request["outcome"] == "accepted" and not incident["schedule_changed"]
                else request["outcome"] or request["state"]
            )
        incident["classification"] = classification(incident, now)
    return result


def incident_message(incident: dict[str, Any]) -> str:
    from .pilot_health import local_time, safe_label

    recovery = incident["recovery"]
    availability = incident["last_outcome"] in {"sales_unavailable", "listing_absent"}
    headline = (
        "RECOVERED: seat checks"
        if recovery
        else ("SEAT AVAILABILITY UNAVAILABLE" if availability else "SEAT CHECK FAILED")
    )
    lines = [
        headline,
        cinema_name(incident.get("cinema_id", "kinoteka")),
        safe_label(incident["title"])[:180],
        "Screening: " + local_time(incident["starts_at_ms"]),
        "First failed attempt: " + local_time(incident["first_failure_ms"]),
        f"Unsuccessful attempts: {incident['failures']} | {incident['last_outcome']}",
        f"Latest scheduled check: T{incident.get('last_offset_minutes', 0):+d} minutes",
        "Latest attempt: " + local_time(incident["last_failure_ms"]),
    ]
    details = json.loads(incident.get("last_diagnostics_json") or "{}")
    if incident.get("booking_url"):
        lines.append("Booking: " + str(incident["booking_url"]))
    if incident.get("verification_outcome"):
        lines.append("Schedule verification: " + str(incident["verification_outcome"]))
    reasons = {
        "provider_start_changed": (
            "Provider booking reports a changed screening time; "
            "schedule verification requested."
        ),
        "Seat counts disagree": (
            "Published seat counts do not agree with the selectable "
            "map or its capacity."
        ),
        "Missing capacity markers": (
            "The returned page did not contain the expected "
            "availability/capacity labels."
        ),
        "Session handshake unavailable": (
            "The returned page lacked the session fields needed to open the seat map."
        ),
        "Seat page unavailable; closure not established": (
            "The response was not the expected seat-map page."
        ),
        "Unapproved redirect": (
            "Booking redirected outside the approved cinema endpoint; stopped."
        ),
        "Redirect limit": "Booking exceeded the permitted redirect count; stopped.",
    }
    fallback = {
        "network_error": (
            "A network connection failed; no valid seat count was obtained."
        ),
        "timeout": "The cinema did not respond within the request time limit.",
        "blocked": "The cinema returned an access block or rate limit.",
        "tls_error": "The HTTPS connection could not be verified.",
        "deadline_exceeded": "The observation reached its cutoff before completion.",
        "invalid_data": (
            "The response could not be validated. This older "
            "attempt has no detailed response evidence."
        ),
    }
    reason = str(details.get("reason", ""))
    lines.append(
        "Cause: "
        + reasons.get(
            reason,
            reason
            or fallback.get(
                incident["last_outcome"],
                "The request failed; no valid seat count was obtained.",
            ),
        )
    )
    page = str(details.get("response_text", ""))
    if details.get("provider_message"):
        lines.append("Page says: " + safe_label(str(details["provider_message"])))
    if details.get("original_outcome"):
        lines.append(
            "Historical classification corrected from saved response; "
            "original database record retained."
        )
    if "Sprzedaż biletów dla wybranego wydarzenia jest niedostępna" in page:
        lines.append(
            "Page says: ticket sales for this event are unavailable. Sold-out "
            "versus sales cutoff is not established."
        )
    if details.get("transport_error"):
        lines.append("Transport: " + safe_label(str(details["transport_error"])))
        lines.append(
            "Exception types: " + ", ".join(details.get("exception_chain", []))
        )
    if type(details.get("provider_start_ms")) is int:
        lines.append(
            "Provider booking time: " + local_time(details["provider_start_ms"])
        )
        lines.append(
            "Previously scheduled time: " + local_time(incident["starts_at_ms"])
        )
    if "available_reported" in details:
        lines.append(
            f"Provider reported: {details.get('available_reported')} available / "
            f"{details.get('occupied_reported')} occupied (not validated seat counts)"
        )
    if details.get("sold_out_confirmed"):
        lines.append(
            "Sold out explicitly confirmed by the cinema; "
            "exact seat counts unavailable."
        )
    elif availability:
        lines.append(
            "Availability observation, not proof of a collector outage "
            "or a sold-out screening."
        )
    if details:
        lines.append("Check step: " + safe_label(str(details.get("phase", "unknown"))))
        if details.get("path"):
            lines.append("Returned page: " + safe_label(str(details["path"])))
        if (
            details.get("available_controls") is not None
            and details.get("phase") == "seat_map"
            and not availability
        ):
            lines.append(
                f"Selectable controls in response: {details['available_controls']}"
            )
        if details.get("published_available") is not None:
            lines.append(
                f"Published availability: {details['published_available']} / "
                f"{details.get('published_capacity', 'unknown')} capacity"
            )
        if details.get("response_text") is not None:
            lines.append("Sanitized response text saved in SQLite for investigation.")
    if incident.get("last_http_status") is not None:
        lines.append(f"HTTP: {incident['last_http_status']}")
    if recovery:
        lines.extend(
            [
                "Later successful check: " + local_time(recovery["attempted_at_ms"]),
                f"Seats: {recovery['available']} available / "
                f"{recovery['unavailable']} unavailable / "
                f"{recovery['capacity']} capacity"
                if recovery["outcome"] == "success"
                else "Unnumbered ticket option displayed; seat counts are not exposed.",
                (
                    "Same scheduled window recovered via retry; "
                    "failed attempt retained."
                    if recovery["job_id"] in incident["failed_job_ids"]
                    else "The failed snapshot remains missing; "
                    "later success resolves the incident."
                ),
                "If no earlier alert arrived, this is the "
                "combined failure/recovery summary.",
            ]
        )
    else:
        lines.append("No later successful check for this screening has been observed.")
    lines.append("Details: sudo cinema-pilot-status")
    return "\n".join(lines)
