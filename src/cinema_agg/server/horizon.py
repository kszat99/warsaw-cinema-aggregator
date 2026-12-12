"""Slow future-date collection in disposable staging; short atomic live publication."""

import argparse
import asyncio
import importlib
import json
import os
import signal
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from .collector import WARSAW, collect, make_fetch, now_ms, scope_matches
from .contracts import LegacyScreening, LegacySnapshot
from .database import database_engine, migrate
from .importer import prepare_snapshot, store_prepared_snapshot
from .publication_evidence import horizon_attempts, publish
from .repository import screenings_page
from .schedule_sources import CONFIRMED_CLOSED, SCHEDULE_CINEMAS, VERIFIED_OUTCOMES
from .settings import Settings

STATUS_FILE = "horizon-status.json"


def future_dates(today: date) -> list[date]:
    return [today + timedelta(days=i) for i in range(2, 14)]


def save_status(path: Path, state: dict[str, Any]) -> None:
    target = path.parent / STATUS_FILE
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(state), encoding="utf-8")
    temporary.chmod(0o600)
    os.replace(temporary, target)


def horizon_health(path: Path, now: int) -> dict[str, Any]:
    target = path.parent / STATUS_FILE
    if not target.exists():
        return {
            "status": "missing"
            if (path.parent / "horizon-enabled").exists()
            else "not_configured"
        }
    try:
        if target.stat().st_size > 1024 * 1024:
            raise ValueError("Oversized horizon status")
        state = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(state, dict) or not isinstance(
            state.get("started_at_ms"), int
        ):
            raise ValueError("Invalid horizon status")
        if state.get("status") not in {"running", "complete", "partial", "failed"}:
            raise ValueError("Invalid horizon status")
        if state.get("status") == "running":
            if now - state["started_at_ms"] > 5 * 60 * 60_000:
                state = {**state, "status": "stuck"}
        elif state.get("status") == "complete":
            if now - state.get("last_success_at_ms", 0) > 36 * 60 * 60_000:
                state = {**state, "status": "stale"}
        return state
    except (OSError, ValueError, TypeError):
        return {"status": "invalid"}


def publish_horizon(
    path: Path, fresh: list[LegacyScreening], scopes: list[dict[str, Any]], now: int
) -> dict[str, Any]:
    """Caller holds refresh flock; rebase on latest live data, preserving near dates."""
    today = datetime.fromtimestamp(now / 1000, WARSAW).date()
    first, last = today + timedelta(days=2), today + timedelta(days=13)
    reader = database_engine(path, readonly=True)
    try:
        baseline = screenings_page(reader, limit=50000, offset=0, include_public=False)
    finally:
        reader.dispose()
    rows = [
        LegacyScreening.model_validate(
            r.model_dump(include=set(LegacyScreening.model_fields))
        )
        for r in baseline.screenings
    ]
    grouped: dict[tuple[str, date], list[LegacyScreening]] = {}
    for row in fresh:
        day = row.starts_at.astimezone(WARSAW).date()
        grouped.setdefault((row.cinema_id, day), []).append(row)
    accepted = 0
    issues = []
    evidence = []
    protected_attempts = []
    for scope in scopes:
        venue = scope["cinema_id"]
        day = date.fromisoformat(scope["target_date"])
        if not first <= day <= last:
            protected_attempts.append(
                {**scope, "outcome": "rollover_protected", "previous_count": 0}
            )
            continue  # Midnight rollover never overwrites live today/tomorrow.
        previous = [r for r in rows if scope_matches(r, venue, day)]
        incoming = grouped.get((venue, day), [])
        current = {**scope, "previous_count": len(previous)}
        evidence.append(current)
        if scope["outcome"] not in VERIFIED_OUTCOMES:
            if scope["outcome"] != "empty_unconfirmed" or previous:
                issues.append(
                    {
                        "cinema_id": venue,
                        "target_date": str(day),
                        "outcome": scope["outcome"],
                        "previous_count": len(previous),
                    }
                )
            continue
        closed = scope["outcome"] == CONFIRMED_CLOSED
        if closed and (venue != "ujazdowski" or incoming or scope["count"] != 0):
            raise ValueError("Conflicting closure evidence in staged publication")
        if not closed and (
            not incoming
            or len(incoming) * 2 < len(previous)
            or len(incoming) != scope["count"]
        ):
            current["outcome"] = (
                "count_drop_quarantined"
                if len(incoming) == scope["count"]
                else "staging_count_mismatch"
            )
            issues.append(
                {
                    "cinema_id": venue,
                    "target_date": str(day),
                    "outcome": current["outcome"],
                    "previous_count": len(previous),
                    "count": len(incoming),
                }
            )
            continue
        rows = [r for r in rows if not scope_matches(r, venue, day)]
        rows.extend(incoming)
        accepted += 1
    if not accepted:
        writer = database_engine(path, readonly=False)
        try:
            with writer.begin() as db:
                horizon_attempts(db, [*evidence, *protected_attempts], None)
        finally:
            writer.dispose()
        return {"accepted_scopes": 0, "scope_issues": issues, "snapshot_id": None}
    # Old snapshots/jobs retain history; bound the current browsing snapshot only.
    rows = [
        r
        for r in rows
        if today - timedelta(days=1) <= r.starts_at.astimezone(WARSAW).date() <= last
    ]
    if not rows:
        raise ValueError(
            "Refusing to replace the entire schedule with an empty snapshot."
        )
    data = LegacySnapshot(generated_at=datetime.now(UTC), screenings=rows)
    prepared = prepare_snapshot(data, data.model_dump_json().encode(), "Europe/Warsaw")
    engine = database_engine(path, readonly=False)
    try:
        for attempt in range(2):
            try:
                with engine.begin() as db:
                    latest = db.execute(
                        text(
                            "SELECT id FROM imports "
                            "ORDER BY generated_at_ms DESC LIMIT 1"
                        )
                    ).scalar_one_or_none()
                    if latest != (baseline.snapshot.id if baseline.snapshot else None):
                        raise ValueError(
                            "Live schedule changed before horizon publication"
                        )
                    stored = store_prepared_snapshot(db, prepared)
                    publish(
                        db,
                        str(stored["snapshot_id"]),
                        prepared.scopes,
                        evidence,
                        "horizon",
                    )
                    horizon_attempts(
                        db, [*evidence, *protected_attempts], str(stored["snapshot_id"])
                    )
                break
            except OperationalError as exc:
                code = getattr(exc.orig, "sqlite_errorcode", None)
                if attempt or code is None or code & 255 != sqlite3.SQLITE_BUSY:
                    raise
                # Reuse prepared rows after a rolled-back busy write; never refetch.
                time.sleep(0.25)
    finally:
        engine.dispose()
    return {
        "accepted_scopes": accepted,
        "scope_issues": issues,
        "snapshot_id": stored["snapshot_id"],
        "rows": len(rows),
    }


async def retry_failed_scopes(path: Path) -> dict[str, Any]:
    """Repair failed dates only; never rerun all276scopes to fix one transport error."""
    from .collector import fetch_with_retry
    from .contracts import utc_datetime, utc_milliseconds

    state = horizon_health(path, now_ms())
    if state.get("status") != "partial":
        return {"repaired_scopes": 0, "status": state.get("status")}
    issues = state.get("scope_issues", [])
    now = now_ms()
    retries = state.setdefault("scope_retries", {})
    eligible = [
        s
        for s in issues
        if s["outcome"] in {"fetch_error", "timeout", "http_error", "empty_unconfirmed"}
        and retries.get(s["cinema_id"] + "|" + s["target_date"], {}).get("attempts", 0)
        < 3
        and retries.get(s["cinema_id"] + "|" + s["target_date"], {}).get(
            "next_at_ms", 0
        )
        <= now
    ][:5]
    repaired = 0
    async with httpx.AsyncClient(
        timeout=30, follow_redirects=True, headers={"User-Agent": "Mozilla/5.0"}
    ) as client:
        fetch = make_fetch(client, database=path)
        for issue in eligible:
            target = date.fromisoformat(issue["target_date"])
            today = datetime.now(WARSAW).date()
            if not today + timedelta(days=2) <= target <= today + timedelta(days=13):
                continue
            key = issue["cinema_id"] + "|" + issue["target_date"]
            retry = retries.setdefault(key, {"attempts": 0})
            retry.update(
                attempts=retry["attempts"] + 1,
                last_at_ms=now_ms(),
                next_at_ms=now_ms() + 3600_000,
            )
            save_status(path, state)  # Persist the budget before network I/O.
            if eligible.index(issue):
                await asyncio.sleep(45)  # Same conservative inter-scope pacing.
            try:
                programme = await fetch_with_retry(fetch, issue["cinema_id"], target)
            except (httpx.HTTPError, ValueError) as error:
                retry["error_type"] = type(error).__name__
                save_status(path, state)
                continue  # One failing cinema must not abandon the other dates.
            outcome: str
            if isinstance(programme, list):
                fresh = programme
                outcome = "accepted" if fresh else "empty_unconfirmed"
            else:
                fresh = []
                outcome = CONFIRMED_CLOSED
            try:
                for row in fresh:
                    if not scope_matches(row, issue["cinema_id"], target):
                        raise ValueError("Repair returned another cinema/date")
                    row.starts_at = utc_datetime(
                        utc_milliseconds(row.starts_at, "Europe/Warsaw")
                    )
            except ValueError:
                retry.update(
                    outcome="scope_mismatch", error_type="ScopeValidationError"
                )
                save_status(path, state)
                continue
            if outcome == "empty_unconfirmed" and issue.get("previous_count", 0):
                retry["outcome"] = "empty_unconfirmed"
                save_status(path, state)
                continue
            scope = {
                "cinema_id": issue["cinema_id"],
                "target_date": issue["target_date"],
                "outcome": outcome,
                "count": len(fresh),
                "observed_at_ms": now_ms(),
            }
            fcntl = importlib.import_module("fcntl")
            with path.with_suffix(".refresh.lock").open("a") as lock:
                try:
                    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    retry["outcome"] = "publication_busy"
                    save_status(path, state)
                    continue
                result = publish_horizon(path, fresh, [scope], now_ms())
            if result["scope_issues"]:
                retry["outcome"] = result["scope_issues"][0]["outcome"]
                save_status(path, state)
                continue
            for old in state["scopes"]:
                if (
                    old["cinema_id"] == scope["cinema_id"]
                    and old["target_date"] == scope["target_date"]
                ):
                    old.update(scope)
            state["scope_issues"].remove(issue)
            state["accepted_scopes"] += result["accepted_scopes"]
            if result["snapshot_id"]:
                state["snapshot_id"] = result["snapshot_id"]
            repaired += 1
            retry["outcome"] = outcome
            retry.pop("error_type", None)
            state["status"] = "partial" if state["scope_issues"] else "complete"
            save_status(path, state)
    state["outcomes"] = dict(Counter(s["outcome"] for s in state["scopes"]))
    state["repair_finished_at_ms"] = now_ms()
    state["status"] = "partial" if state["scope_issues"] else "complete"
    if state["status"] == "complete":
        # Targeted repair does not make the entire nightly cohort younger.
        state["last_success_at_ms"] = state.get(
            "finished_at_ms", state["started_at_ms"]
        )
        state["previous_problem"] = False
    save_status(path, state)
    return {"repaired_scopes": repaired, "status": state["status"]}


def main() -> None:
    if sys.platform == "win32":
        raise RuntimeError("The managed horizon collector requires Linux")
    fcntl = importlib.import_module("fcntl")
    path = Settings.from_environment().database_path
    parser = argparse.ArgumentParser()
    parser.add_argument("--retry-failed-scopes", action="store_true")
    args = parser.parse_args()
    with path.with_suffix(".horizon.lock").open("a") as owner:
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"event": "horizon_already_running"}), flush=True)
            return
        if args.retry_failed_scopes:
            with path.with_suffix(".refresh.lock").open("a") as busy:
                try:
                    fcntl.flock(busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    print(
                        json.dumps(
                            {
                                "event": "horizon_retry_deferred",
                                "reason": "near_refresh_running",
                            }
                        ),
                        flush=True,
                    )
                    return
                fcntl.flock(busy, fcntl.LOCK_UN)
            print(json.dumps(asyncio.run(retry_failed_scopes(path))), flush=True)
            return
        prior = horizon_health(path, now_ms())
        started = now_ms()
        scopes: list[dict[str, Any]] = []
        state: dict[str, Any] = {
            "status": "running",
            "phase": "fetch",
            "started_at_ms": started,
            "last_success_at_ms": prior.get("last_success_at_ms"),
            "previous_problem": prior.get("status")
            in {"failed", "partial", "stale", "stuck", "invalid"}
            or bool(prior.get("previous_problem")),
            "planned_scopes": len(SCHEDULE_CINEMAS) * 12,
            "attempted_scopes": 0,
        }
        save_status(path, state)

        def terminate(signum: int, frame: object) -> None:
            raise KeyboardInterrupt

        signal.signal(signal.SIGTERM, terminate)

        def progress(result: dict[str, object]) -> None:
            scopes.append(
                {
                    key: result[key]
                    for key in (
                        "cinema_id",
                        "target_date",
                        "outcome",
                        "count",
                        "observed_at_ms",
                    )
                }
            )
            state.update(
                attempted_scopes=len(scopes),
                progress_at_ms=now_ms(),
                scopes=scopes,
                outcomes=dict(Counter(s["outcome"] for s in scopes)),
            )
            save_status(path, state)

        try:
            with tempfile.TemporaryDirectory(
                prefix="horizon-stage-", dir=path.parent
            ) as directory:
                stage = Path(directory) / "stage.sqlite3"
                migrate(stage)  # Explicit disposable staging DB, never the live DB.

                async def run() -> dict[str, object]:
                    async with httpx.AsyncClient(
                        timeout=30,
                        follow_redirects=True,
                        headers={
                            "User-Agent": "Mozilla/5.0",
                            "Accept-Language": "pl-PL",
                        },
                    ) as client:
                        return await collect(
                            stage,
                            list(SCHEDULE_CINEMAS),
                            future_dates(datetime.now(WARSAW).date()),
                            make_fetch(client, database=path),
                            on_scope=progress,
                        )

                asyncio.run(run())
                state["phase"] = "await_publication"
                save_status(path, state)
                reader = database_engine(stage, readonly=True)
                try:
                    page = screenings_page(
                        reader, limit=50000, offset=0, include_public=False
                    )
                    fresh = [
                        LegacyScreening.model_validate(
                            r.model_dump(include=set(LegacyScreening.model_fields))
                        )
                        for r in page.screenings
                    ]
                finally:
                    reader.dispose()
                with path.with_suffix(".refresh.lock").open("a") as publication:
                    fcntl.flock(publication, fcntl.LOCK_EX)
                    state["phase"] = "publish"
                    save_status(path, state)
                    result = publish_horizon(path, fresh, scopes, now_ms())
                status = (
                    "complete"
                    if result["accepted_scopes"] and not result["scope_issues"]
                    else "partial"
                )
                state.update(
                    result, status=status, phase="complete", finished_at_ms=now_ms()
                )
                if status == "complete":
                    state["last_success_at_ms"] = state["finished_at_ms"]
                    state["previous_problem"] = False
                save_status(path, state)
                print(
                    json.dumps(
                        {"event": "horizon_finished", "status": status, **result}
                    ),
                    flush=True,
                )
        except BaseException as exc:
            state.update(
                status="failed", error_type=type(exc).__name__, finished_at_ms=now_ms()
            )
            save_status(path, state)
            print(
                json.dumps(
                    {
                        "event": "horizon_failed",
                        "phase": state["phase"],
                        "error_type": type(exc).__name__,
                    }
                ),
                flush=True,
            )
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
