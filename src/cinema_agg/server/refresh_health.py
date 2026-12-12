"""Keep uncertain listings distinct from a stopped or technically failing refresh."""

from pathlib import Path
from typing import Any

from sqlalchemy import text

from .database import database_engine
from .schedule_sources import SUCCESSFUL_OUTCOMES, VERIFIED_OUTCOMES


def completion_result(
    path: Path, result: dict[str, object], now: int
) -> dict[str, object]:
    if result.get("status") != "partial":
        return result
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            latest = (
                db.execute(
                    text("SELECT * FROM fetch_runs WHERE id=:id"),
                    {"id": result["run_id"]},
                )
                .mappings()
                .one()
            )
            scopes = [
                dict(r)
                for r in db.execute(
                    text("SELECT * FROM fetch_results WHERE run_id=:id"),
                    {"id": result["run_id"]},
                ).mappings()
            ]
            if listing_uncertainty_only(dict(latest), scopes, now):
                return {
                    **result,
                    "status": "completed_with_listing_uncertainty",
                    "original_status": "partial",
                }
            return result
    finally:
        engine.dispose()


def listing_uncertainty_only(
    latest: Any, scopes: list[dict[str, Any]], now: int
) -> bool:
    if (
        not latest
        or latest.get("status") != "partial"
        or not latest.get("finished_at_ms")
        or now - latest["finished_at_ms"] > 7 * 3600000
        or len(scopes) != latest.get("planned_scopes")
        or not any(s["outcome"] in VERIFIED_OUTCOMES for s in scopes)
    ):
        return False
    problems = [
        s
        for s in scopes
        if s["outcome"] not in SUCCESSFUL_OUTCOMES
        and not (s["outcome"] == "empty_unconfirmed" and s["previous_count"] == 0)
    ]
    return bool(problems) and all(s["outcome"] == "empty_unconfirmed" for s in problems)
