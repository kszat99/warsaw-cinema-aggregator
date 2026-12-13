"""Read-only multi-cinema pilot health report; never calls a cinema or changes jobs."""

import argparse
import json
import shutil
import sqlite3
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import text

from .backups import candidates, capacity_advisory
from .database import database_engine, require_schema
from .discovery import health as discovery_health
from .film_enrichment import metadata_health
from .heartbeat import evaluator_health, latest_heartbeat
from .horizon import horizon_health
from .issue_summary import current_issue_summary
from .offsite import MAX_DATABASE, WARN_DATABASE
from .offsite import health as offsite_health
from .ratings import health as ratings_health
from .refresh_health import listing_uncertainty_only
from .schedule_sources import (
    CONFIRMED_CLOSED,
    SCHEDULE_CINEMAS,
    SUCCESSFUL_OUTCOMES,
    VERIFIED_OUTCOMES,
)
from .seat_incidents import classify_saved_availability, incidents
from .seat_providers import NAMES, cinema_name
from .settings import Settings
from .ticket_prices import health as prices_health

MINUTE = 60_000


def backup_health(folder: Path, now: int) -> dict[str, Any]:
    files = candidates(folder)
    if not files:
        return {"status": "missing", "age_minutes": None}
    latest = max(files, key=lambda p: (p.stat().st_mtime_ns, p.name))
    age = (now - int(latest.stat().st_mtime * 1000)) / MINUTE
    try:
        with sqlite3.connect(latest.resolve().as_uri() + "?mode=ro", uri=True) as db:
            valid = db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
            db.execute("SELECT id FROM seat_observations LIMIT 0")
    except sqlite3.Error:
        valid = False
    return {
        "status": "invalid" if not valid else "stale" if age > 26 * 60 else "ok",
        "age_minutes": round(age, 1),
        "file": latest.name,
        "scope": "Local backup only; quick_check does not prove offsite recovery",
    }


def report(path: Path, now: int, hours: int = 24) -> dict[str, Any]:
    started = time.monotonic()
    engine = database_engine(path, readonly=True)
    since = now - hours * 60 * MINUTE
    try:
        with engine.begin() as db:
            retention_row = (
                db.execute(text("SELECT * FROM retention_status WHERE id=1"))
                .mappings()
                .first()
            )
            retention = dict(retention_row) if retention_row else None
            require_schema(db)
            if retention is not None:
                from .retention import backlog

                retention.update(backlog(engine, now))
            seat_incidents = incidents(db, now, since=since)
            delivery = [
                dict(row)
                for row in db.execute(
                    text(
                        "SELECT fingerprint,state,last_notified_ms FROM alert_state "
                        "WHERE state NOT IN ('resolved','superseded') "
                        "ORDER BY fingerprint"
                    )
                ).mappings()
            ]
            worker = dict(
                db.execute(
                    text(
                        "SELECT heartbeat_ms,cooldown_until_ms FROM "
                        "seat_worker_status WHERE id=1"
                    )
                )
                .mappings()
                .one()
            )
            providers = [
                dict(row)
                for row in db.execute(
                    text("SELECT * FROM seat_provider_status ORDER BY provider")
                ).mappings()
            ]
            pending_by_cinema = dict(
                db.execute(
                    text(
                        "SELECT cinema_id,count(*) FROM seat_jobs WHERE "
                        "state='pending' "
                        "AND coalesce(retry_at_ms,due_at_ms)>:now GROUP BY cinema_id"
                    ),
                    {"now": now},
                )
                .tuples()
                .all()
            )
            latest_row = (
                db.execute(
                    text(
                        "SELECT * FROM fetch_runs WHERE planned_scopes>=:full "
                        "OR NOT EXISTS (SELECT 1 FROM fetch_runs "
                        "WHERE planned_scopes>=:full) "
                        "ORDER BY started_at_ms DESC LIMIT 1"
                    ),
                    {"full": 2 * len(SCHEDULE_CINEMAS)},
                )
                .mappings()
                .first()
            )
            latest = dict(latest_row) if latest_row is not None else None
            prior_batch = latest
            completed_scopes = []
            if latest and latest["status"] == "running":
                prior = (
                    db.execute(
                        text(
                            "SELECT * FROM fetch_runs WHERE status!='running' "
                            "AND planned_scopes>=:full ORDER BY started_at_ms DESC "
                            "LIMIT 1"
                        ),
                        {"full": 2 * len(SCHEDULE_CINEMAS)},
                    )
                    .mappings()
                    .first()
                )
                prior_batch = dict(prior) if prior else None
                if prior_batch:
                    completed_scopes = [
                        dict(r)
                        for r in db.execute(
                            text("SELECT * FROM fetch_results WHERE run_id=:id"),
                            {"id": prior_batch["id"]},
                        ).mappings()
                    ]
            success = db.execute(
                text(
                    "SELECT max(r.finished_at_ms) FROM fetch_runs r "
                    "WHERE (r.planned_scopes>=:full OR NOT EXISTS "
                    "(SELECT 1 FROM fetch_runs WHERE planned_scopes>=:full)) "
                    "AND (status='complete' "
                    "OR (status='partial' AND r.planned_scopes=(SELECT count(*) FROM "
                    "fetch_results f WHERE f.run_id=r.id) AND EXISTS (SELECT 1 FROM "
                    "fetch_results f WHERE f.run_id=r.id AND f.outcome IN "
                    "('accepted','confirmed_closed')) "
                    "AND NOT EXISTS (SELECT 1 FROM fetch_results f WHERE f.run_id=r.id "
                    "AND NOT (f.outcome IN "
                    "('accepted','confirmed_closed','day_elapsed_retained') OR "
                    "(f.outcome='empty_unconfirmed' AND f.previous_count=0)))))"
                ),
                {"full": 2 * len(SCHEDULE_CINEMAS)},
            ).scalar()
            scopes = (
                []
                if latest is None
                else [
                    dict(row)
                    for row in db.execute(
                        text(
                            "SELECT "
                            "cinema_id,target_date,outcome,count,"
                            "previous_count,previous_upcoming,"
                            "fetched_upcoming,error_type "
                            "FROM fetch_results WHERE run_id=:id ORDER BY "
                            "cinema_id,target_date"
                        ),
                        {"id": latest["id"]},
                    ).mappings()
                ]
            )
            if latest and latest["status"] == "partial" and latest["finished_at_ms"]:
                for scope in scopes:
                    if scope["outcome"] in SUCCESSFUL_OUTCOMES or (
                        scope["outcome"] == "empty_unconfirmed"
                        and scope["previous_count"] == 0
                    ):
                        continue
                    repair = (
                        db.execute(
                            text(
                                "SELECT r.id,r.finished_at_ms,f.count,f.outcome "
                                "FROM fetch_results f "
                                "JOIN fetch_runs r ON r.id=f.run_id "
                                "WHERE f.cinema_id=:cinema AND f.target_date=:day "
                                "AND f.outcome IN ('accepted','confirmed_closed') AND "
                                "r.status='complete' "
                                "AND r.snapshot_id IS NOT NULL "
                                "AND r.finished_at_ms>=:finished "
                                "AND f.observed_at_ms>=:finished "
                                "ORDER BY r.finished_at_ms DESC LIMIT 1"
                            ),
                            {
                                "cinema": scope["cinema_id"],
                                "day": scope["target_date"],
                                "finished": latest["finished_at_ms"],
                            },
                        )
                        .mappings()
                        .first()
                    )
                    if repair:
                        scope.update(
                            original_outcome=scope["outcome"],
                            outcome=repair["outcome"],
                            count=repair["count"],
                            repaired_at_ms=repair["finished_at_ms"],
                            repair_run_id=repair["id"],
                        )
                    elif scope["outcome"] == "empty_unconfirmed":
                        history = db.execute(
                            text(
                                "SELECT count(*),min(observed_at_ms) FROM "
                                "fetch_results "
                                "WHERE cinema_id=:cinema AND target_date=:day "
                                "AND outcome='empty_unconfirmed' AND "
                                "observed_at_ms>=:since"
                            ),
                            {
                                "cinema": scope["cinema_id"],
                                "day": scope["target_date"],
                                "since": now - 3 * 86400000,
                            },
                        ).one()
                        scope.update(
                            empty_responses_3days=history[0],
                            first_empty_at_ms=history[1],
                        )
                if (
                    len(scopes) == latest["planned_scopes"]
                    and all(
                        s["outcome"] in SUCCESSFUL_OUTCOMES
                        or (
                            s["outcome"] == "empty_unconfirmed"
                            and s["previous_count"] == 0
                        )
                        for s in scopes
                    )
                    and any(s["outcome"] in VERIFIED_OUTCOMES for s in scopes)
                ):
                    latest.update(
                        status="complete_after_repair", original_status="partial"
                    )
                    # Keep the original cohort age; a targeted repair cannot
                    # make the other cinema/date observations younger.
                    success = max(success or 0, latest["finished_at_ms"])
            # Window by due time; diagnostics/future jobs never inflate coverage.
            jobs = [
                dict(row)
                for row in db.execute(
                    text(
                        "SELECT j.id,j.provider,j.cinema_id,j.title,j.starts_at_ms,"
                        "j.offset_minutes,j.purpose,j.retry_at_ms, "
                        "j.state,j.due_at_ms,j.deadline_ms,j.source_observed_ms, "
                        "EXISTS(SELECT 1 FROM seat_tracking_exclusions x "
                        "WHERE x.cinema_id=j.cinema_id "
                        "AND x.provider_cinema=j.provider_cinema "
                        "AND x.cinema_event=j.cinema_event "
                        "AND x.starts_at_ms=j.starts_at_ms "
                        "AND x.verified_at_ms<=:now) AS tracking_excluded, "
                        "min(CASE WHEN o.outcome='success' THEN "
                        "o.attempted_at_ms END) AS success_at, "
                        "max(CASE WHEN o.outcome='availability_only' "
                        "THEN 1 ELSE 0 END) AS availability_only, "
                        "max(CASE WHEN o.outcome='closed' THEN 1 ELSE 0 "
                        "END) AS closed, "
                        "min(o.attempted_at_ms) AS first_attempt, "
                        "max(o.attempted_at_ms) AS last_attempt "
                        "FROM seat_jobs j LEFT JOIN seat_observations o ON "
                        "o.job_id=j.id "
                        "WHERE j.purpose='scheduled' AND j.due_at_ms BETWEEN "
                        ":since AND :now "
                        "GROUP BY j.id ORDER BY j.due_at_ms,j.id"
                    ),
                    {"since": since, "now": now},
                ).mappings()
            ]
            outcomes = dict(
                db.execute(
                    text(
                        "SELECT o.outcome,count(*) FROM seat_observations o "
                        "JOIN seat_jobs j ON j.id=o.job_id WHERE j.purpose='scheduled' "
                        "AND o.attempted_at_ms BETWEEN :since AND :now GROUP "
                        "BY o.outcome"
                    ),
                    {"since": since, "now": now},
                )
                .tuples()
                .all()
            )
            pending = db.execute(
                text(
                    "SELECT count(*) FROM seat_jobs WHERE state='pending' AND "
                    "coalesce(retry_at_ms,due_at_ms)>:now"
                ),
                {"now": now},
            ).scalar_one()
            attempts = [
                dict(row)
                for row in db.execute(
                    text(
                        "SELECT j.id AS job_id,j.provider,j.cinema_id,"
                        "j.title,j.starts_at_ms,"
                        "j.offset_minutes,j.retry_at_ms, "
                        "(SELECT count(*) FROM seat_observations r "
                        "WHERE r.job_id=j.id) AS attempt_count, "
                        "j.purpose,j.state,j.due_at_ms,j.deadline_ms,o.id "
                        "AS attempt_id, "
                        "o.attempted_at_ms,o.finished_at_ms,o.outcome,o.http_status, "
                        "o.diagnostics_json, "
                        "o.available,o.unavailable,o.capacity FROM seat_observations o "
                        "JOIN seat_jobs j ON j.id=o.job_id "
                        "WHERE o.attempted_at_ms BETWEEN :since AND :now "
                        "ORDER BY o.attempted_at_ms DESC,o.id"
                    ),
                    {"since": since, "now": now},
                ).mappings()
            ]
            upcoming = [
                dict(row)
                for row in db.execute(
                    text(
                        "SELECT id,provider,cinema_id,title,starts_at_ms,"
                        "due_at_ms,offset_minutes,purpose,retry_at_ms "
                        "FROM seat_jobs WHERE state='pending' AND "
                        "coalesce(retry_at_ms,due_at_ms)>:now "
                        "ORDER BY coalesce(retry_at_ms,due_at_ms),id LIMIT 3"
                    ),
                    {"now": now},
                ).mappings()
            ]
            last_finished = db.execute(
                text("SELECT max(finished_at_ms) FROM seat_observations")
            ).scalar()
            notifications = [
                dict(row)
                for row in db.execute(
                    text(
                        "SELECT fingerprint,state,first_seen_ms,last_notified_ms,"
                        "suppress_until_ms,evidence "
                        "FROM alert_state WHERE state IN ('pending_open',"
                        "'pending_resolved') "
                        "OR (state='open' AND last_notified_ms=0) ORDER BY fingerprint"
                    )
                ).mappings()
            ]
    finally:
        engine.dispose()
    read_ms = round((time.monotonic() - started) * 1000, 1)
    # Decode retained evidence only after releasing the read transaction.
    for notification in notifications:
        evidence = json.loads(notification.pop("evidence") or "{}")
        notification["delivery"] = evidence.get("delivery", {})
        notification["queued_at_ms"] = evidence.get("queued_at_ms")
    delivery_failures = sum(bool(n["delivery"].get("error")) for n in notifications)
    queue_oldest = min(
        (n["queued_at_ms"] for n in notifications if type(n["queued_at_ms"]) is int),
        default=None,
    )
    excluded = {
        "superseded",
        "identity_conflict",
        "cutoff_skipped",
        "external_ticketing",
    }
    excluded_jobs = {
        j
        for i in seat_incidents
        if i.get("tracking_excluded")
        for j in i["failed_job_ids"]
    }
    by_attempt = {
        attempt_id: incident
        for incident in seat_incidents
        for attempt_id in incident["failed_attempt_ids"]
    }
    for attempt_row in attempts:
        attempt_row.update(classify_saved_availability(attempt_row))
        incident = by_attempt.get(attempt_row["attempt_id"])
        if incident:
            for flag in (
                "schedule_changed",
                "verification_pending",
                "tracking_excluded",
            ):
                attempt_row[flag] = incident.get(flag, False)
            if incident.get("expected_cutoff"):
                attempt_row["expected_cutoff"] = True
            attempt_row["later_recovery"] = incident["recovery"]
    raw_outcomes = outcomes
    outcomes = dict(
        Counter(
            a["outcome"]
            for a in attempts
            if a["purpose"] == "scheduled" and not a.get("tracking_excluded")
        )
    )
    eligible = [
        j
        for j in jobs
        if j["state"] not in excluded
        and j["id"] not in excluded_jobs
        and not j["tracking_excluded"]
    ]
    settled = [j for j in eligible if j["deadline_ms"] < now]
    countable = [
        j for j in settled if not j["availability_only"] or j["success_at"] is not None
    ]
    availability_only_jobs = len(settled) - len(countable)
    completed = sum(j["success_at"] is not None for j in countable)
    overdue = sum(
        j["state"] in {"pending", "running"} and j["deadline_ms"] < now
        for j in eligible
    )
    delays = [
        max(0, (j["last_attempt"] - j["due_at_ms"]) / 1000)
        for j in eligible
        if j["first_attempt"] is not None
    ]
    heartbeat_age = (
        None
        if worker["heartbeat_ms"] is None
        else (now - worker["heartbeat_ms"]) / 1000
    )
    refresh_age = None if success is None else (now - success) / MINUTE
    backup = backup_health(path.parent / "backups", now)
    disk = shutil.disk_usage(path.parent)
    backup_files = candidates(path.parent / "backups")
    archives = [
        p
        for p in (path.parent / "backups").glob("backup-*.sqlite3.gz")
        if p.is_file() and not p.is_symlink()
    ]
    managed_archives = [
        p
        for p in (path.parent / "backups").glob("managed-backup-*.sqlite3.gz")
        if p.is_file() and not p.is_symlink()
    ]
    backup_stats = {}
    for candidate in [*backup_files, *archives, *managed_archives]:
        try:
            backup_stats[candidate] = candidate.stat()
        except FileNotFoundError:
            pass  # Compression/retention can rename files during this read.
    storage = {
        "database_bytes": path.stat().st_size,
        "backup_bytes": sum(stat.st_size for stat in backup_stats.values()),
        "managed_archive_bytes": sum(
            backup_stats[p].st_size for p in managed_archives if p in backup_stats
        ),
        "managed_archives": len(managed_archives),
        "rollback_archive_bytes": sum(
            backup_stats[p].st_size for p in archives if p in backup_stats
        ),
        "rollback_archives": len(archives),
        "backup_files": len(backup_files),
        "disk_free_bytes": disk.free,
        "disk_total_bytes": disk.total,
    }
    storage.update(
        capacity_advisory(
            storage["backup_bytes"],
            max(
                (int(stat.st_mtime * 1000) for stat in backup_stats.values()), default=0
            ),
            now,
        )
    )
    heartbeat = latest_heartbeat(path, now)
    evaluator = evaluator_health(path, now)
    offsite = offsite_health(path, now)
    horizon = horizon_health(path, now)
    films = metadata_health(path, now)
    ratings = ratings_health(path, now)
    prices = prices_health(path, now)
    discovery = discovery_health(path, now)
    issues = []
    if discovery["status"] == "attention":
        issues.append("discovery_attention")
    if ratings["status"] == "attention":
        issues.append("ratings_enrichment_attention")
    if prices["status"] == "attention":
        issues.append("ticket_prices_attention")
    if retention and (
        retention["status"] == "failed"
        or now - retention["finished_at_ms"] > 3 * 60 * MINUTE
        or (
            retention.get("oldest_pending_ms") is not None
            and now - retention["oldest_pending_ms"] > 54 * 60 * MINUTE
        )
    ):
        issues.append("snapshot_retention_attention")
    if films["status"] not in {"not_started", "running", "complete"} or (
        films["status"] == "running" and films.get("previous_problem")
    ):
        issues.append("film_enrichment_attention")
    if horizon["status"] not in {"not_configured", "running", "complete"} or (
        horizon["status"] == "running" and horizon.get("previous_problem")
    ):
        issues.append("horizon_refresh_attention")
    if evaluator and evaluator["status"] != "success":
        issues.append("alert_evaluator_failed_or_stale")
    if offsite["status"] not in {"ok", "not_configured"}:
        issues.append("offsite_backup_attention")
    if disk.free < max(1024**3, disk.total * 0.15):
        issues.append("disk_space_low")
    if storage["database_bytes"] >= WARN_DATABASE:
        issues.append("database_size_warning")
    # Account for managed backups and protected deployment rollback archives.
    if storage["backup_storage_warning"]:
        issues.append("backup_storage_budget")
    if heartbeat and (
        heartbeat["outcome"] != "acknowledged"
        or now - heartbeat["attempted_ms"] > 25 * MINUTE
    ):
        issues.append("external_heartbeat_failed_or_stale")
    counts = Counter(i["classification"] for i in seat_incidents)
    if counts["active"]:
        issues.append("seat_incident_open")
    if delivery_failures:
        issues.append("notification_delivery_pending")
    elif queue_oldest is not None and now - queue_oldest > 60 * MINUTE:
        issues.append("notification_backlog_stale")
    if heartbeat_age is None or heartbeat_age > 120:
        issues.append("worker_heartbeat_stale")
    assessed = prior_batch if latest and latest["status"] == "running" else latest
    assessment_scopes = (
        completed_scopes if latest and latest["status"] == "running" else scopes
    )
    uncertain_listings = listing_uncertainty_only(assessed, assessment_scopes, now)
    if (refresh_age is None or refresh_age > 7 * 60) and not uncertain_listings:
        issues.append("schedule_refresh_stale")
    informational_partial = bool(
        assessed
        and assessed["status"] == "partial"
        and len(assessment_scopes) == assessed.get("planned_scopes")
        and any(s["outcome"] in VERIFIED_OUTCOMES for s in assessment_scopes)
        and all(
            s["outcome"] in SUCCESSFUL_OUTCOMES
            or (s["outcome"] == "empty_unconfirmed" and s["previous_count"] == 0)
            for s in assessment_scopes
        )
    )
    if (
        assessed
        and assessed["status"] not in {"complete", "complete_after_repair", "running"}
        and not informational_partial
        and not uncertain_listings
    ):
        issues.append("latest_refresh_failed_or_partial")
    if uncertain_listings:
        issues.append("schedule_listing_uncertainty")
    if (
        latest
        and latest["status"] == "running"
        and now - latest["started_at_ms"]
        > max(25 * MINUTE, (latest.get("planned_scopes") or 0) * 45_000 + 2 * MINUTE)
    ):
        issues.append("schedule_refresh_stuck")
    if overdue:
        issues.append("overdue_unfinished_jobs")
    if any(p["cooldown_until_ms"] > now + MINUTE for p in providers):
        issues.append("provider_cooldown")
    if backup["status"] != "ok":
        issues.append("backup_" + backup["status"])
    failures = {
        k: v
        for k, v in outcomes.items()
        if k
        not in {
            "success",
            "availability_only",
            "running",
            "closed",
            "sales_unavailable",
            "listing_absent",
        }
    }
    unresolved_missing = any(
        a["outcome"] == "screening_missing"
        and not a.get("schedule_changed")
        and not a.get("verification_pending")
        for a in attempts
    )
    failures.pop("screening_missing", None)
    history_issues = []
    if failures or unresolved_missing:
        history_issues.append("seat_errors_in_window")
    missed = sum(j["state"] == "missed" for j in eligible)
    if missed:
        issues.append("missed_jobs_in_window")
    if any(j["state"] == "identity_conflict" for j in jobs):
        issues.append("screening_identity_conflict")
    stale_jobs = [j for j in eligible if j["state"] == "stale_source"]
    if any(j["starts_at_ms"] >= now for j in stale_jobs):
        issues.append("jobs_with_stale_source")
    elif stale_jobs:
        history_issues.append("jobs_with_stale_source")
    return {
        "providers": providers,
        "cinemas": [
            {
                "cinema_id": cid,
                "name": name,
                "successful_jobs": sum(
                    j["success_at"] is not None
                    for j in settled
                    if j["cinema_id"] == cid
                ),
                "windows_finished": sum(j["cinema_id"] == cid for j in countable),
                "availability_only_jobs": sum(
                    j["cinema_id"] == cid
                    and bool(j["availability_only"])
                    and j["success_at"] is None
                    for j in settled
                ),
                "closed_jobs": sum(
                    bool(j["closed"]) for j in settled if j["cinema_id"] == cid
                ),
                "missed": sum(
                    j["state"] == "missed" for j in eligible if j["cinema_id"] == cid
                ),
                "future_pending": pending_by_cinema.get(cid, 0),
            }
            for cid, name in NAMES.items()
        ],
        "generated_at": datetime.fromtimestamp(now / 1000, UTC).isoformat(),
        "window_hours": hours,
        "status": "attention" if issues else "ok",
        "issues": issues,
        "history_issues": history_issues,
        "incident_counts": dict(counts),
        "alert_delivery": delivery,
        "timings": {"primary_read_ms": read_ms},
        "notifications": notifications,
        "notification_queue": {
            "queued": len(notifications),
            "failed_deliveries": delivery_failures,
            "oldest_queued_at_ms": queue_oldest,
            "oldest_age_minutes": (now - queue_oldest) / MINUTE
            if queue_oldest is not None
            else None,
        },
        "storage": storage,
        "snapshot_retention": retention,
        "external_heartbeat": heartbeat,
        "raw_attempt_outcomes": raw_outcomes,
        "alert_evaluator": evaluator,
        "offsite_backup": offsite,
        "horizon": horizon,
        "film_enrichment": films,
        "ratings_enrichment": ratings,
        "ticket_prices": prices,
        "discovery": discovery,
        "seat_incidents": seat_incidents,
        "evidence": {
            "problem_jobs": [
                j
                for j in jobs
                if j["state"] in {"missed", "stale_source", "identity_conflict"}
                or (j["state"] in {"pending", "running"} and j["deadline_ms"] < now)
            ],
            "failed_attempts": [
                a
                for a in attempts
                if a["purpose"] == "scheduled"
                and a["outcome"]
                not in {
                    "success",
                    "availability_only",
                    "running",
                    "closed",
                    "sales_unavailable",
                    "listing_absent",
                }
            ],
            "availability_attempts": [
                a
                for a in attempts
                if a["purpose"] == "scheduled"
                and a["outcome"] in {"sales_unavailable", "listing_absent"}
            ],
            "recent_attempts": attempts[:5],
            "upcoming": upcoming,
        },
        "worker": {
            "heartbeat_age_seconds": heartbeat_age,
            "last_finished_at_ms": last_finished,
            "cooldown_until_ms": worker["cooldown_until_ms"],
        },
        "refresh": {
            "listing_uncertainty_only": uncertain_listings,
            "verification_scopes": assessment_scopes,
            "last_completed": assessed
            if assessed and assessed["status"] != "running"
            else None,
            "last_success_age_minutes": refresh_age,
            "last_success_at_ms": success,
            "latest": None if latest is None else dict(latest),
            "scopes": scopes,
        },
        "seats": {
            "due": len(eligible),
            "excluded": len(jobs) - len(eligible),
            "cutoff_skipped": sum(j["state"] == "cutoff_skipped" for j in jobs),
            "windows_finished": len(countable),
            "availability_only_jobs": availability_only_jobs,
            "successful_jobs": completed,
            "closed_jobs": sum(bool(j["closed"]) for j in settled),
            "coverage_percent": round(100 * completed / len(countable), 3)
            if countable
            else None,
            "missed": missed,
            "overdue_unfinished": overdue,
            "future_pending": pending,
            "max_start_delay_seconds": max(delays) if delays else None,
            "attempt_outcomes": outcomes,
        },
        "backup": backup,
    }


def local_time(value: int | None) -> str:
    if value is None or value == 0:
        return "never recorded"
    return datetime.fromtimestamp(value / 1000, ZoneInfo("Europe/Warsaw")).strftime(
        "%Y-%m-%d %H:%M:%S %Z"
    )


def safe_label(value: Any) -> str:
    # Provider strings must not inject terminal escapes or fake report lines.
    return "".join(char if char.isprintable() else " " for char in str(value))


def age(value: float | None) -> str:
    return "unknown" if value is None else f"{value:.1f}"


def job_lines(job: dict[str, Any], *, attempt: bool = False) -> list[str]:
    purpose = (
        "MANUAL DIAGNOSTIC"
        if job["purpose"] == "diagnostic"
        else (f"scheduled T{job['offset_minutes']:+d} minutes")
    )
    lines = [
        f"  {cinema_name(job.get('cinema_id', 'kinoteka'))} | "
        f"{safe_label(job['title'])}",
        f"    Screening: {local_time(job['starts_at_ms'])} | {purpose}",
        f"    Planned: {local_time(job['due_at_ms'])}",
    ]
    if attempt:
        actual = job["attempted_at_ms"]
        delay = (actual - job["due_at_ms"]) / 1000
        timing = (
            "manual check"
            if job["purpose"] == "diagnostic"
            else (
                f"within {(job['deadline_ms'] - job['due_at_ms']) / 1000:g}s allowance"
                if actual <= job["deadline_ms"]
                else "OUTSIDE allowance"
            )
        )
        lines.append(
            f"    Attempted: {local_time(actual)} | delay {delay:.1f}s ({timing})"
        )
        lines.append(
            f"    Finished: {local_time(job['finished_at_ms'])} | "
            f"Result: {safe_label(job['outcome'])} | HTTP: {job['http_status']}"
        )
        if job.get("diagnostics_json"):
            details = json.loads(job["diagnostics_json"])
            lines.append(
                "    Evidence: "
                + safe_label(str(details.get("phase", "unknown")))
                + " | "
                + safe_label(str(details.get("reason", "response captured")))
                + " | "
                + safe_label(str(details.get("path", "")))
            )
            if details.get("response_text"):
                lines.append(
                    "    Sanitized response text retained in SQLite diagnostics_json."
                )
        if job["available"] is not None:
            lines.append(
                f"    Seats: {job['available']} available / "
                f"{job['unavailable']} unavailable / {job['capacity']} capacity"
            )
        else:
            lines.append("    Seats: unknown (no valid counts from this attempt)")
        lines.append(f"    Job: {job['job_id']}")
        lines.append(f"    Attempt ID: {job['attempt_id']}")
        if job.get("retry_at_ms") is not None:
            if job["state"] == "pending":
                lines.append(
                    "    Retry waiting until: "
                    + local_time(job["retry_at_ms"])
                    + " (one retry maximum; original deadline still applies)"
                )
            elif job["state"] == "running":
                lines.append("    Retry in progress (one retry maximum).")
            elif job.get("attempt_count", 0) < 2:
                lines.append(
                    "    Retry not attempted: window/budget or source "
                    "no longer eligible."
                )
            else:
                lines.append(
                    "    Retry attempted; no additional automatic retry allowed."
                )
        elif job["outcome"] in {"network_error", "timeout"}:
            lines.append(
                "    Retry not scheduled: insufficient time or attempt not eligible."
            )
        if job.get("schedule_changed"):
            lines.append(
                "    SCHEDULE CHANGED: trusted refresh confirmed removal; "
                "alert resolved."
            )
        elif job.get("verification_pending"):
            lines.append(
                "    VERIFYING SCHEDULE: booking not found; targeted refresh queued."
            )
        elif job.get("expected_cutoff"):
            lines.append(
                "    EXPECTED CUTOFF: retired from alerts; prior pre-start counts "
                "were obtained. No later seat recovery is claimed."
            )
        elif "later_recovery" in job:
            recovery = job["later_recovery"]
            if recovery:
                kind = (
                    "retry of the same job"
                    if recovery["job_id"] == job["job_id"]
                    else f"separate scheduled T{recovery['offset_minutes']:+d}m check"
                )
                lines.append(
                    f"    RECOVERED: {local_time(recovery['attempted_at_ms'])} ({kind})"
                )
                lines.append(
                    f"    Later seats: {recovery['available']} available / "
                    f"{recovery['unavailable']} unavailable / "
                    f"{recovery['capacity']} capacity"
                    if recovery["outcome"] == "success"
                    else "    Later booking option displayed; seat counts not exposed."
                )
                lines.append(
                    "    Failed attempt retained; this window recovered via retry."
                    if recovery["job_id"] == job["job_id"]
                    else "    Original failed snapshot remains missing."
                )
            else:
                lines.append(
                    "    UNRESOLVED: no later successful scheduled check "
                    "for this screening."
                )
    else:
        actual = job.get("first_attempt")
        lines.append(
            "    Attempted: "
            + ("NEVER ATTEMPTED" if actual is None else local_time(actual))
        )
        lines.append(
            f"    State: {job['state']} | Deadline: {local_time(job['deadline_ms'])}"
        )
        if actual is None:
            lines.append(
                "    No seat counts. Why no attempt occurred was not recorded."
            )
        if actual is not None:
            lines.append(
                f"    First attempt delay: {(actual - job['due_at_ms']) / 1000:.1f}s"
            )
        if job["state"] == "stale_source":
            lines.append(
                f"    Source fetched: {local_time(job['source_observed_ms'])} "
                "| maximum source age 48 hours"
            )
        lines.append(f"    Job: {job['id']}")
    return lines


ISSUE_HELP = {
    "ticket_prices_attention": (
        "Optional ticket-price collector is stale or a price provider is paused. "
        "Schedule and seat collection are separate. Check "
        "cinema-ticket-prices.service."
    ),
    "ratings_enrichment_attention": (
        "Optional film ratings need attention: worker stale, provider "
        "cooldown/configuration, or active film data older than 48 hours. Screening "
        "and seat collection are separate. Check cinema-film-ratings service."
    ),
    "discovery_attention": (
        "Discovery lists need attention: worker stale or a list update failed/stale. "
        "Last-good lists are retained. Check cinema-discovery service; seat collection "
        "is separate."
    ),
    "schedule_listing_uncertainty": (
        "Schedule collection is running, but previously listed screenings are absent "
        "from a fresh response. Retained data is unconfirmed; this is not a stopped "
        "collector or proof of cancellation."
    ),
    "snapshot_retention_attention": (
        "Snapshot cleanup failed, has not run in 3 hours, or eligible bodies have "
        "waited over 6 hours. Seat history is preserved. Check: sudo journalctl -u "
        "cinema-snapshot-retention -n 30 --no-pager"
    ),
    "database_size_warning": f"Database reached the {WARN_DATABASE // 1024**2}MiB "
    "early-warning threshold. "
    f"Offsite snapshots remain allowed up to {MAX_DATABASE // 1024**2}MiB; review "
    "growth before reaching "
    "that limit. This is not a disk-full warning.",
    "film_enrichment_attention": "Movie enrichment failed, stuck or stale. "
    "Seat collection is separate; inspect "
    "sudo journalctl -u cinema-film-enrichment -n 30 --no-pager.",
    "horizon_refresh_attention": "Future-date refresh needs attention. Today/tomorrow "
    "refresh and seat collection are separate. Inspect horizon details below and "
    "sudo journalctl -u cinema-horizon -n 30 --no-pager.",
    "offsite_backup_attention": "Offsite backup failed, is stale/missing, or exceeds "
    "its storage warning. See offsite status and last verified restore below.",
    "disk_space_low": "Free disk is below 15% or 1 GiB. Review storage totals below; "
    "do not delete the live database to free space.",
    "backup_storage_budget": "Local backups and compressed rollback archives "
    "exceed the 6 GiB advisory budget after compression grace (8 GiB immediately). "
    "Review manual copies and retention; budget is a warning, not destructive pruning.",
    "external_heartbeat_failed_or_stale": "External heartbeat failed or is older "
    "than 25 minutes, or reported evaluator failure to Healthchecks. "
    "Inspect cinema-pilot-heartbeat and cinema-pilot-alerts logs.",
    "alert_evaluator_failed_or_stale": "Alert evaluation failed or has not completed "
    "successfully in 25 minutes. Independent heartbeat delivery may still work. "
    "Inspect sudo journalctl -u cinema-pilot-alerts -n 30 --no-pager.",
    "seat_incident_open": "A screening has unsuccessful checks "
    "(technical or availability) with no later success "
    "for the same event and start time. See unresolved incidents below.",
    "notification_delivery_pending": "Telegram messages are waiting for delivery. "
    "Delivery details follow; the alert timer retries failures every 15 minutes.",
    "notification_backlog_stale": "Notifications have been queued for over60minutes. "
    "This is delivery backlog, not proof Telegram or seat collection is down.",
    "worker_heartbeat_stale": "Worker heartbeat missing or older than 120s. "
    "Check: sudo journalctl -u cinema-seat-pilot -n 30 --no-pager",
    "schedule_refresh_stale": "Whole-batch schedule verification is over 7 hours old. "
    "Individual cinema/date updates may be newer; see affected scopes below. "
    "Check: sudo journalctl -u cinema-pilot-refresh -n 30 --no-pager",
    "latest_refresh_failed_or_partial": "Latest refresh did not complete successfully. "
    "See cinema/date outcomes below; retained schedules may be older.",
    "schedule_refresh_stuck": "Refresh exceeded its planned pacing budget "
    "(at least 25 minutes, or 45 seconds per scope plus two minutes). "
    "Inspect cinema-pilot-refresh logs.",
    "overdue_unfinished_jobs": "Checks passed their deadline but are unfinished. "
    "Affected jobs follow; inspect worker logs.",
    "provider_cooldown": "Requests paused by provider cooldown until the time below. "
    "Do not repeatedly retry the provider.",
    "backup_missing": "No local backup found. Inspect cinema-pilot-backup logs/timer.",
    "backup_invalid": "Newest local backup failed validation. "
    "Preserve older backups and inspect cinema-pilot-backup logs.",
    "backup_stale": "Newest local backup is over 26 hours old. "
    "Inspect cinema-pilot-backup logs/timer.",
    "seat_errors_in_window": "Scheduled attempts failed in this window. "
    "Each failure follows; these are not proof that ticket sales closed.",
    "missed_jobs_in_window": "Checks missed their allowed window. "
    "Each affected job follows. Historical misses do not prove a current outage.",
    "screening_identity_conflict": "Conflicting start times for a provider event. "
    "Affected jobs follow; validate the source schedule.",
    "jobs_with_stale_source": "Checks were skipped because their source schedule was "
    "too old. Inspect schedule refresh results.",
}


def horizon_explanation(data: dict[str, Any]) -> list[str]:
    h = data.get("horizon", {})
    if h.get("status", "not_configured") == "not_configured":
        return []
    lines = [
        f"Future-date refresh: {safe_label(h.get('status'))} | "
        f"phase {safe_label(h.get('phase'))}",
        f"Cinema/date responses: {h.get('attempted_scopes', 0)}/"
        f"{h.get('planned_scopes', 276)}; accepted at publication: "
        f"{h.get('accepted_scopes', 'pending')}",
        f"Last successful future refresh: {local_time(h.get('last_success_at_ms'))}",
    ]
    if h.get("started_at_ms"):
        lines.append("Started: " + local_time(h["started_at_ms"]))
    if h.get("status") in {"missing", "invalid"}:
        lines.append(
            "Cause: horizon status is missing or unreadable; check its service/timer."
        )
    if h.get("previous_problem") and h.get("status") == "running":
        lines.append(
            "Previous run needs attention; retry is in progress, not yet recovered."
        )
    if h.get("error_type"):
        lines.append("Cause: " + safe_label(h["error_type"]))
        if h["error_type"] == "KeyboardInterrupt":
            lines.append(
                "Service was stopped or timed out; previous live data retained."
            )
    unknown = h.get("outcomes", {}).get("empty_unconfirmed", 0)
    lines.append(
        f"Empty/unconfirmed responses: {unknown}; "
        "these do not prove no screenings exist."
    )
    for scope in h.get("scope_issues", []):
        lines.append(
            f"{cinema_name(scope['cinema_id'])} | {scope['target_date']} | "
            f"{scope['outcome']} | previous schedule retained "
            f"({scope.get('previous_count', 0)} rows)"
        )
        retry = h.get("scope_retries", {}).get(
            scope["cinema_id"] + "|" + scope["target_date"], {}
        )
        attempts = retry.get("attempts", 0)
        if attempts >= 3:
            lines.append(
                "  Targeted retries: 3/3 exhausted; awaiting next nightly batch."
            )
        elif attempts:
            lines.append(
                f"  Targeted retries: {attempts}/3; next eligible "
                + local_time(retry.get("next_at_ms"))
            )
        else:
            lines.append("  Targeted retries: 0/3; hourly retry timer will recheck.")
        if retry.get("error_type"):
            lines.append("  Last retry error: " + safe_label(retry["error_type"]))
    if h.get("scope_issues") and h.get("accepted_scopes"):
        lines.append(
            f"Only {len(h['scope_issues'])} previously known cinema/date scopes "
            "need attention. Accepted scopes were updated; an unconfirmed empty "
            "response does not establish cancellation or a whole-horizon outage."
        )
    if h.get("status") == "partial" and not h.get("accepted_scopes"):
        lines.append("No future scopes accepted; previous live schedule retained.")
    lines.append("Details: sudo journalctl -u cinema-horizon -n 30 --no-pager")
    return lines


def refresh_explanation(data: dict[str, Any]) -> list[str]:
    """Shared operational evidence for terminal and Telegram."""
    refresh = data["refresh"]
    latest = refresh.get("latest") or {}
    scopes = refresh.get("scopes", [])
    repairs = [s for s in scopes if s.get("repaired_at_ms")]
    accepted = sum(s["outcome"] in VERIFIED_OUTCOMES for s in scopes)
    elapsed = sum(s["outcome"] == "day_elapsed_retained" for s in scopes)
    uncertain_only = refresh.get("listing_uncertainty_only", False)
    lines = [
        "Schedule refresh = updating movie times, not checking seats.",
        f"Latest run: {latest.get('status', 'missing')} at "
        + local_time(latest.get("finished_at_ms")),
        f"Recorded cinema/date outcomes: {len(scopes)}/"
        f"{latest.get('planned_scopes') or 'unknown planned total'}; "
        f"accepted: {accepted}/{len(scopes)} recorded outcomes.",
        f"Elapsed-day scopes retained: {elapsed}; these are not new schedule updates.",
        "Published snapshot: "
        + ("yes" if latest.get("snapshot_id") else "no; previous schedules retained"),
        "Last healthy refresh (unknown empty dates allowed): "
        + local_time(refresh.get("last_success_at_ms")),
    ]
    if accepted and accepted < len(scopes):
        lines.append(
            f"The {accepted} accepted cinema/date updates were saved. "
            "The whole-batch age warning does not mean every cinema is stale."
        )
    if latest.get("status") in {"partial", "failed", "interrupted"}:
        affected = [
            s
            for s in scopes
            if s["outcome"] not in SUCCESSFUL_OUTCOMES
            and not (s["outcome"] == "empty_unconfirmed" and s["previous_count"] == 0)
        ]
        lines.append(
            f"Scopes needing attention: {len(affected)}; affected scopes are listed "
            "below."
        )
    if repairs:
        lines.append(
            f"Targeted repairs verified: {len(repairs)}. Original failed "
            "records retained; full refresh age is not reset by these repairs."
        )
        for scope in repairs[:3]:
            lines.append(
                f"  {scope['cinema_id']} / {scope['target_date']}: "
                f"{scope['original_outcome']} repaired at "
                + local_time(scope["repaired_at_ms"])
            )
    if uncertain_only:
        lines.append(
            "Refresh is running and saving updates. Remaining issues are unconfirmed "
            "missing listings, not a stopped collector."
        )
    if latest.get("error_type"):
        lines.append(
            "Interruption cause: "
            + safe_label(latest["error_type"])
            + " | phase: "
            + safe_label(latest.get("failure_phase"))
        )
    age_minutes = refresh.get("last_success_age_minutes")
    if age_minutes is not None:
        lines.append(
            f"Whole-batch age: {age_minutes:.0f} minutes; warning threshold: 420 "
            "minutes."
        )
    for scope in scopes:
        if scope["outcome"] == "accepted":
            continue
        if scope["outcome"] == CONFIRMED_CLOSED:
            lines.append(
                f"{cinema_name(scope['cinema_id'])} | {scope['target_date']}: "
                "Cinema confirms closure; zero screenings."
            )
            continue
        lines.append(
            f"{cinema_name(scope['cinema_id'])} | {scope['target_date']}: "
            f"{scope['outcome']}; returned {scope['count']}, "
            f"previous total {scope['previous_count']}."
        )
        if scope.get("previous_upcoming") is not None:
            lines.append(
                f"At fetch time: previously upcoming {scope['previous_upcoming']}, "
                f"returned upcoming {scope['fetched_upcoming']}."
            )
        if scope["outcome"] == "count_drop_quarantined":
            if scope.get("previous_upcoming") is None:
                lines.append(
                    "Legacy comparison used full-day totals, including past screenings."
                )
            lines.append(
                "Update held because the count fell by more than 50%; "
                "previous schedule retained."
            )
        elif scope["outcome"] == "empty_unconfirmed":
            lines.append(
                "No known schedule for this date; empty response remains unconfirmed "
                "and is informational, not proof of no screenings."
                if scope["previous_count"] == 0
                else "Empty response is unconfirmed; previous schedule retained."
            )
            if scope.get("empty_responses_3days"):
                lines.append(
                    f"Empty responses in last 3 days: {scope['empty_responses_3days']};"
                    f" first seen {local_time(scope.get('first_empty_at_ms'))}. "
                    "Listing disappearance is not proof of cancellation."
                )
        elif scope["outcome"] == "day_elapsed_retained":
            lines.append(
                "All previously known screening starts for today have passed; "
                "empty repertoire accepted as elapsed day. Previous rows and "
                "fetch timestamps retained; ticket-sales cutoff not inferred."
            )
        else:
            lines.append(
                "Update not accepted; previous schedule retained. Error category: "
                + safe_label(scope.get("error_type") or scope["outcome"])
            )
    if {"schedule_refresh_stale", "latest_refresh_failed_or_partial"}.issubset(
        data.get("issues", [])
    ):
        lines.append(
            "The age warning follows the incomplete refresh above; "
            "it does not establish a second outage."
        )
    seats = data.get("seats", {})
    worker = data.get("worker", {})
    lines.append(
        f"Separate seat collection: worker heartbeat age "
        f"{worker.get('heartbeat_age_seconds', 'unknown')}s; "
        f"successful windows {seats.get('successful_jobs', '?')}/"
        f"{seats.get('windows_finished', '?')} in this report."
    )
    lines.append(
        "Action: inspect the affected cinema/date; after correcting the cause, run "
        "sudo systemctl start cinema-pilot-refresh.service. "
        "Do not restart the seat worker just for this warning."
    )
    return lines


def coverage_label(seats: dict[str, Any]) -> str:
    if seats["coverage_percent"] is None:
        return "unknown"
    if (
        seats["successful_jobs"] < seats["windows_finished"]
        and seats["coverage_percent"] >= 99.995
    ):
        return ">99.99%"
    return f"{seats['coverage_percent']:.2f}%"


def render(data: dict[str, Any]) -> str:
    refresh, seats, worker, backup = (
        data[k] for k in ("refresh", "seats", "worker", "backup")
    )
    evidence = data["evidence"]
    lines = [
        f"CINEMA PILOT: {data['status'].upper()} | last {data['window_hours']} hours",
        "All displayed times: Europe/Warsaw. "
        "Historical gaps are listed separately from current issues.",
        "Report generated: "
        + datetime.fromisoformat(data["generated_at"])
        .astimezone(ZoneInfo("Europe/Warsaw"))
        .strftime("%Y-%m-%d %H:%M:%S %Z"),
        "",
        *current_issue_summary(data),
        "",
        "WHY THIS STATUS",
    ]
    if not data["issues"]:
        lines.append("  No active incidents or service warnings.")
    if data.get("compact"):
        lines.append("  Use --details for diagnostic evidence in this window.")
    if data["history_issues"]:
        lines.append("  Window history: " + ", ".join(data["history_issues"]))
    for record in data["alert_delivery"]:
        lines.append(
            f"  Alert {record['fingerprint']}: {record['state']} | last delivery "
            f"{local_time(record['last_notified_ms'])}"
        )
    retention = data.get("snapshot_retention")
    if retention:
        lines.append(
            f"Snapshot retention: {retention['status']} | last attempt "
            f"{local_time(retention['finished_at_ms'])} | removed rows "
            f"{retention['removed_rows']}"
        )
        lines.append(
            "  Eligible rows awaiting hourly cleanup: "
            f"{retention.get('pending_rows', 'unknown')}; oldest publication "
            f"{local_time(retention.get('oldest_pending_ms'))}"
        )
    for issue in data["issues"]:
        lines.append(f"  [{issue}] {ISSUE_HELP[issue]}")
    if any(
        i.startswith("schedule_refresh")
        or i in {"schedule_listing_uncertainty", "latest_refresh_failed_or_partial"}
        for i in data["issues"]
    ):
        lines.extend("  " + line for line in refresh_explanation(data))
    lines.extend("  " + line for line in horizon_explanation(data))
    f = data.get("film_enrichment", {})
    lines.append(
        f"  Movie enrichment: {f.get('status', 'not_started')} "
        f"| last completion {local_time(f.get('finished_at_ms'))} "
        f"| groups {f.get('film_count', 0)} "
        f"| linked screenings {f.get('screening_count', 0)} "
        f"| source warnings {f.get('warnings_count', 0)} "
        f"| error {f.get('error_type') or 'none'}"
    )
    discovery = data.get("discovery", {})
    lines.append(
        f"  Discovery lists: {discovery.get('status', 'not_configured')} | last poll "
        + local_time(discovery.get("heartbeat_ms"))
    )
    for entry in discovery.get("lists", []):
        lines.append(
            f"    {entry['kind']}: last published "
            f"{local_time(entry['generated_at_ms'])}; error "
            f"{entry['error_type'] or 'none'}"
        )
    ratings = data.get("ratings_enrichment", {})
    lines.append(
        f"  Film ratings: {ratings.get('status', 'not_configured')} | last poll "
        + local_time(ratings.get("heartbeat_ms"))
    )
    for source in ratings.get("sources", []):
        lines.append(
            f"    {source['source']}: {source['collected']}/{source['active']} "
            "collected; "
            f"stale {source['stale']}; unmatched {source.get('unmatched', 0)}; "
            f"configuration errors {source['configuration_errors']}"
        )
    for provider in ratings.get("providers", []):
        if provider["cooldown_until_ms"] > 0:
            lines.append(
                f"    {provider['source']} request pause until "
                + local_time(provider["cooldown_until_ms"])
            )
    prices = data.get("ticket_prices", {})
    lines.append(
        f"  Ticket prices: {prices.get('status', 'not_configured')} | last poll "
        + local_time(prices.get("heartbeat_ms"))
    )
    for cinema in prices.get("cinemas", []):
        lines.append(
            f"    {cinema_name(cinema['cinema_id'])}: {cinema['collected']}/"
            f"{cinema['scheduled']} collected; invalid {cinema['invalid']}"
        )
    if prices.get("next24h"):
        coverage = prices["next24h"]
        lines.append(
            f"    Next 24h: {coverage['displayable']}/{coverage['scheduled']} "
            f"displayable; {coverage['stale']} expired, {coverage['stale_over_30m']} "
            "expired over 30 minutes"
        )
    for quote in prices.get("stale_quotes", []):
        lines.append(
            f"    Stale price: {cinema_name(quote['cinema_id'])} | "
            f"{safe_label(quote['title'])} | {local_time(quote['starts_at_ms'])} | "
            f"{safe_label(quote['reason'] or quote['outcome'])} | "
            f"next attempt {local_time(quote['next_attempt_ms'])}"
        )
    for error in prices.get("errors", []):
        lines.append(
            f"    {cinema_name(error['cinema_id'])}: {error['reason']} | "
            f"{error['booking_url']}"
        )
    for provider in prices.get("providers", []):
        lines.append(
            f"    {provider['provider']} paused until "
            + local_time(provider["cooldown_until_ms"])
        )
    storage = data.get("storage")
    if storage:
        lines.append(
            f"  Storage: database {storage['database_bytes'] / 1024**2:.2f} MiB | "
            f"{storage['backup_files']} backups "
            f"{storage['backup_bytes'] / 1024**2:.2f} MiB"
        )
        lines.append(
            f"  Disk free: {storage['disk_free_bytes'] / 1024**3:.2f} / "
            f"{storage['disk_total_bytes'] / 1024**3:.2f} GiB"
        )
        lines.append(
            f"  Rollback archives: {storage.get('rollback_archives', 0)} | "
            f"{storage.get('rollback_archive_bytes', 0) / 1024**2:.2f} MiB; "
            "local backup advisory "
            f"{storage.get('backup_budget_bytes', 6 * 1024**3) / 1024**3:.0f} GiB"
            + (
                " (compression grace active)"
                if storage.get("backup_capacity_deferred")
                else ""
            )
        )
    for provider in data.get("providers", []):
        lines.append(
            f"  {provider['provider']} cooldown until: "
            f"{local_time(provider['cooldown_until_ms'])}"
        )
    heartbeat = data.get("external_heartbeat")
    evaluator = data.get("alert_evaluator")
    offsite = data.get("offsite_backup", {})
    lines.append(
        f"  Offsite backup: {offsite.get('status', 'not_configured')} | "
        f"phase {offsite.get('phase', 'none')}"
    )
    if offsite.get("last_success_ms"):
        lines.append(
            "    Last verified upload/restore: "
            + local_time(offsite["last_success_ms"])
        )
    if offsite.get("stored_bytes") is not None:
        lines.append(
            f"    B2 bucket storage (including hidden versions): "
            f"{offsite['stored_bytes'] / 1024**2:.2f} MiB"
        )
    if offsite.get("error_type") and offsite.get("outcome") != "success":
        lines.append(f"    Offsite error: {safe_label(offsite['error_type'])}")
    if evaluator:
        lines.append(
            f"  Alert evaluator: {evaluator['status']} | last completion "
            f"{local_time(evaluator['time_ms'])}"
        )
    if heartbeat:
        lines.append(
            f"  External heartbeat: {heartbeat['outcome']} | "
            f"attempt {local_time(heartbeat['attempted_ms'])} | "
            f"HTTP {heartbeat['http_status']}"
        )
        if heartbeat["outcome"] == "evaluator_failed":
            lines.append(
                "    Failure signal delivered to Healthchecks: alert evaluator "
                "failed, stale or not yet completed; HTTP 200 confirms delivery."
            )
    else:
        lines.append("  External heartbeat: no local attempts recorded")
    active_count = data["incident_counts"].get("active", 0)
    lines.append(f"  Active screening incidents: {active_count}")
    for category, count in sorted(data["incident_counts"].items()):
        if category != "active":
            lines.append(f"    {category.replace('_', ' ')}: {count}")
    for incident in data.get("seat_incidents", []):
        if incident.get("tracking_excluded"):
            lines.append(
                "  EXTERNAL TICKETING (alert retired): "
                f"{cinema_name(incident['cinema_id'])} | "
                f"{safe_label(incident['title'])} "
                f"| screening {local_time(incident['starts_at_ms'])}"
            )
            lines.append(
                "    Provider directs ticket sales to organiser. "
                "Historical attempts retained; no seat recovery claimed."
            )
            continue
        if incident["classification"] in {"schedule_changed", "verification_pending"}:
            label = (
                "SCHEDULE CHANGED (alert resolved)"
                if incident.get("schedule_changed")
                else "VERIFYING SCHEDULE"
            )
            lines.append(
                f"  {label}: {cinema_name(incident['cinema_id'])} | "
                f"{safe_label(incident['title'])} | "
                f"screening {local_time(incident['starts_at_ms'])}"
            )
            continue
        if incident.get("expected_cutoff"):
            prior = incident["last_prestart_success"]
            lines.append(
                f"  EXPECTED CUTOFF (alert resolved): "
                f"{cinema_name(incident['cinema_id'])} | "
                f"{safe_label(incident['title'])} | "
                f"screening {local_time(incident['starts_at_ms'])}"
            )
            lines.append(
                f"    Last pre-start check: {local_time(prior['attempted_at_ms'])} | "
                + (
                    f"{prior['available']} available / {prior['capacity']} capacity. "
                    if prior["outcome"] == "success"
                    else "Booking option available; seat counts not exposed. "
                )
                + "Historical observations retained; no recovery claimed."
            )
            continue
        recovery = incident["recovery"]
        if recovery and recovery["attempted_at_ms"] < (
            datetime.fromisoformat(data["generated_at"]).timestamp() * 1000
            - data["window_hours"] * 60 * MINUTE
        ):
            continue
        lines.append(
            f"  {incident['classification'].replace('_', ' ').upper()}: "
            f"{cinema_name(incident.get('cinema_id', 'kinoteka'))} | "
            f"{safe_label(incident['title'])} | screening "
            f"{local_time(incident['starts_at_ms'])}"
        )
        lines.append(
            f"    {incident['fingerprint']} | {incident['provider']} | "
            f"{incident['last_outcome']} | first failure "
            + local_time(incident["first_failure_ms"])
        )
        lines.append(
            "    Later success: "
            + (local_time(recovery["attempted_at_ms"]) if recovery else "none observed")
        )
    for notification in data.get("notifications", []):
        delivery = notification["delivery"]
        lines.extend(
            [
                f"  Telegram: {notification['fingerprint']} | {notification['state']}",
                f"    Last successful delivery: "
                f"{local_time(notification['last_notified_ms'])}",
                "    Delivery: "
                + (
                    f"failed: {delivery['error']} "
                    f"at {local_time(delivery.get('attempted_at_ms'))}"
                    if delivery.get("error")
                    else "queued for bounded delivery; no send failure recorded"
                ),
                "    Retry eligible: "
                + (
                    local_time(notification["suppress_until_ms"])
                    if notification["suppress_until_ms"]
                    else "next alert timer run"
                ),
            ]
        )
    if evidence["problem_jobs"]:
        lines.append(
            "\nAFFECTED JOBS (all in window; not hidden by recent-result limit)"
        )
        for job in evidence["problem_jobs"]:
            lines.extend(job_lines(job))
    if evidence.get("availability_attempts"):
        lines.append("\nAVAILABILITY OBSERVATIONS (not technical failures)")
        for item in evidence["availability_attempts"]:
            lines.extend(job_lines(item, attempt=True))
    if evidence["failed_attempts"]:
        lines.append("\nFAILED ATTEMPTS (all in window)")
        for item in evidence["failed_attempts"]:
            lines.extend(job_lines(item, attempt=True))
    lines.extend(
        [
            "\nCURRENT WORKER / REFRESH / BACKUP",
            f"  Heartbeat age: {age(worker['heartbeat_age_seconds'])}s (limit 120s)",
            f"  Last finished attempt: {local_time(worker['last_finished_at_ms'])}",
            f"  Request pacing/cooldown until: "
            f"{local_time(worker['cooldown_until_ms'])}",
            f"  Last healthy refresh: {local_time(refresh['last_success_at_ms'])} "
            f"| age {age(refresh['last_success_age_minutes'])}min (limit 420min)",
        ]
    )
    latest = refresh["latest"]
    if latest:
        lines.append(f"  Latest refresh: {latest['status']} | run {latest['id']}")
        lines.append(
            f"    Started: {local_time(latest['started_at_ms'])} | "
            f"Finished: {local_time(latest['finished_at_ms'])}"
        )
    else:
        lines.append("  Latest refresh: none recorded")
    for scope in refresh["scopes"]:
        if data.get("compact") and scope["outcome"] in SUCCESSFUL_OUTCOMES:
            continue
        if scope["outcome"] == "empty_unconfirmed" and scope["previous_count"] == 0:
            lines.append(
                "      Unknown empty date: informational, not proof of no screenings."
            )
        lines.append(
            f"    {cinema_name(scope['cinema_id'])} {scope['target_date']}: "
            f"{scope['outcome']} | screenings {scope['count']} / "
            f"previous {scope['previous_count']} | error "
            f"{scope['error_type'] or 'none'}"
        )
        if scope.get("previous_upcoming") is not None:
            lines.append(
                f"      Comparable upcoming: {scope['fetched_upcoming']} returned / "
                f"{scope['previous_upcoming']} previously expected."
            )
    lines.extend(
        [
            f"  Local backup: {backup['status']} | age {age(backup['age_minutes'])}min "
            "(limit 1560min)",
            f"    File: {backup.get('file', 'none')} | quick_check only; no "
            f"offsite guarantee",
            "\nCOVERAGE (scheduled checks only; diagnostics excluded)",
            f"  {seats['successful_jobs']}/{seats['windows_finished']} "
            f"finished windows "
            f"successful | coverage {coverage_label(seats)}",
            f"  Missed: {seats['missed']} | overdue unfinished: "
            f"{seats['overdue_unfinished']} | future pending: "
            f"{seats['future_pending']}",
            "  Unnumbered booking observations: "
            f"{seats.get('availability_only_jobs', 0)} "
            "(no seat counts; excluded from seat coverage)",
            f"  Optional Wisła final checks skipped for insufficient time: "
            f"{seats.get('cutoff_skipped', 0)} (excluded from coverage)",
            f"  Max attempt start delay: {age(seats['max_start_delay_seconds'])}s "
            "| allowance: near-start 120s, historical 600s",
            f"  Attempts: {json.dumps(seats['attempt_outcomes'], sort_keys=True)}",
        ]
    )
    for cinema in data.get("cinemas", []):
        lines.append(
            f"  {cinema['name']}: {cinema['successful_jobs']}/"
            f"{cinema['windows_finished']} successful | "
            f"booking-only: {cinema.get('availability_only_jobs', 0)} | "
            f"confirmed closed: {cinema['closed_jobs']} | "
            f"missed: {cinema['missed']} | pending: {cinema['future_pending']}"
        )
    lines.append(
        "\nRECENT ATTEMPTS (latest 5 in window; warnings above include older failures)"
    )
    for item in evidence["recent_attempts"]:
        lines.extend(job_lines(item, attempt=True))
    if not evidence["recent_attempts"]:
        lines.append("  No attempts in this window.")
    lines.append("\nNEXT CHECKS (up to 3)")
    for job in evidence["upcoming"]:
        lines.append(
            f"  {local_time(job.get('retry_at_ms') or job['due_at_ms'])} | "
            f"{cinema_name(job['cinema_id'])} | {safe_label(job['title'])} "
            f"| screening {local_time(job['starts_at_ms'])} "
            f"| T{job['offset_minutes']:+d} minutes"
            + (" | RETRY" if job.get("retry_at_ms") is not None else "")
        )
    if not evidence["upcoming"]:
        lines.append("  None pending in the future.")
    lines.append(
        "\nUnavailable seats include holds/blocked seats, not confirmed sales."
    )
    return "\n".join(lines)


def compact_report(data: dict[str, Any]) -> dict[str, Any]:
    """Summarize for operators without changing the report used for delivery."""
    evidence = data["evidence"]
    return {
        **data,
        "compact": True,
        "horizon": {k: v for k, v in data["horizon"].items() if k != "scopes"},
        "seat_incidents": [
            {
                key: value
                for key, value in i.items()
                if key not in {"last_diagnostics_json", "last_prestart_success"}
            }
            for i in data["seat_incidents"]
            if i["classification"]
            in {"active", "retry_pending", "verification_pending"}
        ],
        "evidence": {
            **evidence,
            "failed_attempts": [],
            "availability_attempts": [],
            "omitted_counts": {
                key: len(evidence[key])
                for key in ("failed_attempts", "availability_attempts")
            },
            "recent_attempts": [
                {k: v for k, v in row.items() if k != "diagnostics_json"}
                for row in evidence["recent_attempts"]
            ],
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    parser.add_argument(
        "--hours", type=int, choices=range(1, 169), default=24, metavar="1..168"
    )
    parser.add_argument("--json", action="store_true")
    parser.add_argument(
        "--details",
        action="store_true",
        help="Include full incident and attempt evidence in the window",
    )
    args = parser.parse_args()
    try:
        data = report(
            args.database or Settings.from_environment().database_path,
            int(datetime.now(UTC).timestamp() * 1000),
            args.hours,
        )
    except Exception:
        # No raw exception may expose filesystem or connection details to automation.
        print(
            json.dumps({"status": "unavailable", "issues": ["health_report_failed"]})
            if args.json
            else "CINEMA PILOT: UNAVAILABLE\n"
            "Cannot read or validate the database/backup. "
            "Check file permissions, configured database path and schema version. "
            "This is a report failure, not evidence that cinema sales closed."
        )
        raise SystemExit(2) from None
    if not args.details:
        data = compact_report(data)
    print(json.dumps(data, indent=2) if args.json else render(data))
    raise SystemExit(1 if data["issues"] else 0)


if __name__ == "__main__":
    main()
