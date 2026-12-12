"""One bounded recovery pass for transient failures, never a full batch replay."""

import asyncio
from datetime import date
from pathlib import Path

from sqlalchemy import text

from .collector import Fetch, collect
from .database import database_engine
from .schedule_sources import SUCCESSFUL_OUTCOMES

TRANSIENT = {
    "ConnectError",
    "ReadError",
    "WriteError",
    "RemoteProtocolError",
    "ConnectTimeout",
    "ReadTimeout",
    "WriteTimeout",
    "PoolTimeout",
}


async def repair_transient_scopes(
    path: Path, result: dict[str, object], *, fetch: Fetch
) -> dict[str, object]:
    if result.get("status") != "partial":
        return result
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            scopes = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT * FROM fetch_results WHERE run_id=:id ORDER BY "
                        "cinema_id,target_date"
                    ),
                    {"id": result["run_id"]},
                ).mappings()
            ]
    finally:
        engine.dispose()
    failures = [
        s
        for s in scopes
        if not (
            s["outcome"] in SUCCESSFUL_OUTCOMES
            or (s["outcome"] == "empty_unconfirmed" and s["previous_count"] == 0)
        )
    ]
    eligible = [
        s
        for s in failures
        if s["outcome"] == "timeout"
        or (s["outcome"] == "fetch_error" and s["error_type"] in TRANSIENT)
        or (s["outcome"] == "http_error" and str(s["error_type"]).startswith("HTTP 5"))
    ][:2]
    if not eligible:
        return result
    # No database transaction is held during provider pacing or network calls.
    await asyncio.sleep(30)
    repaired = 0
    for index, scope in enumerate(eligible):
        if index:
            await asyncio.sleep(5)
        repair = await collect(
            path,
            [scope["cinema_id"]],
            [date.fromisoformat(scope["target_date"])],
            fetch,
            timeout_seconds=30,
        )
        repaired += repair["status"] == "complete"
    return {
        **result,
        "status": "complete_after_repair" if repaired == len(failures) else "partial",
        "original_status": "partial",
        "repair_attempted_scopes": len(eligible),
        "repaired_scopes": repaired,
    }
