import asyncio
import json
import sqlite3
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
import httpx

from cinema_agg.server.collector import collect, make_fetch
from cinema_agg.server.contracts import LegacyScreening
from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.repository import screenings_page


def row(cinema="example", day="2026-09-29", title="Old"):
    return LegacyScreening(
        cinema_id=cinema,
        cinema_name=cinema,
        title_raw=title,
        title_norm=title.lower(),
        starts_at=f"{day}T20:00:00+02:00",
        scraped_at="2026-09-27T10:00:00+02:00",
        booking_url="https://example.com/book",
    )


def setup(tmp_path, rows=None):
    path = tmp_path / "test.sqlite3"
    migrate(path)
    if rows:
        source = tmp_path / "source.json"
        source.write_text(
            json.dumps(
                {
                    "generated_at": "2026-09-27T10:00:00+02:00",
                    "screenings": [r.model_dump(mode="json") for r in rows],
                }
            )
        )
        import_snapshot(path, source, "Europe/Warsaw")
    return path


def page(path):
    engine = database_engine(path, readonly=True)
    try:
        return screenings_page(engine, limit=200, offset=0)
    finally:
        engine.dispose()


def test_fresh_scope_replaces_only_that_cinema_and_day(tmp_path):
    path = setup(tmp_path, [row(), row(day="2026-09-30"), row(cinema="untouched")])

    async def fetch(cinema, target):
        return [row(title="Fresh")]

    result = asyncio.run(
        collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
    )
    assert result["status"] == "complete"
    result_page = page(path)
    assert sorted(r.title_raw for r in result_page.screenings) == [
        "Fresh",
        "Old",
        "Old",
    ]
    fresh = next(r for r in result_page.screenings if r.title_raw == "Fresh")
    assert fresh.scraped_at != row().scraped_at
    assert result_page.collection["status"] == "complete"
    assert result_page.collection["snapshot_id"] == result_page.snapshot.id


@pytest.mark.parametrize('clock,has_previous,expected', [
    ('2026-09-29T18:01:00+00:00',True,'complete'),
    ('2026-09-29T17:59:00+00:00',True,'failed'),
    ('2026-09-28T21:00:00+00:00',True,'failed'),
    ('2026-09-30T01:00:00+00:00',True,'failed'),
    ('2026-09-29T18:01:00+00:00',False,'failed'),
])
def test_empty_elapsed_day_retains_history_but_upcoming_unknown_stay_unconfirmed(
    tmp_path,monkeypatch,clock,has_previous,expected
):
    from cinema_agg.server import collector
    path=setup(tmp_path,[row()] if has_previous else None)
    original=page(path)
    monkeypatch.setattr(collector,'now_ms',lambda:int(datetime.fromisoformat(clock).timestamp()*1000))
    async def fetch(*args):
        return []
    result=asyncio.run(collect(path,['example'],[date(2026,9,29)],fetch,delay_seconds=0))
    assert result['status']==expected
    after=page(path)
    assert after.screenings==original.screenings
    assert after.snapshot==original.snapshot
    with sqlite3.connect(path) as db:
        outcome=db.execute('SELECT outcome FROM fetch_results').fetchone()[0]
    assert outcome==('day_elapsed_retained' if expected=='complete' else 'empty_unconfirmed')


@pytest.mark.parametrize(
    "failure", ["empty", "exception", "wrong_scope", "drop", "timeout"]
)
def test_bad_scope_keeps_last_good_data(tmp_path, failure):
    path = setup(tmp_path, [row(title=str(i)) for i in range(5)])
    original = page(path)

    async def fetch(cinema, target):
        if failure == "empty":
            return []
        if failure == "exception":
            raise RuntimeError("private diagnostic")
        if failure == "wrong_scope":
            return [row(cinema="wrong")]
        if failure == "timeout":
            await asyncio.sleep(1)
        return [row(title="Too few")]

    result = asyncio.run(
        collect(
            path,
            ["example"],
            [date(2026, 9, 29)],
            fetch,
            delay_seconds=0,
            timeout_seconds=0.01,
        )
    )
    after = page(path)
    assert result["status"] == "failed"
    assert after.snapshot.id == original.snapshot.id
    assert after.screenings == original.screenings
    assert after.collection["status"] == "failed"
    assert "private diagnostic" not in str(after.collection)


def test_partial_run_preserves_failed_day_but_publishes_good_day(tmp_path):
    path = setup(tmp_path, [row(), row(day="2026-09-30")])

    async def fetch(cinema, target):
        if target.day == 30:
            raise TimeoutError()
        return [row(title="Fresh")]

    result = asyncio.run(
        collect(
            path,
            ["example"],
            [date(2026, 9, 29), date(2026, 9, 30)],
            fetch,
            delay_seconds=0,
        )
    )
    assert result["status"] == "partial"
    assert sorted(r.title_raw for r in page(path).screenings) == ["Fresh", "Old"]


def test_failed_first_run_is_visible_without_a_snapshot(tmp_path):
    path = setup(tmp_path)

    async def fetch(cinema, target):
        return []

    asyncio.run(collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0))
    response = page(path)
    assert response.snapshot is None
    assert response.collection["status"] == "failed"


def test_cancellation_does_not_publish_and_releases_run_lock(tmp_path):
    path = setup(tmp_path, [row()])
    original = page(path).snapshot.id

    async def fetch(cinema, target):
        raise asyncio.CancelledError()

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(
            collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
        )
    assert page(path).snapshot.id == original
    with sqlite3.connect(path) as connection:
        assert (
            connection.execute("SELECT status FROM fetch_runs").fetchone()[0]
            == "interrupted"
        )


def test_concurrent_collector_is_rejected(tmp_path):
    path = setup(tmp_path, [row()])

    async def fetch(cinema, target):
        return [row(title="Fresh")]

    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO fetch_runs (id,started_at_ms,status) VALUES ('active',1,'running')"
        )
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        asyncio.run(
            collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
        )
    assert page(path).collection["status"] == "running"


def test_abandoned_run_cannot_publish(tmp_path):
    path = setup(tmp_path, [row()])
    original = page(path).snapshot.id

    async def fetch(cinema, target):
        with sqlite3.connect(path) as connection:
            connection.execute("UPDATE fetch_runs SET status='interrupted'")
        return [row(title="Fresh")]

    with pytest.raises(ValueError, match="abandoned"):
        asyncio.run(
            collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
        )
    assert page(path).snapshot.id == original


def test_changed_snapshot_is_not_overwritten(tmp_path):
    path = setup(tmp_path, [row()])

    async def fetch(cinema, target):
        source = tmp_path / "newer.json"
        source.write_text(
            json.dumps(
                {
                    "generated_at": "2026-09-28T10:00:00+02:00",
                    "screenings": [row(title="Concurrent").model_dump(mode="json")],
                }
            )
        )
        import_snapshot(path, source, "Europe/Warsaw")
        return [row(title="Fresh")]

    with pytest.raises(ValueError, match="changed"):
        asyncio.run(
            collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
        )
    assert page(path).screenings[0].title_raw == "Concurrent"


def test_explicit_rate_limit_stops_remaining_requests(tmp_path):
    path = setup(tmp_path, [row()])
    calls = []

    async def fetch(cinema, target):
        calls.append(target)
        response = httpx.Response(
            429, request=httpx.Request("GET", "https://example.com")
        )
        raise httpx.HTTPStatusError(
            "limited", request=response.request, response=response
        )

    asyncio.run(
        collect(
            path,
            ["example"],
            [date(2026, 9, 29), date(2026, 9, 30)],
            fetch,
            delay_seconds=0,
        )
    )
    assert len(calls) == 1
    assert [r["outcome"] for r in page(path).collection["results"]] == [
        "blocked",
        "cooldown_skipped",
    ]


@pytest.fixture(autouse=True)
def fixed_collection_clock(monkeypatch):
    monkeypatch.setattr(
        "cinema_agg.server.collector.now_ms",
        lambda: int(
            datetime.fromisoformat("2026-09-29T10:00:00+02:00").timestamp() * 1000
        ),
    )


@pytest.mark.parametrize("future_count,expected", [(2, "complete"), (0, "failed")])
def test_elapsed_rows_do_not_mask_real_future_losses(tmp_path, future_count, expected):
    old = [
        row(title=f"Past{i}").model_copy(
            update={"starts_at": datetime.fromisoformat("2026-09-29T09:00:00+02:00")}
        )
        for i in range(8)
    ]
    upcoming = [row(title=f"Future{i}") for i in range(2)]
    path = setup(tmp_path, old + upcoming)

    async def fetch(cinema, target):
        # Success drops only elapsed rows; failure returns many past rows but no future.
        return upcoming if future_count else old

    result = asyncio.run(
        collect(path, ["example"], [date(2026, 9, 29)], fetch, delay_seconds=0)
    )
    assert result["status"] == expected
    with sqlite3.connect(path) as db:
        counts = db.execute(
            "SELECT previous_upcoming,fetched_upcoming FROM fetch_results"
        ).fetchone()
    assert counts == (2, future_count)


def test_server_kultura_uses_booking_repertoire_without_mobile_duplicates():
    from cinema_agg.server.collector import make_fetch

    html = """<div class="movies-movie"><h2 class="movies-movie__single__title">Obcy (Kultura)</h2>
    <a class="js-link-popup" data-event="53507" href="/MSI/Default.aspx?event_id=53507&amp;typetran=0">15:15</a>
    <a class="js-link-popup" data-event="53507" href="/MSI/Default.aspx?event_id=53507&amp;typetran=0">15:15</a></div>"""

    def handler(request):
        assert request.url.host == "rezerwacja.kinokultura.pl"
        assert request.url.params["date"] == "2026-10-02"
        return httpx.Response(200, text=html)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await make_fetch(client)("kultura", date(2026, 10, 2))

    rows = asyncio.run(run())
    assert len(rows) == 1
    assert "/MSI/OrderTickets.aspx?event_id=53507" in rows[0].booking_url


@pytest.mark.parametrize(
    "case", ["closed", "wrong_day", "missing_date", "mixed", "showtime", "blank", "http_error"]
)
def test_ujazdowski_closure_requires_exact_dated_programme(case):
    target = date(2026, 11, 18)
    active = datetime(2026, 11, 17 if case == "wrong_day" else 18,
                      tzinfo=ZoneInfo("Europe/Warsaw"))
    nav = f'<a class="cal-nav-day active" href="/kino/repertuar?ut={int(active.timestamp())}"></a>'
    card = '<a class="event-list-day-box"><div class="title">Kino nieczynne</div>'
    if case == "showtime":
        card += '<div class="hours">18:00</div>'
    card += '</a>'
    if case == "mixed":
        card += '<a class="event-list-day-box"><em>Film</em><div class="hours">20:00</div></a>'
    html = (
        f'<nav id="calendar-nav">{nav if case != "missing_date" else ""}</nav>'
        f'<div id="calendar-items">{card if case != "blank" else ""}</div>'
    )

    def handler(request):
        assert request.url.host == "u-jazdowski.pl"
        assert request.url.params["ut"] == "1794960000"
        return httpx.Response(404 if case == "http_error" else 200, text=html)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await make_fetch(client)("ujazdowski", target)

    result = asyncio.run(run())
    if case == "closed":
        assert result == "confirmed_closed"
    else:
        assert isinstance(result, list)


def test_regular_closure_publishes_verified_empty_and_preserves_old_snapshot(tmp_path):
    target = date(2026, 11, 18)
    path = setup(tmp_path, [
        row(cinema="ujazdowski", day=str(target)),
        row(cinema="kinoteka", day=str(target), title="Other cinema"),
    ])
    old = page(path).snapshot.id

    async def fetch(cinema, day):
        assert (cinema, day) == ("ujazdowski", target)
        return "confirmed_closed"

    result = asyncio.run(collect(path, ["ujazdowski"], [target], fetch))
    assert result["status"] == "complete"
    assert result["accepted_scopes"] == 1
    assert [r.title_raw for r in page(path).screenings] == ["Other cinema"]
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT count(*) FROM screenings WHERE snapshot_id=? AND cinema_id='ujazdowski'", (old,)
        ).fetchone() == (1,)
        assert db.execute(
            "SELECT outcome,stored_count,verified_at_ms IS NOT NULL FROM snapshot_scope_evidence"
        ).fetchone() == ("confirmed_closed", 0, 1)
