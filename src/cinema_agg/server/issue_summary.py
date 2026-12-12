"""Current incident totals shared by terminal reports and notifications."""

import json
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from .seat_providers import cinema_name


def label(value: object, limit: int = 90) -> str:
    return " ".join(str(value).split())[:limit]


def current_issue_summary(data: dict[str, Any]) -> list[str]:
    generated = datetime.fromisoformat(data["generated_at"])
    now = int(generated.timestamp() * 1000)
    active = []
    for incident in data.get("seat_incidents", []):
        if any(
            incident.get(key)
            for key in (
                "recovery",
                "expected_cutoff",
                "schedule_changed",
                "verification_pending",
                "tracking_excluded",
                "retry_pending",
            )
        ):
            continue
        # A passed screening cannot regain its missing snapshot. Keep it in
        # detailed history, not the current actionable screening count.
        if incident["starts_at_ms"] >= now:
            active.append(incident)
    services = [
        issue
        for issue in data.get("issues", [])
        if issue
        not in {"seat_incident_open", "seat_errors_in_window", "missed_jobs_in_window"}
    ]
    if "jobs_with_stale_source" in services and not any(
        row.get("state") == "stale_source" and row.get("starts_at_ms", 0) >= now
        for row in data.get("evidence", {}).get("problem_jobs", [])
    ):
        services.remove("jobs_with_stale_source")
    active.sort(key=lambda item: (item["starts_at_ms"], item["cinema_id"]))
    lines = [
        "CURRENT OPEN ISSUES — "
        + generated.astimezone(ZoneInfo("Europe/Warsaw")).strftime(
            "%Y-%m-%d %H:%M:%S %Z"
        ),
        f"Current unresolved upcoming screenings: {len(active)} | "
        f"service issues: {len(services)}",
    ]
    if not active and not services:
        lines.append("No current unresolved screening or service issues detected.")
    for issue in services[:3]:
        lines.append("Service: " + label(issue.replace("_", " ")))
    if len(services) > 3:
        lines.append(f"Plus {len(services) - 3} other service issues.")
    for incident in active[:3]:
        try:
            diagnostics = json.loads(incident.get("last_diagnostics_json") or "{}")
        except (TypeError, ValueError):
            diagnostics = {}
        reason = diagnostics.get("reason") or incident.get("last_outcome", "unknown")
        lines.append(
            f"{cinema_name(incident['cinema_id'])} — {label(incident['title'], 65)}: "
            + label(reason, 85)
        )
    if len(active) > 3:
        lines.append(f"Plus {len(active) - 3} other screening incidents.")
    pending = sum(
        bool(i.get("verification_pending")) and i["starts_at_ms"] >= now
        for i in data.get("seat_incidents", [])
    )
    if pending:
        lines.append(f"Screenings awaiting schedule verification: {pending}")
    queue = data.get("notification_queue", {})
    if queue.get("queued"):
        lines.append(
            f"Queued notifications: {queue['queued']} | "
            f"failed deliveries: {queue.get('failed_deliveries', 0)}"
        )
    lines.append("Details: sudo cinema-pilot-status")
    return lines


def append_issue_summary(message: str, data: dict[str, Any]) -> str:
    # Telegram uses UTF-16 code units for its 4096-character limit.
    footer = "\n\n" + "\n".join(current_issue_summary(data))
    budget = 4000 - len(footer.encode("utf-16-le")) // 2
    encoded = message.encode("utf-16-le")
    body = encoded[: max(0, budget - 1) * 2].decode("utf-16-le", errors="ignore")
    if body != message:
        body += "…"
    return body + footer
