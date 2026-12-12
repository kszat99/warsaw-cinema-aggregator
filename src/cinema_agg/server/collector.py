"""Sequential cinema/date collection with durable outcomes and safe publication."""

import argparse
import asyncio
import contextlib
import importlib
import io
import json
import sqlite3
import sys
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol, cast
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import text
from sqlalchemy.exc import OperationalError, SQLAlchemyError

from .contracts import LegacyScreening, LegacySnapshot, utc_datetime, utc_milliseconds
from .database import SchemaUnavailable, database_engine, require_schema
from .importer import prepare_snapshot, store_prepared_snapshot
from .repository import screenings_page
from .schedule_sources import CONFIRMED_CLOSED
from .settings import Settings

WARSAW = ZoneInfo("Europe/Warsaw")
Programme = list[LegacyScreening] | Literal["confirmed_closed"]
Fetch = Callable[[str, date], Awaitable[Programme]]


class CollectionCooldown(Exception):
    """Do not continue a manual run after an explicit access/rate-limit block."""


def now_ms() -> int:
    return utc_milliseconds(datetime.now(UTC), "UTC")


class QuietOutput(io.TextIOBase):
    def write(self, value: str) -> int:
        # Legacy diagnostics can contain URLs or raw errors. Do not retain them.
        return len(value)


class Cinema(Protocol):
    id: str
    name: str
    url: str
    adapter: str


class LegacyRow(Protocol):
    def model_dump(self) -> dict[str, object]: ...


class Adapter(Protocol):
    def __init__(self, cinema_id: str, cinema_name: str, base_url: str) -> None: ...

    async def fetch_screenings(
        self,
        target_date: date,
        client: httpx.AsyncClient,
    ) -> list[LegacyRow]: ...


def legacy_catalog() -> tuple[dict[str, Cinema], dict[str, type[Adapter]]]:
    # Explicit bridge keeps legacy typing/behavior isolated; no legacy source edits.
    module = importlib.import_module("cinema_agg.build")
    cinemas = cast(list[Cinema], module.CINEMAS)
    from .tecza_schedule import TeczaAdapter

    @dataclass
    class ServerCinema:
        id: str = "tecza"
        name: str = "Kino Tęcza"
        url: str = "https://kinotecza.pl/repertuar/"
        adapter: str = "tecza"

    catalogue = {cinema.id: cinema for cinema in cinemas}
    catalogue["tecza"] = ServerCinema()
    adapters = dict(cast(dict[str, type[Adapter]], module.ADAPTER_MAP))
    adapters["tecza"] = cast(type[Adapter], TeczaAdapter)
    return catalogue, adapters


def make_fetch(client: httpx.AsyncClient, *, database: Path | None = None) -> Fetch:
    cinemas, adapters = legacy_catalog()
    instances = {
        key: adapters[c.adapter](c.id, c.name, c.url) for key, c in cinemas.items()
    }

    # Server-only booking repertoire; preserve the legacy public-site adapter.
    from cinema_agg.adapters.novekino import NovekinoAdapter
    from cinema_agg.adapters.ujazdowski import UjazdowskiAdapter

    instances["kultura"] = cast(
        Adapter,
        NovekinoAdapter(
            "kultura",
            cinemas["kultura"].name,
            "https://rezerwacja.kinokultura.pl/MSI/mvc/pl",
        ),
    )
    # Multikino business-day feeds include the following morning's screenings.
    # Reuse the preceding feed as consecutive calendar dates are collected.
    multikino_days: dict[tuple[str, date], list[LegacyScreening]] = {}

    async def multikino_calendar(cinema: str, target: date) -> list[LegacyScreening]:
        previous = target - timedelta(days=1)
        cached_previous = (cinema, previous) in multikino_days
        combined: list[LegacyScreening] = []
        for day in (previous, target):
            key = (cinema, day)
            if key not in multikino_days:
                if day == target and (cinema, previous) in multikino_days:
                    # The normal inter-scope delay covers a cached previous feed.
                    # A first request needs the same spacing between its two reads.
                    if not cached_previous:
                        await asyncio.sleep(45)
                legacy = await instances[cinema].fetch_screenings(day, client)
                source = [
                    LegacyScreening.model_validate(row.model_dump()) for row in legacy
                ]
                for row in source:
                    instant = utc_datetime(
                        utc_milliseconds(row.starts_at, "Europe/Warsaw")
                    ).astimezone(WARSAW)
                    if row.cinema_id != cinema or not (
                        instant.date() == day
                        or (
                            instant.date() == day + timedelta(days=1)
                            and instant.hour < 6
                        )
                    ):
                        raise ValueError(
                            "Multikino feed returned an unexpected cinema/day"
                        )
                multikino_days[key] = source
            combined.extend(
                row.model_copy(deep=True) for row in multikino_days[key]
                if scope_matches(row, cinema, target)
            )
        for key in list(multikino_days):
            if key[0] == cinema and key[1] < previous:
                del multikino_days[key]
        return list(
            {
                (row.booking_url, row.starts_at, row.title_raw): row for row in combined
            }.values()
        )

    async def fetch(cinema_id: str, target: date) -> Programme:
        from .seat_providers import MULTIKINO_CINEMAS

        if cinema_id == "amondo":
            from .amondo_schedule import fetch_screenings

            return await fetch_screenings(client, target)
        if cinema_id == "57":
            from .helios_probe import fetch_screenings

            return await fetch_screenings(client, target)
        if cinema_id in MULTIKINO_CINEMAS:
            with contextlib.redirect_stdout(QuietOutput()):
                validated = await multikino_calendar(cinema_id, target)
        else:
            with contextlib.redirect_stdout(QuietOutput()):
                instance = instances[cinema_id]
                if isinstance(instance, UjazdowskiAdapter):
                    rows, closed = await instance.fetch_programme(target, client)
                    if closed:
                        return CONFIRMED_CLOSED
                else:
                    rows = await instance.fetch_screenings(target, client)
            validated = [
                LegacyScreening.model_validate(row.model_dump()) for row in rows
            ]
        if database is not None:
            from .multikino_times import reconcile_booking_times

            await reconcile_booking_times(
                client, database, cinema_id, target, validated
            )
        if cinema_id in {"elektronik", "luna"}:
            # Embedded widget duplicates desktop/mobile entries, not screenings.
            validated = list(
                {(r.booking_url, r.starts_at): r for r in validated}.values()
            )
        return validated

    return fetch


async def fetch_with_retry(
    fetch: Fetch, cinema: str, target: date
) -> Programme:
    for attempt in range(2):
        try:
            return await fetch(cinema, target)
        except httpx.HTTPStatusError as error:
            if attempt or error.response.status_code < 500:
                raise
        except httpx.TransportError:
            if attempt:
                raise
        await asyncio.sleep(5)
    raise RuntimeError("Unreachable retry state")


async def collect(
    path: Path,
    cinema_ids: list[str],
    dates: list[date],
    fetch: Fetch,
    *,
    delay_seconds: float = 45,
    timeout_seconds: float = 180,
    on_scope: Callable[[dict[str, object]], None] | None = None,
) -> dict[str, object]:
    if not cinema_ids or not dates or len(set(cinema_ids)) != len(cinema_ids):
        raise ValueError("Nonempty unique cinema scopes are required.")
    if len(set(dates)) != len(dates):
        raise ValueError("Dates must be unique.")
    engine = database_engine(path, readonly=False)
    reader = database_engine(path, readonly=True)
    run_id = uuid4().hex
    started = False
    phase = "initialization"
    try:
        baseline = screenings_page(reader, limit=50000, offset=0, include_public=False)
        base_id = baseline.snapshot.id if baseline.snapshot else None
        rows = [
            LegacyScreening.model_validate(
                row.model_dump(include=set(LegacyScreening.model_fields))
            )
            for row in baseline.screenings
        ]
        with engine.begin() as connection:
            require_schema(connection)
            connection.execute(
                text(
                    "INSERT INTO fetch_runs (id, started_at_ms, status,planned_scopes) "
                    "VALUES (:id, :started, 'running',:planned)"
                ),
                {
                    "id": run_id,
                    "started": now_ms(),
                    "planned": len(cinema_ids) * len(dates),
                },
            )
        started = True
        accepted = 0
        elapsed = 0
        unknown_without_history = 0
        attempted = 0
        cooldown = False
        for cinema_id in cinema_ids:
            for target in dates:
                # Tęcza owns monthly HTTP pacing; cached calendar reads need no wait.
                if attempted and not cooldown and cinema_id != "tecza":
                    await asyncio.sleep(delay_seconds)
                attempted += 1
                previous = [
                    row for row in rows if scope_matches(row, cinema_id, target)
                ]
                began = perf_counter()
                count = 0
                previous_upcoming = None
                fetched_upcoming = None
                error_type = None
                outcome = "fetch_error"
                try:
                    if cooldown:
                        raise CollectionCooldown
                    programme = await asyncio.wait_for(
                        fetch_with_retry(fetch, cinema_id, target), timeout_seconds
                    )
                    closed = programme == CONFIRMED_CLOSED
                    fresh = programme if isinstance(programme, list) else []
                    observed = utc_datetime(now_ms())
                    for row in fresh:
                        if not scope_matches(row, cinema_id, target):
                            raise ValueError(
                                "Adapter returned a different cinema/date."
                            )
                        row.starts_at = utc_datetime(
                            utc_milliseconds(row.starts_at, "Europe/Warsaw")
                        )
                        row.scraped_at = observed
                    count = len(fresh)
                    previous_upcoming = sum(
                        utc_datetime(utc_milliseconds(r.starts_at, "Europe/Warsaw"))
                        >= observed
                        for r in previous
                    )
                    fetched_upcoming = sum(r.starts_at >= observed for r in fresh)
                    if closed:
                        if cinema_id != "ujazdowski":
                            raise ValueError(
                                "Closure evidence from an unsupported cinema."
                            )
                        outcome = CONFIRMED_CLOSED
                        rows = [
                            row
                            for row in rows
                            if not scope_matches(row, cinema_id, target)
                        ]
                        accepted += 1
                    elif not fresh:
                        if (
                            target == observed.astimezone(WARSAW).date()
                            and previous
                            and previous_upcoming == 0
                        ):
                            # All known starts have passed, not proof of sales closure.
                            # Retain rows/timestamps for ongoing late seat observations.
                            outcome = "day_elapsed_retained"
                            elapsed += 1
                        else:
                            outcome = "empty_unconfirmed"
                            if not previous:
                                unknown_without_history += 1
                    elif fetched_upcoming * 2 < previous_upcoming:
                        outcome = "count_drop_quarantined"
                    else:
                        outcome = "accepted"
                        rows = [
                            row
                            for row in rows
                            if not scope_matches(row, cinema_id, target)
                        ]
                        rows.extend(fresh)
                        accepted += 1
                except CollectionCooldown:
                    outcome = "cooldown_skipped"
                except TimeoutError:
                    outcome = "timeout"
                except httpx.HTTPStatusError as exc:
                    cooldown = exc.response.status_code in {403, 429}
                    error_type = f"HTTP {exc.response.status_code}"
                    outcome = (
                        "blocked"
                        if exc.response.status_code in {403, 429}
                        else "http_error"
                    )
                except Exception as exc:
                    error_type = type(exc).__name__
                result: dict[str, object] = {
                    "run_id": run_id,
                    "cinema_id": cinema_id,
                    "target_date": target.isoformat(),
                    "outcome": outcome,
                    "count": count,
                    "previous_count": len(previous),
                    "previous_upcoming": previous_upcoming,
                    "fetched_upcoming": fetched_upcoming,
                    "duration_ms": int((perf_counter() - began) * 1000),
                    "error_type": error_type,
                    "observed_at_ms": now_ms(),
                }
                phase = "record_scope"
                with engine.begin() as connection:
                    connection.execute(
                        text(
                            "INSERT INTO fetch_results (run_id, cinema_id, "
                            "target_date, "
                            "outcome, count, previous_count, duration_ms, error_type, "
                            "previous_upcoming, fetched_upcoming, observed_at_ms) "
                            "VALUES (:run_id, :cinema_id, "
                            ":target_date, "
                            ":outcome, :count, :previous_count, :duration_ms, "
                            ":error_type, :previous_upcoming, "
                            ":fetched_upcoming, :observed_at_ms)"
                        ),
                        result,
                    )
                print(json.dumps(result), flush=True)
                if on_scope is not None:
                    on_scope(result)
        status = (
            "complete"
            if accepted + elapsed + unknown_without_history == attempted
            and accepted + elapsed > 0
            else ("partial" if accepted + elapsed else "failed")
        )
        phase = "publish_snapshot"
        snapshot_id = None
        prepared = None
        if accepted and not rows and base_id is not None:
            raise ValueError(
                "Refusing to replace the entire schedule with an empty snapshot."
            )
        if accepted and rows:
            data = LegacySnapshot(generated_at=datetime.now(UTC), screenings=rows)
            prepared = prepare_snapshot(
                data, data.model_dump_json().encode(), "Europe/Warsaw"
            )
        with engine.begin() as connection:
            state = connection.execute(
                text("SELECT status FROM fetch_runs WHERE id=:id"), {"id": run_id}
            ).scalar_one()
            if state != "running":
                raise ValueError("Run was abandoned; refusing publication.")
            latest = connection.execute(
                text("SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1")
            ).scalar_one_or_none()
            if latest != base_id:
                raise ValueError(
                    "Snapshot changed during collection; refusing stale publication."
                )
            if prepared is not None:
                stored = store_prepared_snapshot(connection, prepared)
                snapshot_id = stored["snapshot_id"]
                from .publication_evidence import publish

                results = [
                    dict(r)
                    for r in connection.execute(
                        text("SELECT * FROM fetch_results WHERE run_id=:id"),
                        {"id": run_id},
                    ).mappings()
                ]
                publish(
                    connection, str(snapshot_id), prepared.scopes, results, "regular"
                )
                from .schedule_changes import reconcile

                reconcile(connection, run_id, str(snapshot_id), now_ms())
            connection.execute(
                text(
                    "UPDATE fetch_runs SET status=:status, finished_at_ms=:finished, "
                    "snapshot_id=:snapshot WHERE id=:id"
                ),
                {
                    "status": status,
                    "finished": now_ms(),
                    "snapshot": snapshot_id,
                    "id": run_id,
                },
            )
        return {
            "run_id": run_id,
            "status": status,
            "accepted_scopes": accepted,
            "elapsed_scopes": elapsed,
            "attempted_scopes": attempted,
            "snapshot_id": snapshot_id,
        }
    except BaseException as exc:
        code = getattr(getattr(exc, "orig", None), "sqlite_errorcode", None)
        error_type = (
            "database_busy"
            if (
                isinstance(exc, OperationalError)
                and code is not None
                and code & 255 == sqlite3.SQLITE_BUSY
            )
            else type(exc).__name__
        )
        if started:
            with engine.begin() as connection:
                connection.execute(
                    text(
                        "UPDATE fetch_runs SET status='interrupted', "
                        "finished_at_ms=:finished,error_type=:error, "
                        "failure_phase=:phase "
                        "WHERE id=:id AND status='running'"
                    ),
                    {
                        "id": run_id,
                        "finished": now_ms(),
                        "error": error_type,
                        "phase": phase,
                    },
                )
        raise
    finally:
        engine.dispose()
        reader.dispose()


def scope_matches(row: LegacyScreening, cinema_id: str, target: date) -> bool:
    instant = utc_datetime(utc_milliseconds(row.starts_at, "Europe/Warsaw"))
    return row.cinema_id == cinema_id and instant.astimezone(WARSAW).date() == target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--cinema", action="append", required=True, help="ID, repeatable; or all"
    )
    parser.add_argument(
        "--start", type=date.fromisoformat, default=datetime.now(WARSAW).date()
    )
    parser.add_argument("--days", type=int, choices=range(1, 15), default=1)
    args = parser.parse_args()
    cinemas, _ = legacy_catalog()
    selected = list(cinemas) if args.cinema == ["all"] else args.cinema
    if any(key not in cinemas for key in selected) or len(set(selected)) != len(
        selected
    ):
        parser.error("Choose unique configured cinema IDs, or --cinema all.")

    async def run() -> dict[str, object]:
        async with httpx.AsyncClient(
            timeout=30,
            follow_redirects=True,
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pl-PL,pl;q=0.9"},
        ) as client:
            return await collect(
                Settings.from_environment().database_path,
                selected,
                [args.start + timedelta(days=i) for i in range(args.days)],
                make_fetch(client, database=Settings.from_environment().database_path),
            )

    try:
        result = asyncio.run(run())
    except (SQLAlchemyError, SchemaUnavailable, ValueError):
        print(
            "Collection could not publish. "
            "Check migration, active runs and configuration.",
            file=sys.stderr,
        )
        raise SystemExit(2) from None
    print(json.dumps(result))
    if result["status"] != "complete":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
