import asyncio
from datetime import datetime, timedelta
from types import SimpleNamespace

import httpx
from sqlalchemy import text

from cinema_agg.server import horizon, alerts
from cinema_agg.server.notification_text import screening_message, service_message
from cinema_agg.server.pilot_health import report
from cinema_agg.server.settings import Settings
from cinema_agg.server.schedule_sources import SCHEDULE_CINEMAS
from test_seat_pilot import NOW, engine  # noqa: F401


def test_running_refresh_uses_recent_completed_listing_uncertainty(engine, tmp_path):
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO fetch_runs(id,started_at_ms,finished_at_ms,status,planned_scopes) VALUES('prior',:now,:now,'partial',:scopes),('running',:later,NULL,'running',:scopes)"
            ),
            {"now": NOW, "later": NOW + 1000, "scopes": 2 * len(SCHEDULE_CINEMAS)},
        )
        for i in range(2 * len(SCHEDULE_CINEMAS)):
            db.execute(
                text(
                    "INSERT INTO fetch_results(run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES('prior',:id,'2026-09-29',:outcome,:count,1,1,:now)"
                ),
                {
                    "id": str(i),
                    "outcome": "accepted" if i else "empty_unconfirmed",
                    "count": 1 if i else 0,
                    "now": NOW,
                },
            )
    data = report(tmp_path / "seats.sqlite3", NOW + 2000)
    assert "schedule_listing_uncertainty" in data["issues"]
    assert not {"schedule_refresh_stale", "latest_refresh_failed_or_partial"} & set(
        data["issues"]
    )
    assert data["refresh"]["latest"]["status"] == "running"
    with engine.begin() as db:
        db.execute(
            text("UPDATE fetch_results SET outcome='fetch_error' WHERE cinema_id='0'")
        )
    assert (
        "schedule_refresh_stale"
        in report(tmp_path / "seats.sqlite3", NOW + 2000)["issues"]
    )


def test_scope_retry_budget_persists_and_other_date_can_recover(tmp_path, monkeypatch):
    from test_collector import setup, row, page

    path = setup(tmp_path)
    today = datetime.now(horizon.WARSAW).date()
    target = str(today + timedelta(days=2))
    issues = [
        dict(cinema_id=v, target_date=target, outcome=o, previous_count=1)
        for v, o in [("kinoteka", "fetch_error"), ("luna", "empty_unconfirmed")]
    ]
    horizon.save_status(
        path,
        dict(
            status="partial",
            phase="complete",
            started_at_ms=horizon.now_ms(),
            scope_issues=issues,
            scopes=[dict(i) for i in issues],
            accepted_scopes=0,
        ),
    )
    calls = []

    async def fetch(cinema, day):
        calls.append(cinema)
        if cinema == "kinoteka":
            raise httpx.ConnectError("private transport details")
        return [row(cinema=cinema, day=str(day), title="Recovered scope")]

    async def no_sleep(_):
        pass

    monkeypatch.setattr(horizon, "make_fetch", lambda *a, **k: fetch)
    monkeypatch.setattr(horizon.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(
        horizon,
        "importlib",
        SimpleNamespace(
            import_module=lambda _: SimpleNamespace(
                flock=lambda *a: None, LOCK_EX=1, LOCK_NB=2
            )
        ),
    )
    result = asyncio.run(horizon.retry_failed_scopes(path))
    assert result == dict(repaired_scopes=1, status="partial")
    assert [r.title_raw for r in page(path).screenings if r.cinema_id == "luna"] == [
        "Recovered scope"
    ]
    state = horizon.horizon_health(path, horizon.now_ms())
    assert len(state["scope_issues"]) == 1
    assert state["scope_retries"]["kinoteka|" + target]["attempts"] == 1
    count = len(calls)
    asyncio.run(horizon.retry_failed_scopes(path))
    assert len(calls) == count  # Hourly backoff survives a second process invocation.
    state["scope_retries"]["kinoteka|" + target].update(attempts=3, next_at_ms=0)
    horizon.save_status(path, state)
    asyncio.run(horizon.retry_failed_scopes(path))
    assert len(calls) == count  # Exhausted attempts do not hammer the provider.


def test_short_booking_alert_does_not_invent_sold_out():
    message = screening_message(
        dict(
            cinema_id="amondo",
            title="Bez końca",
            starts_at_ms=NOW,
            last_failure_ms=NOW,
            last_outcome="listing_absent",
            last_diagnostics_json="{}",
            recovery=None,
            booking_url="https://kinoamondo.pl/repertuar/",
        )
    )
    assert message.startswith("BOOKING UNAVAILABLE")
    assert "not confirmed" in message and "No valid seat count" in message
    assert "Exception types" not in message and "Booking:" in message
    assert len(message) < 700


def test_short_schedule_alert_has_scope_impact_retry_and_link():
    message = service_message(
        "horizon_refresh_attention",
        dict(
            horizon=dict(
                scope_issues=[
                    dict(
                        cinema_id="luna",
                        target_date="2026-11-05",
                        outcome="fetch_error",
                        previous_count=8,
                    )
                ]
            )
        ),
    )
    assert (
        "Kino Luna" in message and "2026-11-05" in message and "retained: 8" in message
    )
    assert "up to 3" in message and "b24_day=2026-11-05" in message
    assert "Today/tomorrow" in message and "rolling 24-hour" not in message


def test_pending_seat_retry_does_not_send_an_open_alert(engine, tmp_path, monkeypatch):
    incident = dict(
        fingerprint="seat:retry",
        title="Film",
        cinema_id="amondo",
        starts_at_ms=NOW + 600000,
        last_failure_ms=NOW,
        last_outcome="network_error",
        recovery=None,
        retry_pending=True,
    )
    monkeypatch.setattr(
        alerts, "report", lambda *a, **k: dict(issues=[], seat_incidents=[incident])
    )
    sent = []
    monkeypatch.setattr(
        alerts, "send_telegram", lambda *a: (sent.append(a) or True, None)
    )
    alerts.evaluate_alerts(tmp_path / "seats.sqlite3", NOW, Settings())
    assert sent == []
    incident["retry_pending"] = False
    alerts.evaluate_alerts(tmp_path / "seats.sqlite3", NOW + 60000, Settings())
    assert len(sent) == 1


def test_price_and_backup_advisories_explain_scope_and_action():
    prices = service_message(
        "ticket_prices_attention",
        {
            "ticket_prices": {
                "providers": [{"provider": "iluzjon", "cooldown_until_ms": NOW}],
                "errors": [
                    {
                        "cinema_id": "iluzjon",
                        "reason": "http_500",
                        "booking_url": "https://bilety.kinoiluzjon.pl/",
                    }
                ],
            }
        },
    )
    assert "http_500" in prices and "https://bilety.kinoiluzjon.pl/" in prices
    assert "schedules and seats are separate" in prices
    backup = service_message(
        "backup_storage_budget",
        {
            "storage": {
                "backup_bytes": 7 * 1024**3,
                "backup_budget_bytes": 6 * 1024**3,
                "disk_free_bytes": 22 * 1024**3,
            }
        },
    )
    assert "7.00 GiB" in backup and "6 GiB" in backup and "22.0 GiB" in backup
    assert "not evidence that a backup failed" in backup


def test_freshness_alerts_identify_expired_prices_and_rating_retry():
    p = service_message(
        "ticket_prices_attention",
        {
            "ticket_prices": {
                "next24h": dict(
                    scheduled=100, displayable=60, stale=30, stale_over_30m=20
                ),
                "freshness_attention": True,
            }
        },
    )
    assert (
        "60/100" in p
        and "30 expired" in p
        and "previously verified prices expired" in p
    )
    r = service_message(
        "ratings_enrichment_attention",
        {
            "generated_at": "2026-12-09T10:00:00+01:00",
            "ratings_enrichment": {
                "sources": [
                    dict(
                        source="letterboxd",
                        collected=100,
                        active=110,
                        stale=2,
                        configuration_errors=0,
                    )
                ],
                "stale_records": [
                    dict(
                        source="letterboxd",
                        tmdb_id=404,
                        outcome="timeout",
                        next_attempt_ms=NOW,
                        source_url="https://letterboxd.com/film/the-straight-story/",
                    )
                ],
                "providers": [dict(source="letterboxd", cooldown_until_ms=0)],
            },
        },
    )
    assert "timeout" in r and "next eligible retry" in r and "the-straight-story" in r
