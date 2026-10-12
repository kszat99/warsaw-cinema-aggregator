"""Recheck only known changed sessions; booking time wins over stale film lists."""

import asyncio
import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
from sqlalchemy import text

from .contracts import LegacyScreening
from .database import database_engine
from .multikino_probe import API, booking_identity
from .schedule_changes import WARSAW
from .seat_providers import MULTIKINO_CINEMAS


async def reconcile_booking_times(
    client: httpx.AsyncClient,
    database: Path,
    cinema: str,
    target: date,
    rows: list[LegacyScreening],
) -> None:
    if cinema not in MULTIKINO_CINEMAS:
        return
    now = int(datetime.now(UTC).timestamp() * 1000)
    engine = database_engine(database, readonly=True)
    try:
        with engine.connect() as db:
            evidence = db.execute(
                text(
                    "SELECT j.cinema_event,o.diagnostics_json FROM seat_jobs j "
                    "JOIN seat_observations o ON o.job_id=j.id "
                    "WHERE j.cinema_id=:cinema AND o.attempted_at_ms>=:since "
                    "AND o.outcome IN ('invalid_data','screening_missing')"
                ),
                {"cinema": cinema, "since": now - 24 * 3600_000},
            ).all()
    finally:
        engine.dispose()
    changed = {
        event
        for event, payload in evidence
        if json.loads(payload or "{}").get("reason")
        in {"provider_start_changed", "Screening identity or start time mismatch"}
    }
    if not changed:
        return
    selected: dict[str, list[LegacyScreening]] = {}
    for row in rows:
        try:
            venue, event = booking_identity(row.booking_url or "")
        except ValueError:
            continue
        instant = row.starts_at
        if instant.tzinfo is None:
            instant = instant.replace(tzinfo=WARSAW)
        if venue == cinema and event in changed and instant.timestamp() * 1000 > now:
            selected.setdefault(event, []).append(row)
    if not selected:
        return
    if len(selected) > 10:
        raise ValueError("Too many changed Multikino sessions for bounded verification")
    # No transaction is held during any provider call. Never fetch a seat map here.
    try:
        response = await client.post(API + "/auth/token", timeout=20)
        response.raise_for_status()
        for index, (event, matches) in enumerate(selected.items()):
            if index:
                await asyncio.sleep(2)
            response = await client.get(
                API + "/showings/cinemas/" + cinema + "/showings/" + event,
                timeout=20,
                follow_redirects=False,
            )
            response.raise_for_status()
            details = response.json()["result"]
            start = datetime.fromisoformat(details["showTimeWithTimeZone"])
            if (
                str(details["id"]) != event
                or details["venueCode"] != cinema
                or start.tzinfo is None
                or start.astimezone(WARSAW).date() != target
            ):
                raise ValueError("Changed booking identity/date could not be verified")
            for row in matches:
                row.starts_at = start
    finally:
        client.cookies.clear()
