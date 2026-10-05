import asyncio
import sqlite3
from datetime import date, datetime

from sqlalchemy import text

from cinema_agg.server.alerts import format_alert_message
from cinema_agg.server.collector import collect
from cinema_agg.server.database import database_engine
from cinema_agg.server.horizon import (
    future_dates,
    horizon_health,
    publish_horizon,
    save_status,
)
from cinema_agg.server.pilot_health import horizon_explanation
from test_collector import page, row, setup

NOW = int(datetime.fromisoformat("2026-09-29T10:00:00+02:00").timestamp() * 1000)
DAY = "2026-10-01"


def scope(day=DAY, outcome="accepted", count=1):
    return dict(cinema_id="kinoteka", target_date=day, outcome=outcome, count=count)


def test_future_dates_complete_warsaw_horizon_across_month_boundary():
    dates = future_dates(date(2026, 10, 25))
    assert len(dates) == 12
    assert dates[0] == date(2026, 10, 27)
    assert dates[-1] == date(2026, 11, 7)


def test_publication_rebases_and_never_overwrites_near_term(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka", title="Old near")])

    async def fetch(cinema, target):
        return [row(cinema=cinema, day=str(target), title="Updated near")]

    asyncio.run(
        collect(path, ["kinoteka"], [date(2026, 9, 29)], fetch, delay_seconds=0)
    )
    published = publish_horizon(
        path,
        [
            row(cinema="kinoteka", day=DAY, title="Future"),
            row(cinema="kinoteka", title="Stale near from staging"),
        ],
        [scope(), scope(day="2026-09-29")],
        NOW,
    )
    assert published["accepted_scopes"] == 1
    assert {r.title_raw for r in page(path).screenings} == {"Updated near", "Future"}
    assert (
        page(path).collection["status"] == "complete"
    )  # Horizon did not replace near refresh evidence.


def test_quarantined_and_empty_future_scopes_retain_live_schedule(tmp_path):
    previous = [
        row(cinema="kinoteka", day=DAY, title=f"Existing {i}") for i in range(6)
    ]
    path = setup(tmp_path, previous)
    result = publish_horizon(
        path, [row(cinema="kinoteka", day=DAY, title="Unexpected drop")], [scope()], NOW
    )
    assert result["snapshot_id"] is None
    assert result["scope_issues"][0]["outcome"] == "count_drop_quarantined"
    result = publish_horizon(
        path, [], [scope(outcome="empty_unconfirmed", count=0)], NOW
    )
    assert result["scope_issues"][0]["previous_count"] == 6
    assert len(page(path).screenings) == 6


def test_unknown_empty_future_date_is_not_confirmed_empty_or_fake_data(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    result = publish_horizon(
        path, [], [scope(outcome="empty_unconfirmed", count=0)], NOW
    )
    assert result["snapshot_id"] is None
    assert result["scope_issues"] == []
    assert len(page(path).screenings) == 1


def test_midnight_rollover_protects_new_tomorrow(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka", day=DAY, title="Live tomorrow")])
    after_midnight = int(
        datetime.fromisoformat("2026-09-30T00:01:00+02:00").timestamp() * 1000
    )
    result = publish_horizon(
        path,
        [row(cinema="kinoteka", day=DAY, title="Old staged")],
        [scope()],
        after_midnight,
    )
    assert result["accepted_scopes"] == 0
    assert page(path).screenings[0].title_raw == "Live tomorrow"


def test_horizon_bounds_current_snapshot_but_preserves_history_and_source_time(
    tmp_path,
):
    path = setup(
        tmp_path,
        [
            row(cinema="kinoteka", day="2026-09-25", title="Old history"),
            row(cinema="kinoteka", title="Near"),
        ],
    )
    incoming = row(cinema="kinoteka", day=DAY, title="Future")
    incoming.scraped_at = datetime.fromisoformat("2026-09-29T08:00:00+02:00")
    publish_horizon(path, [incoming], [scope()], NOW)
    rows = page(path).screenings
    assert {r.title_raw for r in rows} == {"Near", "Future"}
    future = next(r for r in rows if r.title_raw == "Future")
    assert future.scraped_at == incoming.scraped_at
    engine = database_engine(path, readonly=True)
    with engine.connect() as db:
        assert (
            db.execute(
                text("SELECT count(*) FROM screenings WHERE title_raw='Old history'")
            ).scalar_one()
            == 1
        )
    engine.dispose()


def test_live_snapshot_serialization_has_no_write_lock(tmp_path, monkeypatch):
    from cinema_agg.server import collector

    path = setup(tmp_path, [row()])
    real_prepare = collector.prepare_snapshot
    acquired = []

    def prepare(*args):
        with sqlite3.connect(path, timeout=0) as other:
            other.execute("BEGIN IMMEDIATE")
            other.rollback()
        acquired.append(True)
        return real_prepare(*args)

    monkeypatch.setattr(collector, "prepare_snapshot", prepare)

    async def fetch(cinema, target):
        return [row(title="Fresh")]

    asyncio.run(collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0))
    assert acquired == [True]


def test_status_and_alert_identify_future_failure_without_claiming_seat_outage(
    tmp_path,
):
    path = tmp_path / "main.sqlite3"
    save_status(
        path,
        dict(
            status="partial",
            phase="complete",
            started_at_ms=NOW,
            last_success_at_ms=None,
            attempted_scopes=276,
            planned_scopes=276,
            accepted_scopes=10,
            outcomes={"empty_unconfirmed": 230},
            scope_issues=[
                dict(
                    cinema_id="muranow",
                    target_date=DAY,
                    outcome="timeout",
                    previous_count=4,
                )
            ],
        ),
    )
    data = {"horizon": horizon_health(path, NOW)}
    message = format_alert_message("horizon_refresh_attention", data)
    assert "Today/tomorrow" in message
    assert "Kinomuranów" in message and "timeout" in message and DAY in message
    assert "previous schedule retained (4 rows)" in message
    assert "do not prove no screenings" in message
    assert "276/276" in message
    assert horizon_explanation(data)


def test_horizon_status_detects_stale_stuck_and_invalid(tmp_path):
    path = tmp_path / "main.sqlite3"
    assert horizon_health(path, NOW)["status"] == "not_configured"
    save_status(path, dict(status="running", started_at_ms=NOW))
    assert horizon_health(path, NOW + 6 * 60 * 60_000)["status"] == "stuck"
    save_status(
        path, dict(status="complete", started_at_ms=NOW, last_success_at_ms=NOW)
    )
    assert horizon_health(path, NOW + 37 * 60 * 60_000)["status"] == "stale"
    (tmp_path / "horizon-status.json").write_text("invalid")
    assert horizon_health(path, NOW)["status"] == "invalid"


def test_enabled_monitor_detects_missing_status(tmp_path):
    path = tmp_path / "main.sqlite3"
    (tmp_path / "horizon-enabled").touch()
    assert horizon_health(path, NOW)["status"] == "missing"


def test_running_retry_does_not_claim_recovery(tmp_path):
    from cinema_agg.server.alerts import format_resolved_message

    path = tmp_path / "main.sqlite3"
    save_status(path, dict(status="running", previous_problem=True, started_at_ms=NOW))
    message = format_alert_message(
        "horizon_refresh_attention", {"horizon": horizon_health(path, NOW)}
    )
    assert "not yet recovered" in message
    save_status(
        path,
        dict(
            status="complete",
            started_at_ms=NOW,
            last_success_at_ms=NOW,
            accepted_scopes=20,
        ),
    )
    message = format_resolved_message(
        "horizon_refresh_attention", {"horizon": horizon_health(path, NOW)}
    )
    assert "20" in message and "condition cleared" in message
