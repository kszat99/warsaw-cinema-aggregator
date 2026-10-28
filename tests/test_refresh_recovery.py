import asyncio
from datetime import date

import httpx
import pytest
from sqlalchemy import text

from cinema_agg.server import collector, refresh_recovery
from cinema_agg.server.database import database_engine
from test_collector import row, setup


@pytest.mark.parametrize("failure", ["http", "network", "empty", "blocked"])
def test_only_transient_failed_scope_is_retried_and_original_evidence_remains(
    tmp_path, monkeypatch, failure
):
    path = setup(tmp_path, [row(cinema="second")])

    async def no_wait(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_wait)

    async def initial(cinema, target):
        if cinema == "first":
            return [row(cinema="first")]
        if failure == "empty":
            return []
        if failure == "network":
            raise httpx.ConnectError("private upstream context")
        response = httpx.Response(
            503 if failure == "http" else 403,
            request=httpx.Request("GET", "https://example.com/?secret=not-for-logs"),
        )
        response.raise_for_status()

    result = asyncio.run(
        collector.collect(
            path,
            ["first", "second"],
            [date(2026, 9, 29)],
            initial,
            delay_seconds=0,
        )
    )
    calls = []

    async def recovery(cinema, target):
        calls.append((cinema, target))
        return [row(cinema=cinema, day=target.isoformat(), title="Recovered")]

    repaired = asyncio.run(
        refresh_recovery.repair_transient_scopes(path, result, fetch=recovery)
    )
    assert calls == (
        [("second", date(2026, 9, 29))] if failure in {"http", "network"} else []
    )
    assert repaired["status"] == ("complete_after_repair" if calls else "partial")
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            assert (
                db.execute(
                    text("SELECT status FROM fetch_runs WHERE id=:id"),
                    {"id": result["run_id"]},
                ).scalar_one()
                == "partial"
            )
            error = db.execute(
                text(
                    "SELECT error_type FROM fetch_results WHERE run_id=:id AND cinema_id='second'"
                ),
                {"id": result["run_id"]},
            ).scalar_one()
            if failure == "http":
                assert error == "HTTP 503"
            assert "secret" not in str(error)
    finally:
        engine.dispose()


def test_recovery_is_capped_at_two_scopes_and_does_not_repeat_forever(
    tmp_path, monkeypatch
):
    path = setup(tmp_path)

    async def no_wait(_):
        pass

    monkeypatch.setattr(asyncio, "sleep", no_wait)

    async def initial(cinema, target):
        if cinema == "good":
            return [row(cinema=cinema)]
        raise httpx.ConnectError("transient")

    result = asyncio.run(
        collector.collect(
            path, ["good", "a", "b", "c"], [date(2026, 9, 29)], initial, delay_seconds=0
        )
    )
    calls = []

    async def recovery(cinema, target):
        calls.append(cinema)
        raise httpx.ConnectError("still down")

    repaired = asyncio.run(
        refresh_recovery.repair_transient_scopes(path, result, fetch=recovery)
    )
    assert repaired["status"] == "partial"
    assert repaired["repair_attempted_scopes"] == 2
    assert set(calls) == {"a", "b"}
    assert len(calls) == 4  # existing one transport retry per scoped collection
