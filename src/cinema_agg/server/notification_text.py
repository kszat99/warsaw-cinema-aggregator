"""Short user-facing notifications; detailed forensic evidence stays in status."""

import json
from datetime import datetime
from typing import Any

from .pilot_health import local_time, safe_label
from .schedule_sources import SUCCESSFUL_OUTCOMES
from .seat_providers import cinema_name


def repertoire_url(cinema: str, day: str) -> str | None:
    if cinema == "luna":
        return "https://kinoluna.bilety24.pl/?b24_day=" + day
    if cinema in {"wisla", "atlantic"}:
        return (
            f"https://{cinema}.novekino.pl/MSI/mvc/pl?sort=Date&date={day}&datestart=0"
        )
    if cinema == "amondo":
        return "https://kinoamondo.pl/repertuar/"
    return None


def cause(outcome: str, details: dict[str, Any]) -> str:
    if details.get("sold_out_confirmed"):
        return "Cinema explicitly reports sold out; exact seat counts unknown."
    if details.get("provider_message") and outcome == "sales_unavailable":
        return "Cinema says: " + safe_label(details["provider_message"])[:180]
    return {
        "listing_absent": "Booking event missing; sold out is not confirmed.",
        "sales_unavailable": "Online tickets unavailable; sold out is not confirmed.",
        "network_error": "Could not connect to the cinema.",
        "ConnectError": "Could not connect to the cinema.",
        "fetch_error": "Could not retrieve the cinema schedule.",
        "timeout": "Cinema did not respond in time.",
        "upstream_error": "Cinema returned an error instead of seat data.",
        "http_error": "Cinema returned an HTTP error.",
        "empty_unconfirmed": "No listings returned; saved schedule is unconfirmed.",
        "blocked": "Cinema blocked the request or asked us to slow down.",
    }.get(
        outcome,
        safe_label(details.get("reason") or "Returned data could not be validated.")[
            :180
        ],
    )


def screening_message(incident: dict[str, Any]) -> str:
    recovery = incident.get("recovery")
    availability = incident["last_outcome"] in {"sales_unavailable", "listing_absent"}
    headline = (
        "RECOVERED — seat checks"
        if recovery
        else (
            "BOOKING UNAVAILABLE" if availability else "PARTIAL COLLECTION — seat check"
        )
    )
    lines = [
        headline,
        f"{cinema_name(incident['cinema_id'])} — {safe_label(incident['title'])[:150]}",
        "Screening: " + local_time(incident["starts_at_ms"]),
    ]
    if recovery:
        lines.append("Successful recheck: " + local_time(recovery["attempted_at_ms"]))
        lines.append(
            f"Seats: {recovery['available']} available / "
            f"{recovery['capacity']} capacity."
            if recovery["outcome"] == "success"
            else "Ticket selection is available; seat counts not exposed."
        )
        lines.append(
            "Same scheduled snapshot recovered."
            if recovery["job_id"] in incident["failed_job_ids"]
            else "Collection recovered; the earlier snapshot remains missing."
        )
        lines.append("Action: none.")
    else:
        details = json.loads(incident.get("last_diagnostics_json") or "{}")
        lines.append(cause(incident["last_outcome"], details))
        lines.append(
            "Last unsuccessful check: " + local_time(incident["last_failure_ms"])
        )
        prior = incident.get("last_prestart_success")
        lines.append(
            f"Last measured: {prior['available']} / {prior['capacity']} at "
            + local_time(prior["attempted_at_ms"])
            if prior and prior["outcome"] == "success"
            else "No valid seat count available for this screening."
        )
        lines.append(
            "Action: check the cinema link; other collection is monitored separately."
        )
    if incident.get("booking_url"):
        lines.append("Booking: " + incident["booking_url"])
    return "\n".join(lines)


def service_message(issue: str, data: dict[str, Any], *, resolved: bool = False) -> str:
    titles = {
        "worker_heartbeat_stale": "Seat collector is not reporting",
        "schedule_refresh_stale": "Movie schedules are not being verified on time",
        "schedule_refresh_stuck": "Schedule update is taking too long",
        "latest_refresh_failed_or_partial": "Some movie schedules could not be updated",
        "schedule_listing_uncertainty": "Some previously listed screenings are missing",
        "horizon_refresh_attention": "Some future dates could not be verified",
        "database_size_warning": "Database capacity advisory",
        "backup_storage_budget": "Local backup capacity advisory",
        "ticket_prices_attention": "Optional ticket prices need checking",
        "offsite_backup_attention": "Cloud backup needs checking",
        "external_heartbeat_failed_or_stale": "External monitoring unreachable",
        "alert_evaluator_failed_or_stale": "Alert evaluator is not reporting",
        "disk_space_low": "Server disk space is low",
        "snapshot_retention_attention": "Database cleanup needs checking",
        "jobs_with_stale_source": "Checks skipped for unverified schedules",
        "ratings_enrichment_attention": "Optional film ratings need checking",
        "discovery_attention": "Homepage discovery lists need checking",
    }
    critical = issue in {
        "worker_heartbeat_stale",
        "disk_space_low",
        "alert_evaluator_failed_or_stale",
    }
    advisory = issue in {"database_size_warning", "backup_storage_budget"}
    heading = (
        "STATUS UPDATE"
        if resolved
        else (
            "ACTION NEEDED"
            if critical
            else "ADVISORY"
            if advisory
            else "PARTIAL COLLECTION"
        )
    )
    lines = [heading + " — " + titles.get(issue, issue.replace("_", " "))]
    if resolved:
        lines.extend(
            [
                "This condition is no longer active.",
                "This does not restore any missed historical snapshots.",
                "Action: none for this alert; other issues may remain.",
            ]
        )
        if (
            issue == "horizon_refresh_attention"
            and data.get("horizon", {}).get("status") == "complete"
        ):
            lines[0] = "RECOVERED — future-date schedule collection"
            lines[1] = "Affected dates successfully verified and published."
        if issue == "offsite_backup_attention":
            lines.append(
                "Last verified cloud upload/restore: "
                + local_time(data.get("offsite_backup", {}).get("last_success_ms"))
            )
        if issue in {
            "schedule_refresh_stale",
            "latest_refresh_failed_or_partial",
            "schedule_listing_uncertainty",
        }:
            batch = (
                data.get("refresh", {}).get("last_completed")
                or data.get("refresh", {}).get("latest")
                or {}
            )
            if batch.get("status") in {"complete", "complete_after_repair"}:
                lines[0] = "RECOVERED — movie schedule updates"
                lines[1] = "Latest completed batch successfully verified and published."
    elif issue == "discovery_attention":
        discovery = data.get("discovery", {})
        lines.append(
            "Last-good lists remain available; screening and seat collection are "
            "separate."
        )
        problems = discovery.get("problem_lists", [])
        lines.append(
            "Affected lists: "
            + (", ".join(problems) if problems else "worker heartbeat stale")
        )
        for row in discovery.get("lists", []):
            if row.get("error_type"):
                lines.append(f"{row['kind']}: {row['error_type']}")
        lines.append("Action: inspect cinema-discovery service.")
    elif issue == "worker_heartbeat_stale":
        age = data.get("worker", {}).get("heartbeat_age_seconds")
        lines.extend(
            [
                f"Worker last reported {age}s ago (limit: 120s).",
                "New seat checks may not be running; existing data is retained.",
                "Action: inspect the seat collector service in status.",
            ]
        )
    elif issue in {"schedule_refresh_stale", "schedule_refresh_stuck"}:
        refresh = data.get("refresh", {})
        batch = refresh.get("last_completed") or {}
        lines.extend(
            [
                "Last completed: " + local_time(batch.get("finished_at_ms")),
                "Movie times may be old; seat checks are monitored separately.",
                "Action: inspect schedule update progress in status.",
            ]
        )
    elif issue == "horizon_refresh_attention":
        horizon = data.get("horizon", {})
        issues = horizon.get("scope_issues", [])
        for row in issues[:3]:
            lines.append(
                f"{cinema_name(row['cinema_id'])} · {row['target_date']}: "
                + cause(row["outcome"], {})
            )
            lines.append(
                f"Previously saved screenings retained: {row.get('previous_count', 0)}."
            )
            url = repertoire_url(row["cinema_id"], row["target_date"])
            if url:
                lines.append("Repertoire: " + url)
        if len(issues) > 3:
            lines.append(f"Plus {len(issues) - 3} other dates; see status.")
        if not issues:
            lines.append(
                "Future-date updater: " + safe_label(horizon.get("status", "unknown"))
            )
        lines.extend(
            [
                "Today/tomorrow and seat checks are monitored separately.",
                "Automatic hourly rechecks: up to 3 rounds per affected date.",
            ]
        )
    elif issue in {"schedule_listing_uncertainty", "latest_refresh_failed_or_partial"}:
        refresh = data.get("refresh", {})
        scopes = refresh.get("verification_scopes", refresh.get("scopes", []))
        problems = [
            s
            for s in scopes
            if s["outcome"] not in SUCCESSFUL_OUTCOMES
            and not (
                s["outcome"] == "empty_unconfirmed" and s.get("previous_count") == 0
            )
        ]
        for row in problems[:3]:
            lines.append(
                f"{cinema_name(row['cinema_id'])} · {row['target_date']}: "
                + cause(row.get("error_type") or row["outcome"], {})
            )
            url = repertoire_url(row["cinema_id"], row["target_date"])
            if url:
                lines.append("Repertoire: " + url)
        lines.append(
            "Updates continue; affected older listings are not confirmed current."
            if issue == "schedule_listing_uncertainty"
            else "Affected schedule updates are incomplete."
        )
        lines.append("Action: inspect affected dates; no seat-worker restart needed.")
    elif issue == "database_size_warning":
        s = data.get("storage", {})
        lines.extend(
            [
                f"Database: {s.get('database_bytes', 0) / 1024**2:.1f} MiB; "
                "backup limit: 512 MiB.",
                f"Disk free: {s.get('disk_free_bytes', 0) / 1024**3:.1f} GiB.",
                "Below the limit, backups remain enabled. Plan capacity.",
            ]
        )
    elif issue == "backup_storage_budget":
        storage = data.get("storage", {})
        lines.extend(
            [
                f"Local copies: {storage.get('backup_bytes', 0) / 1024**3:.2f} GiB; "
                "advisory: "
                f"{storage.get('backup_budget_bytes', 6 * 1024**3) / 1024**3:.0f} GiB.",
                f"Disk free: {storage.get('disk_free_bytes', 0) / 1024**3:.1f} GiB.",
                "This is retained-copy size, not evidence that a backup failed.",
                "Action: review retention and compression; do not delete the live "
                "database.",
            ]
        )
    elif issue == "ratings_enrichment_attention":
        ratings = data.get("ratings_enrichment", {})
        lines.append(
            "Optional ratings affected; schedule and seat collection are separate. "
            "Last valid ratings are preserved."
        )
        for source in ratings.get("sources", []):
            lines.append(
                f"{source['source']}: {source['collected']}/{source['active']} "
                f"collected; {source['stale']} older than 48 hours; configuration "
                f"errors {source['configuration_errors']}."
            )
        for row in ratings.get("stale_records", [])[:3]:
            lines.append(
                f"{row['source']} TMDB#{row['tmdb_id']}: latest outcome "
                f"{safe_label(row['outcome'])}; next eligible retry "
                + local_time(row["next_attempt_ms"])
            )
            if row.get("source_url"):
                lines.append(safe_label(row["source_url"]))
        for provider in ratings.get("providers", []):
            if provider["cooldown_until_ms"] > int(
                datetime.fromisoformat(data["generated_at"]).timestamp() * 1000
            ):
                lines.append(
                    provider["source"]
                    + " paused until "
                    + local_time(provider["cooldown_until_ms"])
                )
        lines.append(
            "Action: inspect cinema-film-ratings.service if overdue entries persist; "
            "retries remain paced."
        )
    elif issue == "ticket_prices_attention":
        prices = data.get("ticket_prices", {})
        lines.append(
            "Only optional price collection is affected; schedules and seats are "
            "separate."
        )
        coverage = prices.get("next24h")
        if coverage:
            lines.append(
                f"Next 24h: {coverage['displayable']}/{coverage['scheduled']} "
                f"displayable prices; {coverage['stale']} expired quotes ("
                f"{coverage['stale_over_30m']} expired over 30 minutes)."
            )
        if prices.get("freshness_attention"):
            lines.append(
                "Cause: previously verified prices expired before a successful "
                "refresh. Paced retries are required; a running worker alone does not "
                "establish price freshness."
            )
        for provider in prices.get("providers", [])[:3]:
            lines.append(
                safe_label(provider["provider"])
                + " paused until "
                + local_time(provider["cooldown_until_ms"])
            )
        for error in prices.get("errors", [])[:3]:
            lines.append(
                cinema_name(error["cinema_id"])
                + ": "
                + safe_label(error.get("reason", "unknown"))
            )
            lines.append(safe_label(error.get("booking_url", "")))
        lines.append(
            "Action: inspect cinema-ticket-prices.service and the affected booking "
            "pages."
        )
    elif issue == "offsite_backup_attention":
        backup = data.get("offsite_backup", {})
        lines.extend(
            [
                "Cloud backup phase: " + safe_label(backup.get("phase", "unknown")),
                "Last verified cloud upload/restore: "
                + local_time(backup.get("last_success_ms")),
                "Action: inspect backup errors in status. Local backups are separate.",
            ]
        )
    elif issue == "jobs_with_stale_source":
        rows = data.get("evidence", {}).get("problem_jobs", [])
        grouped = sorted(
            {
                (cinema_name(r["cinema_id"]), safe_label(r["title"]))
                for r in rows
                if r.get("state") == "stale_source"
            }
        )
        lines.extend(f"{venue} — {title[:120]}" for venue, title in grouped[:3])
        lines.extend(
            [
                "Source listings were too old; affected checks were skipped safely.",
                "Historical gaps remain in status; a current outage is not proven.",
            ]
        )
    else:
        lines.extend(
            [
                "Impact: " + titles.get(issue, issue.replace("_", " ")) + ".",
                "Action: inspect the current service evidence in the status command.",
            ]
        )
    lines.append("Details: sudo cinema-pilot-status")
    return "\n".join(lines)[:2800]


def summary_line(data: dict[str, Any]) -> str:
    from .issue_summary import current_issue_summary

    lines = current_issue_summary(data)
    # One count, not a second multi-paragraph alert listing unrelated incidents.
    return lines[1] if len(lines) > 1 else ""
