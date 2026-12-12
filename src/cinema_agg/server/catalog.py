"""Bounded catalog/date reads; row counts never imply successful collection."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal, cast
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import Engine, text

from .contracts import SnapshotView, utc_datetime
from .database import require_schema
from .repository import SnapshotNotFound
from .schedule_sources import SCHEDULE_CINEMAS, VERIFIED_OUTCOMES
from .seat_providers import NAMES, PROVIDERS

WARSAW = ZoneInfo("Europe/Warsaw")


class CinemaView(BaseModel):
    id: str
    name: str
    seat_tracking_enabled: bool
    restriction: str | None = None


class CinemaCatalog(BaseModel):
    cinemas: list[CinemaView]


def cinema_catalog() -> CinemaCatalog:
    return CinemaCatalog(
        cinemas=[
            CinemaView(
                id=key,
                name=NAMES[key],
                seat_tracking_enabled=key in PROVIDERS,
                restriction="IMAX screenings only" if key == "1060" else None,
            )
            for key in SCHEDULE_CINEMAS
        ]
    )


class ScopeView(BaseModel):
    cinema_id: str
    stored_screenings: int
    verification: Literal[
        "verified", "elapsed_retained", "retained", "stored_unverified", "unverified"
    ]
    published_fetch_outcome: str | None = None
    attempted_at: datetime | None = None
    last_verified_at: datetime | None = None
    verified_source_snapshot_id: str | None = None
    verified_source_kind: Literal["regular", "horizon"] | None = None
    verification_inherited: bool = False


class DateView(BaseModel):
    date: date
    stored_screenings: int
    cinemas: list[ScopeView]


class DateCatalog(BaseModel):
    as_of: datetime
    timezone: str = "Europe/Warsaw"
    snapshot: SnapshotView | None
    start_date: date
    days: int
    dates: list[DateView]


def date_catalog(
    engine: Engine,
    *,
    snapshot_id: str | None,
    start_date: date | None,
    days: int,
    cinema_id: str | None,
    now: int | None = None,
) -> DateCatalog:
    instant = utc_datetime(now) if now is not None else datetime.now(UTC)
    start = start_date or instant.astimezone(WARSAW).date()
    selected = [cinema_id] if cinema_id is not None else list(SCHEDULE_CINEMAS)
    counts: dict[tuple[str, str], int] = {}
    evidence: dict[tuple[str, str], dict[str, object]] = {}
    with engine.connect() as connection, connection.begin():
        require_schema(connection)
        snapshot = (
            connection.execute(
                text(
                    "SELECT * FROM imports WHERE id NOT IN (SELECT snapshot_id FROM "
                    "snapshot_expirations) "
                    + ("AND id=:snapshot_id " if snapshot_id is not None else "")
                    + "ORDER BY generated_at_ms DESC LIMIT 1"
                ),
                {"snapshot_id": snapshot_id},
            )
            .mappings()
            .first()
        )
        if snapshot is None and snapshot_id is not None:
            raise SnapshotNotFound
        if snapshot is not None:
            driver = connection.connection.driver_connection
            assert driver is not None
            driver.create_function(
                "public_warsaw_date",
                1,
                lambda ms: utc_datetime(ms).astimezone(WARSAW).date().isoformat(),
                deterministic=True,
            )
            lower = datetime.combine(start, datetime.min.time(), WARSAW)
            upper = datetime.combine(
                start + timedelta(days=days), datetime.min.time(), WARSAW
            )
            rows = connection.execute(
                text(
                    "SELECT cinema_id, public_warsaw_date(starts_at_ms) AS day, "
                    "count(*) AS n FROM screenings WHERE snapshot_id=:snapshot "
                    "AND starts_at_ms>=:lower "
                    "AND starts_at_ms<:upper GROUP BY cinema_id, day"
                ),
                {
                    "snapshot": snapshot["id"],
                    "lower": int(lower.timestamp() * 1000),
                    "upper": int(upper.timestamp() * 1000),
                },
            ).mappings()
            counts = {(str(r["cinema_id"]), str(r["day"])): int(r["n"]) for r in rows}
            # Only results belonging to this publication are evidence for its rows.
            # Staged horizon results and newer unpublished attempts are not proof.
            results = connection.execute(
                text(
                    "SELECT f.cinema_id,f.target_date,f.outcome,f.observed_at_ms "
                    "FROM fetch_results f JOIN fetch_runs r ON r.id=f.run_id "
                    "WHERE r.snapshot_id=:snapshot "
                    "AND r.status IN ('complete','partial') "
                    "ORDER BY r.finished_at_ms"
                ),
                {"snapshot": snapshot["id"]},
            ).mappings()
            evidence = {
                (str(r["cinema_id"]), str(r["target_date"])): dict(r) for r in results
            }
            durable = connection.execute(
                text("SELECT * FROM snapshot_scope_evidence WHERE snapshot_id=:id"),
                {"id": snapshot["id"]},
            ).mappings()
            evidence.update(
                {(str(r["cinema_id"]), str(r["target_date"])): dict(r) for r in durable}
            )
    dates = []
    for index in range(days):
        day = start + timedelta(days=index)
        scopes = []
        for key in selected:
            count = counts.get((key, day.isoformat()), 0)
            result = evidence.get((key, day.isoformat()))
            outcome = str(result["outcome"]) if result else None
            verification: Literal[
                "verified",
                "elapsed_retained",
                "retained",
                "stored_unverified",
                "unverified",
            ] = "stored_unverified" if count else "unverified"
            if outcome in VERIFIED_OUTCOMES:
                verification = "verified"
            elif outcome == "day_elapsed_retained":
                verification = "elapsed_retained"
            elif result:
                verification = "retained" if count else "unverified"
            scopes.append(
                ScopeView(
                    cinema_id=key,
                    stored_screenings=count,
                    verification=verification,
                    published_fetch_outcome=outcome,
                    attempted_at=utc_datetime(int(str(result["observed_at_ms"])))
                    if result and result["observed_at_ms"] is not None
                    else None,
                    last_verified_at=utc_datetime(int(str(result["verified_at_ms"])))
                    if result and result.get("verified_at_ms") is not None
                    else None,
                    verified_source_snapshot_id=str(result["source_snapshot_id"])
                    if result and result.get("source_snapshot_id")
                    else None,
                    verified_source_kind=cast(
                        Literal["regular", "horizon"] | None, result.get("source_kind")
                    )
                    if result
                    else None,
                    verification_inherited=bool(
                        result
                        and result.get("source_snapshot_id")
                        and snapshot
                        and result["source_snapshot_id"] != snapshot["id"]
                    ),
                )
            )
        dates.append(
            DateView(
                date=day,
                stored_screenings=sum(s.stored_screenings for s in scopes),
                cinemas=scopes,
            )
        )
    return DateCatalog(
        as_of=instant,
        start_date=start,
        days=days,
        dates=dates,
        snapshot=SnapshotView(
            id=snapshot["id"],
            generated_at=utc_datetime(snapshot["generated_at_ms"]),
            imported_at=utc_datetime(snapshot["imported_at_ms"]),
            source_timezone=snapshot["source_timezone"],
            row_count=snapshot["row_count"],
        )
        if snapshot is not None
        else None,
    )
