"""Durable Telegram delivery with retries; no network calls inside SQLite writes."""

import importlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from .database import database_engine, require_schema
from .heartbeat import evaluator_record
from .offsite import MAX_DATABASE, WARN_DATABASE
from .pilot_health import (
    ISSUE_HELP,
    horizon_explanation,
    local_time,
    refresh_explanation,
    report,
    safe_label,
)
from .seat_incidents import classification
from .seat_providers import cinema_name
from .settings import Settings

RETRY_MS = 15 * 60_000
MAX_DELIVERIES = 4
DELIVERY_START_BUDGET_SECONDS = 30  # Leave headroom within the60s oneshot limit.


def format_alert_message(issue: str, data: dict[str, Any]) -> str:
    # Plain text: provider titles/underscores must not break Telegram Markdown.
    lines = [f"CINEMA PILOT: {issue}", ISSUE_HELP.get(issue, "Unknown issue")]
    if issue == "latest_refresh_failed_or_partial" and data.get("refresh", {}).get(
        "listing_uncertainty_only"
    ):
        lines = [
            "CINEMA PILOT: schedule listings need verification",
            "Current refreshes are saving updates; previously listed screenings are "
            "now absent from some responses.",
        ]
    if issue == "horizon_refresh_attention":
        return "\n".join([*lines, *horizon_explanation(data)])[:3500]
    if issue in {
        "schedule_refresh_stale",
        "latest_refresh_failed_or_partial",
        "schedule_refresh_stuck",
    }:
        return "\n".join([*lines, *refresh_explanation(data)])[:3500]
    if issue == "offsite_backup_attention":
        offsite = data.get("offsite_backup", {})
        lines.extend(
            [
                f"Status: {safe_label(offsite.get('status'))} | "
                f"phase: {safe_label(offsite.get('phase'))}",
                "Last verified cloud restore: "
                + local_time(offsite.get("last_success_ms")),
                f"Error: {safe_label(offsite.get('error_type', 'none'))}",
            ]
        )
    if issue == "database_size_warning":
        storage = data.get("storage", {})
        lines.extend(
            [
                f"Database: {storage.get('database_bytes', 0) / 1024**2:.1f} MiB "
                f"| warning: {WARN_DATABASE / 1024**2:.0f} MiB | "
                f"snapshot limit: {MAX_DATABASE / 1024**2:.0f} MiB",
                f"Disk free: {storage.get('disk_free_bytes', 0) / 1024**3:.1f} GiB",
                "Action: inspect metadata/schedule growth and retention; "
                "backups have not been disabled by this warning.",
            ]
        )
    if issue == "film_enrichment_attention":
        f = data.get("film_enrichment", {})
        lines.extend(
            [
                f"State: {f.get('status')} | age: {f.get('age_minutes')} minutes",
                "Error: "
                + str(f.get("error_type") or "no completion within expected interval"),
                "Movie metadata only; this warning does not mean "
                "seat collection failed.",
            ]
        )
    if issue == "ticket_prices_attention":
        prices = data.get("ticket_prices", {})
        lines.extend(
            [
                "Optional ticket prices only; schedule and seat collection are "
                "separate.",
                "Price worker heartbeat: " + local_time(prices.get("heartbeat_ms")),
                *[
                    f"Provider {p['provider']}: {p['failures']} transport/access "
                    f"failures; pause until {local_time(p['cooldown_until_ms'])}"
                    for p in prices.get("providers", [])
                ],
                *[
                    f"{cinema_name(e['cinema_id'])}: {e['reason']}\nBooking: "
                    f"{e['booking_url']}"
                    for e in prices.get("errors", [])
                ],
                "Inspect: sudo journalctl -u cinema-ticket-prices.service -n 20 "
                "--no-pager",
            ]
        )
    evidence = data.get("evidence", {})
    rows = (
        evidence.get("failed_attempts", [])
        if issue == "seat_errors_in_window"
        else evidence.get("problem_jobs", [])
    )
    if rows:
        lines.append(f"Records in report: {len(rows)} (showing up to 3)")
        for row in rows[:3]:
            title = safe_label(row.get("title", "Unknown"))[:180]
            lines.append(
                f"{cinema_name(row.get('cinema_id', 'kinoteka'))} | {title} | "
                f"screening {local_time(row.get('starts_at_ms'))} "
                f"| T{row.get('offset_minutes', 0):+d}m"
            )
            if "outcome" in row:
                lines.append(
                    f"Attempt {local_time(row.get('attempted_at_ms'))}: "
                    f"{row['outcome']} HTTP {row.get('http_status')}"
                )
    lines.extend(
        [
            "This is a rolling 24-hour report; historical errors may remain "
            "after later successes.",
            "Details: sudo cinema-pilot-status",
        ]
    )
    return "\n".join(lines)[:3500]


def format_resolved_message(issue: str, data: dict[str, Any]) -> str:
    if issue == "schedule_refresh_stale" and data.get("refresh", {}).get(
        "listing_uncertainty_only"
    ):
        return (
            "CINEMA PILOT: refresh status reclassified\n"
            "Recent batches are running and saving updates. Missing listings remain "
            "unresolved under the schedule-verification warning.\n"
            "This is not confirmation of cancellation, an empty programme, or new "
            "verification of the retained listings.\n"
            "Details: sudo cinema-pilot-status"
        )
    if issue == "horizon_refresh_attention":
        return "\n".join(
            [
                "CINEMA PILOT: future-date refresh condition cleared",
                *horizon_explanation(data),
            ]
        )[:3500]
    if issue in {
        "schedule_refresh_stale",
        "latest_refresh_failed_or_partial",
        "schedule_refresh_stuck",
    }:
        refresh = data["refresh"]
        latest = refresh.get("latest") or {}
        return (
            f"CINEMA PILOT: schedule condition cleared ({issue})\n"
            f"Latest run: {latest.get('status', 'missing')} at "
            + local_time(latest.get("finished_at_ms"))
            + "\nLast fully successful refresh: "
            + local_time(refresh.get("last_success_at_ms"))
            + "\nThis concerns movie schedules; seat checks are monitored separately."
        )
    if issue == "offsite_backup_attention":
        return (
            "CINEMA PILOT: offsite backup condition cleared\n"
            "Last verified cloud upload/restore: "
            + local_time(data.get("offsite_backup", {}).get("last_success_ms"))
            + "\nDetails: sudo cinema-pilot-status"
        )
    return (
        f"CINEMA PILOT: condition cleared\n{issue} is no longer present in "
        f"the health report.\n"
        "For historical issues this may mean the affected records left the "
        "24-hour window, "
        "not that a new successful request was observed.\nDetails: sudo "
        "cinema-pilot-status"
    )


def send_telegram(message: str, settings: Settings) -> tuple[bool, str | None]:
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        return False, "not_configured"
    try:
        response = httpx.post(
            f"https://api.telegram.org/bot{settings.telegram_bot_token}/sendMessage",
            json={"chat_id": settings.telegram_chat_id, "text": message},
            timeout=8.0,
            follow_redirects=False,
        )
        if response.status_code != 200:
            return False, f"http_{response.status_code}"
        if response.json().get("ok") is not True:
            return False, "telegram_rejected"
        return True, None
    except httpx.TimeoutException:
        return False, "timeout"
    except httpx.HTTPError:
        return False, "network_error"
    except (ValueError, AttributeError):
        return False, "invalid_response"


def health_report(path: Path, now: int) -> dict[str, Any]:
    # Retry the read before any alert-state changes or outbound messages.
    for attempt in range(3):
        try:
            return report(path, now, hours=24)
        except OperationalError as error:
            code = getattr(error.orig, "sqlite_errorcode", None)
            if (
                code is None
                or code & 255 not in {sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED}
                or attempt == 2
            ):
                raise
            print(json.dumps({
                "event": "alert_report_lock_retry",
                "attempt": attempt + 1,
                "sqlite_errorcode": code,
            }), flush=True)
            sleep(attempt + 1)
    raise AssertionError("Unreachable")


def evaluate_alerts(path: Path, now: int, settings: Settings) -> None:
    from .notification_text import screening_message, service_message, summary_line

    started = monotonic()
    data = {
        "generated_at": datetime.fromtimestamp(now / 1000, UTC).isoformat(),
        **health_report(path, now),
    }
    # Delivery health cannot recursively generate its own delivery alert.
    current = set(data["issues"]) - {
        "notification_delivery_pending",
        "seat_errors_in_window",
        "seat_incident_open",
    }
    if "jobs_with_stale_source" in current and not any(
        row.get("state") == "stale_source" and row.get("starts_at_ms", 0) >= now
        for row in data.get("evidence", {}).get("problem_jobs", [])
    ):
        current.remove("jobs_with_stale_source")
    screening_incidents = {i["fingerprint"]: i for i in data.get("seat_incidents", [])}
    states = {key: classification(i, now) for key, i in screening_incidents.items()}
    current.update(key for key, state in states.items() if state == "active")
    engine = database_engine(path, readonly=False)
    try:
        with engine.begin() as conn:
            require_schema(conn)
            previous = {
                r["fingerprint"]: dict(r)
                for r in conn.execute(
                    text(
                        "SELECT * FROM alert_state WHERE fingerprint NOT LIKE 'seat:%' "
                        "OR state NOT IN ('resolved','superseded') "
                        "OR fingerprint IN (SELECT value FROM json_each(:recent))"
                    ),
                    {"recent": json.dumps(list(states))},
                ).mappings()
            }
            # Retire the old aggregate; never call age-out a screening recovery.
            conn.execute(
                text(
                    "UPDATE alert_state SET state='superseded' "
                    "WHERE fingerprint='seat_errors_in_window'"
                )
            )
            previous.pop("seat_errors_in_window", None)
            for issue in sorted(current | previous.keys() | screening_incidents.keys()):
                old = previous.get(issue)
                if (
                    issue.startswith("seat:")
                    and old
                    and old["state"] in {"resolved", "superseded"}
                    and issue not in current
                ):
                    continue
                if issue.startswith("seat:") and issue not in states:
                    # Absence of evidence is never a successful observation.
                    conn.execute(
                        text(
                            "UPDATE alert_state SET state='verification_pending' "
                            "WHERE fingerprint=:fp"
                        ),
                        {"fp": issue},
                    )
                    continue
                active = issue in current
                state = old["state"] if old else "resolved"
                evidence = json.loads(old["evidence"] or "{}") if old else {}
                if active:
                    if state in {
                        "resolved",
                        "pending_resolved",
                        "verification_pending",
                    }:
                        state = "pending_open"
                        evidence = {}
                    elif state == "open" and old and old["last_notified_ms"] == 0:
                        # Repair legacy records incorrectly marked open after fa
                        state = "pending_open"
                elif state in {"open", "pending_open", "verification_pending"}:
                    state = "pending_resolved"
                    evidence = {}
                    if (
                        not issue.startswith("seat:")
                        and old
                        and old["last_notified_ms"] < old["first_seen_ms"]
                    ):
                        # A service condition cleared before its opening was delivered.
                        # Keep its record, without sending a confusing unseen recovery.
                        state = "resolved"
                if issue in screening_incidents:
                    incident = screening_incidents[issue]
                    kind = states[issue]
                    if kind == "retry_pending":
                        state = (
                            "open"
                            if old and old["last_notified_ms"]
                            else "verification_pending"
                        )
                    elif kind == "verification_pending":
                        state = "verification_pending"
                    elif kind == "recovered":
                        if not old or not old["last_notified_ms"]:
                            state = "resolved"
                    elif kind != "active":
                        state = "resolved"
                        evidence["resolution"] = (
                            "external_ticketing"
                            if kind == "tracking_excluded"
                            else kind
                        )
                    if state == "resolved" and not old and kind == "recovered":
                        # Raw observations retain the complete episode.
                        continue
                    evidence["screening_incident"] = incident
                transition = old is None or state != old["state"]
                if state in {"pending_open", "pending_resolved"}:
                    if transition or "queued_at_ms" not in evidence:
                        evidence["queued_at_ms"] = now
                # Evidence refreshed each evaluation; preserve delivery attempt
                evidence.update({"report_issues": sorted(current)})
                conn.execute(
                    text(
                        "INSERT INTO alert_state (fingerprint,state,"
                        "first_seen_ms,last_seen_ms,"
                        "last_notified_ms,suppress_until_ms,impact,evidence) "
                        "VALUES (:fp,:state,:first,:now,:notified,:retry,"
                        ":impact,:evidence) "
                        "ON CONFLICT(fingerprint) DO UPDATE SET state=excluded.state, "
                        "first_seen_ms=excluded.first_seen_ms,"
                        "last_seen_ms=excluded.last_seen_ms, "
                        "suppress_until_ms=excluded.suppress_until_ms,"
                        "evidence=excluded.evidence"
                    ),
                    {
                        "fp": issue,
                        "state": state,
                        "now": now,
                        "first": now
                        if active and transition and state == "pending_open"
                        else (old["first_seen_ms"] if old else now),
                        "notified": old["last_notified_ms"] if old else 0,
                        "retry": (
                            None
                            if transition or old is None
                            else old["suppress_until_ms"]
                        ),
                        "impact": ISSUE_HELP.get(issue, ""),
                        "evidence": json.dumps(evidence),
                    },
                )
            pending = [
                dict(r)
                for r in conn.execute(
                    text(
                        "SELECT * FROM alert_state WHERE state IN "
                        "('pending_open','pending_resolved') "
                        "AND (suppress_until_ms IS NULL OR suppress_until_ms <= :now) "
                        "ORDER BY CASE "
                        "WHEN fingerprint NOT LIKE 'seat:%' "
                        "AND state='pending_open' THEN 0 "
                        "WHEN state='pending_open' AND "
                        "json_extract(evidence,'$.screening_incident.starts_at_ms')"
                        ">=:now THEN 1 "
                        "WHEN state='pending_resolved' THEN 2 ELSE 3 END, "
                        "first_seen_ms,fingerprint LIMIT :limit"
                    ),
                    {"now": now, "limit": MAX_DELIVERIES},
                ).mappings()
            ]
        for item in pending:
            if monotonic() - started >= DELIVERY_START_BUDGET_SECONDS:
                break  # Remaining messages stay queued; no false send failure.
            opening = item["state"] == "pending_open"
            message = service_message(item["fingerprint"], data, resolved=not opening)
            incident = json.loads(item["evidence"]).get("screening_incident")
            if incident:
                message = screening_message(incident)
            message += "\n\n" + summary_line(data)
            success, error = send_telegram(message, settings)
            evidence = json.loads(item["evidence"])
            evidence["delivery"] = {
                "attempted_at_ms": now,
                "error": error,
                "attempts": evidence.get("delivery", {}).get("attempts", 0) + 1,
            }
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "UPDATE alert_state SET state=:state,"
                        "last_notified_ms=:notified,"
                        "suppress_until_ms=:retry,evidence=:evidence "
                        "WHERE fingerprint=:fp AND state=:expected AND "
                        "last_seen_ms=:now"
                    ),
                    {
                        "state": ("open" if opening else "resolved")
                        if success
                        else item["state"],
                        "notified": now if success else item["last_notified_ms"],
                        "retry": None if success else now + RETRY_MS,
                        "evidence": json.dumps(evidence),
                        "fp": item["fingerprint"],
                        "expected": item["state"],
                        "now": now,
                    },
                )
            print(
                json.dumps(
                    {
                        "event": "notification_delivery",
                        "issue": item["fingerprint"],
                        "transition": "open" if opening else "cleared",
                        "delivered": success,
                        "error": error,
                    }
                ),
                flush=True,
            )
    finally:
        engine.dispose()


def main() -> None:
    settings = Settings.from_environment()
    try:
        # OS releases this lock on crashes. All operational invocations use this CLI.
        fcntl = importlib.import_module("fcntl")
        with settings.database_path.with_suffix(".alerts.lock").open("a") as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                print(json.dumps({"event": "alert_evaluation_already_running"}))
                return
            evaluator_record(settings.database_path, "started")
            evaluate_alerts(
                settings.database_path,
                int(datetime.now(UTC).timestamp() * 1000),
                settings,
            )
            evaluator_record(settings.database_path, "success")
    except Exception as error:
        try:
            evaluator_record(settings.database_path, "failed")
        except Exception:
            pass  # Journald still records the failure if history is unavailable.
        # Never put raw exceptions, URLs or credentials into logs or Telegram.
        print(
            json.dumps(
                {"event": "alert_evaluation_failed", "error_type": type(error).__name__}
            ),
            flush=True,
        )
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
