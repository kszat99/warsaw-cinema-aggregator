import json
from datetime import UTC, datetime

import httpx
import pytest
from sqlalchemy import text

from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.seat_pilot import (
    MINUTE,
    booking_identity,
    claim,
    finish,
    plan,
    probe,
    status,
)

NOW = 1790700000000
CINEMA = "9ef78349-db9c-4dfc-85aa-96d030082c0d"
EVENT = "8b7a71ce-0961-4dd3-a621-4314dba4fe95"
URL = f"https://bilety.kinoteka.pl/#/screen?screeningId={EVENT}&cinemaId={CINEMA}"


def test_busy_save_retries_same_observation_without_duplicates(engine, monkeypatch):
    import sqlite3
    from sqlalchemy.exc import OperationalError
    from cinema_agg.server import seat_pilot
    plan(engine, NOW)
    job = claim(engine, NOW)
    real_finish = seat_pilot.finish
    calls = []
    def temporarily_busy(*args):
        calls.append(1)
        if len(calls) == 1:
            error = sqlite3.OperationalError('private details')
            error.sqlite_errorcode = sqlite3.SQLITE_BUSY
            raise OperationalError('secret SQL', {}, error)
        return real_finish(*args)
    monkeypatch.setattr(seat_pilot, 'finish', temporarily_busy)
    monkeypatch.setattr(seat_pilot.time, 'sleep', lambda _: None)
    result = dict(outcome='success', available=10, unavailable=2, capacity=12,
                  http_status=200, cooldown_ms=0)
    assert seat_pilot.save_observation(engine, job, result, NOW + 100)
    assert not seat_pilot.save_observation(engine, job, result, NOW + 200)
    with engine.connect() as db:
        assert db.execute(text('SELECT count(*) FROM seat_observations WHERE job_id=:id'),
                          {'id': job['id']}).scalar_one() == 1


def test_failed_task_does_not_escape_or_log_private_exception(capsys):
    from concurrent.futures import Future
    from cinema_agg.server.seat_pilot import complete_task
    future = Future()
    future.set_exception(RuntimeError('secret URL or SQL'))
    complete_task(future, 'cinema_city')
    output = capsys.readouterr().out
    assert json.loads(output)['event'] == 'seat_task_failed'
    assert 'secret' not in output


@pytest.mark.parametrize('code,expected_calls', [(5, 2), (11, 1)])
def test_save_retries_are_bounded_and_only_for_busy(monkeypatch, code, expected_calls):
    import sqlite3
    from sqlalchemy.exc import OperationalError
    from cinema_agg.server import seat_pilot
    calls = []
    def failing(*args):
        calls.append(1)
        error = sqlite3.OperationalError('private')
        error.sqlite_errorcode = code
        raise OperationalError('private', {}, error)
    monkeypatch.setattr(seat_pilot, 'finish', failing)
    monkeypatch.setattr(seat_pilot.time, 'sleep', lambda _: None)
    with pytest.raises(OperationalError):
        seat_pilot.save_observation(None, {'id': 'job'}, {}, NOW)
    assert len(calls) == expected_calls


def test_wisla_planning_is_durable_and_provider_scoped(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='wisla', "
                "booking_url='https://wisla.novekino.pl/MSI/OrderTickets.aspx?event_id=123'"
            )
        )
    plan(engine, NOW)
    plan(engine, NOW)
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM seat_jobs")).scalar_one() == 2
        assert set(
            db.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5, -2}
        assert (
            db.execute(text("SELECT provider FROM seat_jobs LIMIT 1")).scalar_one()
            == "msi_wisla"
        )
    job = claim(engine, NOW)
    assert job["cinema_event"] == "123"
    assert finish(
        engine,
        job,
        dict(
            outcome="success",
            available=10,
            unavailable=2,
            capacity=12,
            http_status=200,
            cooldown_ms=0,
        ),
        NOW + 100,
    )


@pytest.fixture
def engine(tmp_path):
    path = tmp_path / "seats.sqlite3"
    migrate(path)
    stamp = lambda ms: datetime.fromtimestamp(ms / 1000, UTC).isoformat()
    source = tmp_path / "source.json"
    source.write_text(
        json.dumps(
            {
                "generated_at": stamp(NOW - MINUTE),
                "screenings": [
                    {
                        "cinema_id": "kinoteka",
                        "cinema_name": "Kinoteka",
                        "title_raw": "Example",
                        "title_norm": "example",
                        "starts_at": stamp(NOW + 5 * MINUTE),
                        "scraped_at": stamp(NOW - MINUTE),
                        "booking_url": URL,
                    }
                ],
            }
        )
    )
    import_snapshot(path, source, "UTC")
    value = database_engine(path, readonly=False)
    yield value
    value.dispose()


def test_offsets_deduplicate_and_survive_restart(engine):
    plan(engine, NOW)
    plan(engine, NOW)
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT count(*) FROM seat_jobs")).scalar_one() == 4
        )
        assert set(
            connection.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5, 0, 5, 40}
    first = claim(engine, NOW)
    assert first["offset_minutes"] == -5
    assert claim(engine, NOW + 1) is None
    assert finish(
        engine,
        first,
        {
            "outcome": "success",
            "available": 20,
            "unavailable": 5,
            "capacity": 25,
            "http_status": 200,
            "cooldown_ms": 0,
        },
        NOW + 100,
    )
    assert claim(engine, NOW + MINUTE) is None
    assert status(engine)["outcomes"] == {"success": 1}


def test_expired_claim_is_recorded_and_fenced(engine):
    plan(engine, NOW)
    first = claim(engine, NOW)
    assert claim(engine, NOW + 3 * MINUTE) is None
    assert not finish(engine, first, {}, NOW + 3 * MINUTE)
    assert status(engine)["outcomes"] == {"interrupted": 1}
    assert status(engine)["jobs"]["missed"] == 1


def test_diagnostic_is_separate_from_scheduled(engine):
    plan(engine, NOW)
    plan(engine, NOW, diagnostic=True)
    job = claim(engine, NOW, diagnostic_only=True)
    assert job["purpose"] == "diagnostic"
    assert status(engine)["jobs"]["pending"] == 4


@pytest.mark.parametrize(
    "url",
    [
        "http://bilety.kinoteka.pl/?screeningId=x",
        "https://localhost/?screeningId=x",
        URL.replace(EVENT, "../../private"),
        URL + "&screeningId=" + EVENT,
    ],
)
def test_only_valid_provider_ids_and_origin(url):
    with pytest.raises(ValueError):
        booking_identity(url)


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"seatsLeft": None, "totalOccupied": 2},
        {"seatsLeft": True, "totalOccupied": 2},
        {"seatsLeft": 2, "totalOccupied": -1},
        {"seatsLeft": 0, "totalOccupied": 0},
    ],
)
def test_invalid_counts_are_not_zeroes(payload):
    with httpx.Client(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, json=payload))
    ) as client:
        result = probe(client, {"provider_cinema": CINEMA, "cinema_event": EVENT})
    assert result["outcome"] == "invalid_data"
    assert result["available"] is None and result["capacity"] is None


def test_endpoint_counts_and_404_semantics():
    def handle(request):
        assert request.method == "GET"
        assert request.url.host == "restapi.kinoteka.pl"
        assert request.url.path.endswith(f"/screening/{EVENT}/occupancy")
        return httpx.Response(200, json={"seatsLeft": 20, "totalOccupied": 5})

    job = {"provider_cinema": CINEMA, "cinema_event": EVENT}
    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        assert probe(client, job)["capacity"] == 25
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(404))
    ) as client:
        result = probe(client, job)
        assert result["outcome"] == "upstream_error"
        assert result["unavailable"] is None


def test_rate_limit_cooldown_is_persistent(engine):
    plan(engine, NOW)
    job = claim(engine, NOW)
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(429, headers={"Retry-After": "1800"})
        )
    ) as client:
        result = probe(client, job)
    finish(engine, job, result, NOW + 1)
    assert claim(engine, NOW + 5 * MINUTE) is None
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM seat_provider_status WHERE provider='kinoteka'"
                )
            ).scalar_one()
            >= NOW + 30 * MINUTE
        )


def test_ambiguous_event_start_does_not_schedule(engine):
    with engine.begin() as connection:
        connection.execute(
            text("""INSERT INTO screenings
            SELECT snapshot_id, ordinal+1, cinema_id, cinema_name, title_raw, title_norm,
            starts_at_ms+3600000, scraped_at_ms, duration_min, language,tags,booking_url,poster_url
            FROM screenings""")
        )
    assert plan(engine, NOW) == 0
    assert status(engine)["jobs"] == {}


def test_retire_future_unattempted_wisla_post_start_jobs(engine, monkeypatch):
    from cinema_agg.server.seat_pilot import PROVIDER_OFFSETS

    monkeypatch.setitem(PROVIDER_OFFSETS, "msi_wisla", (-5, -2, 0, 5))
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='wisla', booking_url='https://wisla.novekino.pl/MSI/OrderTickets.aspx?event_id=123'"
            )
        )
    plan(engine, NOW)
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE seat_jobs SET state='superseded' WHERE offset_minutes IN (0,5)"
            )
        )
    monkeypatch.setitem(PROVIDER_OFFSETS, "msi_wisla", (-5, -2))
    plan(engine, NOW + 6 * MINUTE)
    with engine.connect() as db:
        states = dict(
            db.execute(
                text(
                    "SELECT offset_minutes,state FROM seat_jobs WHERE offset_minutes IN (0,5)"
                )
            ).all()
        )
    assert states == {0: "superseded", 5: "superseded"}
    plan(engine, NOW + 6 * MINUTE)
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM seat_jobs")).scalar_one() == 4


def test_atlantic_plans_independent_provider_and_start_checks(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='atlantic', booking_url='https://atlantic.novekino.pl/MSI/OrderTickets.aspx?event_id=123'"
            )
        )
    plan(engine, NOW)
    plan(engine, NOW)
    with engine.connect() as db:
        assert set(
            db.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5}
        assert (
            db.execute(text("SELECT DISTINCT provider FROM seat_jobs")).scalar_one()
            == "msi_atlantic"
        )


def test_kultura_plans_deduplicated_cutoff_experiment(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='kultura', booking_url='https://rezerwacja.kinokultura.pl/MSI/OrderTickets.aspx?event_id=53507'"
            )
        )
    plan(engine, NOW)
    plan(engine, NOW)
    with engine.connect() as db:
        assert set(
            db.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5, 0, 5}
        assert (
            db.execute(text("SELECT DISTINCT provider FROM seat_jobs")).scalar_one()
            == "msi_kultura"
        )


def test_elektronik_plans_all_booking_modes_without_title_filter(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='elektronik', "
                "title_raw='Kura (Mała Sala)', "
                "booking_url='https://kinoelektronik.pl/kup-bilety/?id=998200'"
            )
        )
    plan(engine, NOW)
    plan(engine, NOW)
    with engine.connect() as db:
        assert set(
            db.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5, 0, 5}
        assert (
            db.execute(text("SELECT DISTINCT provider FROM seat_jobs")).scalar_one()
            == "bilety24_elektronik"
        )


def test_luna_schedule_uses_reduced_availability_offsets(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='luna', booking_url='https://kinoluna.bilety24.pl/kup-bilety/?id=994969'"
            )
        )
    plan(engine, NOW)
    with engine.connect() as db:
        assert set(
            db.execute(text("SELECT offset_minutes FROM seat_jobs")).scalars()
        ) == {-5, 0, 5}
        assert (
            db.execute(text("SELECT DISTINCT provider FROM seat_jobs")).scalar_one()
            == "bilety24_luna"
        )
    from cinema_agg.server.seat_providers import OFFSETS, DISPATCH_GROUPS

    assert OFFSETS["bilety24_luna"] == (-1440, -360, -60, -5, 0, 5)
    assert DISPATCH_GROUPS["bilety24"] == ("bilety24_elektronik", "bilety24_luna")
