import hashlib
import json
import sqlite3
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from cinema_agg.server.app import create_app
from cinema_agg.server.booking_identity import job_identity
from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.repository import screenings_page
from cinema_agg.server.seat_providers import PROVIDERS
from cinema_agg.server.settings import Settings

START = int(datetime(2026, 10, 12, 14, tzinfo=UTC).timestamp() * 1000)
NOW = START - 4 * 60_000
KINOTEKA = "https://bilety.kinoteka.pl/#/screen?screeningId=45951bf6-db5e-45f9-8164-e5a7bb45427b&cinemaId=9ef78349-db9c-4dfc-85aa-96d030082c0d"


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "public.sqlite3"
    migrate(path)
    rows = [dict(cinema_id=cinema, cinema_name=cinema, title_raw=title,
                 title_norm=title.casefold(), starts_at=datetime.fromtimestamp(START / 1000, UTC).isoformat(),
                 scraped_at=datetime.fromtimestamp((START - 3600_000) / 1000, UTC).isoformat(),
                 duration_min=120 if cinema == "kinoteka" else None, language="org", tags=[],
                 booking_url=url, poster_url=None)
            for cinema, title, url in [
                ("kinoteka", "Żółć", KINOTEKA),
                ("luna", "Tickets", "https://kinoluna.bilety24.pl/kup-bilety/?id=998448"),
                ("kultura", "Map", "https://rezerwacja.kinokultura.pl/MSI/OrderTickets.aspx?event_id=53555"),
                ("muranow", "Other", "https://kinomuranow.pl/film/other"),
            ]]
    source = tmp_path / "input.json"
    source.write_text(json.dumps(dict(generated_at=rows[0]["scraped_at"], screenings=rows)), encoding="utf-8")
    snapshot = import_snapshot(path, source, "UTC")["snapshot_id"]
    reader = database_engine(path, readonly=True)
    yield path, reader, snapshot, rows
    reader.dispose()


def add_job(dataset, cinema="kinoteka", *, state="done", offset=-5, purpose="scheduled",
            start=START, observations=()):
    path, _, _, rows = dataset
    row = next(r for r in rows if r["cinema_id"] == cinema)
    venue, event = job_identity(cinema, row["booking_url"])
    job = hashlib.sha256(f"{cinema}:{start}:{offset}:{purpose}".encode()).hexdigest()
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO seat_jobs (id,provider,cinema_id,provider_cinema,cinema_event,title,starts_at_ms,source_observed_ms,offset_minutes,purpose,due_at_ms,deadline_ms,state) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                   (job, PROVIDERS[cinema], cinema, venue, event, row["title_raw"], start,
                    START - 3600_000, offset, purpose, start + offset * 60000,
                    start + offset * 60000 + 120000, state))
        for i, observation in enumerate(observations):
            outcome, at, counts, details = observation
            db.execute("INSERT INTO seat_observations (id,job_id,attempted_at_ms,finished_at_ms,outcome,available,unavailable,capacity,http_status,diagnostics_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
                       (job[:20] + str(i), job, at, None if outcome == "running" else at + 100,
                        outcome, *(counts or (None, None, None)), 200, json.dumps(details)))
    return job


def page(dataset, now=NOW, **kwargs):
    return screenings_page(dataset[1], limit=200, offset=0, now=now, **kwargs)


def row_for(dataset, cinema="kinoteka", **kwargs):
    return next(r for r in page(dataset, **kwargs).screenings if r.cinema_id == cinema)


def test_unnumbered_remaining_tickets_are_distinct_from_numeric_seat_counts(dataset):
    add_job(dataset, cinema='luna', observations=[('availability_only', NOW-1000, None,
        dict(mode='unnumbered',ticket_option_displayed=True,remaining_tickets=32))])
    availability=row_for(dataset,'luna').availability
    assert availability.capability=='booking_only'
    assert availability.latest_valid.remaining_tickets==32
    assert availability.latest_valid.available is None
    assert availability.latest_valid.unavailable is None
    assert availability.latest_valid.capacity is None


def test_external_ticketing_exclusion_is_exact_and_preserves_history(dataset):
    add_job(dataset, observations=[("invalid_data", NOW - 1000, None, {})])
    venue, event = job_identity("kinoteka", KINOTEKA)
    with sqlite3.connect(dataset[0]) as db:
        db.execute("INSERT INTO seat_tracking_exclusions (cinema_id,provider_cinema,cinema_event,starts_at_ms,reason,verified_at_ms) VALUES (?,?,?,?,?,?)",
                   ("kinoteka", venue, event, START + 60000, "external_ticketing", NOW - 2000))
    assert row_for(dataset).availability.capability != "unsupported"
    with sqlite3.connect(dataset[0]) as db:
        db.execute("UPDATE seat_tracking_exclusions SET starts_at_ms=?", (START,))
    result = row_for(dataset).availability
    assert result.capability == "unsupported"
    assert result.collection_state == "unsupported"
    assert result.next_check_at is None
    assert result.latest_attempt.outcome == "invalid_data"


def test_counts_survive_failed_and_running_updates_without_private_diagnostics(dataset):
    add_job(dataset, offset=-15, observations=[("success", START - 900000, (0, 60, 60), {})])
    add_job(dataset, observations=[("network_error", START - 290000, None,
                                   {"transport_error": "dns_error", "response_text": "PRIVATE HTML", "session": "PRIVATE SESSION"})])
    add_job(dataset, state="running", offset=-2, observations=[("running", NOW - 1000, None, {})])
    row = row_for(dataset)
    a = row.availability
    assert a.latest_attempt.outcome == "network_error"
    assert a.latest_attempt.explanation_code == "dns_error"
    assert a.last_counts.available == 0
    assert a.last_counts.unavailable == 60
    assert a.booking_status == "open_observed"
    assert a.collection_state == "running"
    assert a.freshness.reason == "update_failed"
    assert "PRIVATE" not in page(dataset).model_dump_json()
    assert row.temporal_status == "upcoming"
    assert row.booking_link_kind == "direct"


def test_ticket_only_explicit_unavailable_and_unsupported(dataset):
    add_job(dataset, "luna", observations=[("availability_only", NOW - 1000, None, {"purchase_limit": 10})])
    add_job(dataset, "kultura", offset=-15, observations=[("success", START - 900000, (12, 48, 60), {})])
    add_job(dataset, "kultura", observations=[("sales_unavailable", NOW - 1000, None, {})])
    luna = row_for(dataset, "luna").availability
    assert luna.capability == "booking_only"
    assert luna.latest_valid.capacity is None and luna.last_counts is None
    kultura = row_for(dataset, "kultura").availability
    assert kultura.booking_status == "sales_unavailable"
    assert kultura.latest_valid.available is None
    assert kultura.last_counts.available == 12
    assert kultura.collection_state == "observed"
    unsupported = row_for(dataset, "muranow")
    assert unsupported.screening_key is None
    assert unsupported.availability.capability == "unsupported"
    assert unsupported.booking_link_kind == "details"


def test_missed_window_not_satisfied_by_diagnostic_and_later_retry_is_observed(dataset):
    add_job(dataset, state="missed", offset=-15)
    add_job(dataset, purpose="diagnostic", observations=[("success", NOW - 1000, (10, 20, 30), {})])
    a = row_for(dataset).availability
    assert a.collection_state == "missed"
    assert a.freshness.reason == "update_overdue"
    assert a.latest_attempt.purpose == "diagnostic"
    assert a.last_scheduled_attempt is None
    add_job(dataset, observations=[("network_error", NOW - 5000, None, {}),
                                   ("success", NOW - 1000, (9, 21, 30), {})])
    a = row_for(dataset).availability
    assert a.collection_state == "observed"
    assert a.last_scheduled_attempt.outcome == "success"
    with sqlite3.connect(dataset[0]) as db:
        assert db.execute("SELECT count(*) FROM seat_jobs WHERE state='missed'").fetchone()[0] == 1


def test_exact_start_identity_prevents_old_counts_and_survives_publications(dataset, tmp_path):
    add_job(dataset, start=START - 3600000,
            observations=[("success", NOW - 1000, (10, 20, 30), {})])
    old = row_for(dataset)
    assert old.availability.last_counts is None
    changed = dict(dataset[3][0], starts_at=datetime.fromtimestamp((START + 3600000) / 1000, UTC).isoformat())
    source = tmp_path / "next.json"
    source.write_text(json.dumps(dict(generated_at=datetime.fromtimestamp(NOW / 1000, UTC).isoformat(), screenings=[changed])), encoding="utf-8")
    import_snapshot(dataset[0], source, "UTC")
    new = page(dataset).screenings[0]
    assert new.screening_key != old.screening_key
    assert new.availability.last_counts is None
    historical = page(dataset, snapshot_id=dataset[2]).screenings[0]
    assert historical.screening_key == old.screening_key


def test_film_payload_safe_fields_and_runtime_scope(dataset):
    path, _, snapshot, _ = dataset
    payload = json.dumps(dict(display_title="Żółć", identity_status="tmdb_verified",
        poster_url="https://image.tmdb.org/t/p/w500/a.jpg", source_urls=["https://example.com/film?api_key=PRIVATE", "javascript:PRIVATE"],
        metadata=dict(original_title="Original", director="Director", runtime_minutes=90,
                      runtime_scope="base_film", genres="Drama", cast="Actor A, Actor B", tmdb_id=123,
                      description="PRIVATE DESCRIPTION", field_sources={"director": "https://example.com/film?token=PRIVATE", "session": "PRIVATE"})))
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO films VALUES ('film',123,?,?)", (NOW, NOW))
        db.execute("INSERT INTO film_payloads VALUES ('payload',?)", (payload,))
        db.execute("INSERT INTO screening_films VALUES (?,0,'film',?,'payload')", (snapshot, NOW))
    row = row_for(dataset)
    assert row.film.id == "film" and row.film.original_title == "Original"
    assert row.duration_min == 120 and row.film.runtime_minutes == 90
    assert row.film.runtime_scope == "base_film"
    assert row.poster_url.endswith("a.jpg")
    assert row.film.field_sources == {"director": "https://example.com/film"}
    assert row.film.missing_fields == []
    assert "PRIVATE" not in page(dataset).model_dump_json()
    assert page(dataset, q="original").total == 1


@pytest.mark.parametrize("details,expected", [({"sold_out_confirmed": True}, "sold_out_confirmed"),
    ({"sold_out_confirmed": "false"}, "sales_unavailable"), ({"finished": True}, "closed_confirmed")])
def test_explicit_flags_only(dataset, details, expected):
    add_job(dataset, "kultura", observations=[("sales_unavailable", NOW - 1000, None, details)])
    assert row_for(dataset, "kultura").availability.booking_status == expected


def test_legacy_explicit_sales_message_and_malformed_json(dataset):
    job = add_job(dataset, "luna", observations=[("invalid_data", NOW - 1000, None,
        {"response_text": "Sprzedaż nie jest aktywna. PRIVATE HTML"})])
    assert row_for(dataset, "luna").availability.booking_status == "sales_unavailable"
    with sqlite3.connect(dataset[0]) as db:
        db.execute("UPDATE seat_observations SET diagnostics_json='invalid json' WHERE job_id=?", (job,))
    assert row_for(dataset, "luna").availability.latest_valid is None


def test_next_window_unknown_and_removed_listing(dataset):
    job = add_job(dataset, state="pending", offset=0)
    a = row_for(dataset).availability
    assert a.latest_valid is None and a.capability == "unknown"
    assert a.freshness.reason == "no_observation"
    assert a.next_check_at.timestamp() * 1000 == START
    with sqlite3.connect(dataset[0]) as db:
        db.execute("UPDATE seat_jobs SET state='superseded' WHERE id=?", (job,))
        db.execute("INSERT INTO schedule_removals VALUES (?, 'verified-refresh', ?)", (job, NOW))
    assert row_for(dataset).schedule_status == "removed"


def test_unicode_literal_search_date_and_multi_cinema_http_filters(dataset):
    with TestClient(create_app(Settings(database_path=dataset[0]))) as client:
        response = client.get("/api/v1/screenings", params={"q": "ŻÓŁĆ", "date": "2026-10-12"})
        assert response.status_code == 200 and response.json()["total"] == 1
        assert response.json()["timezone"] == "Europe/Warsaw"
        assert client.get("/api/v1/screenings", params={"q": "%"}).json()["total"] == 0
        assert client.get("/api/v1/screenings", params=[("cinema_ids", "luna"), ("cinema_ids", "muranow")]).json()["total"] == 2
        assert client.get("/api/v1/screenings", params={"date": "not-a-date"}).status_code == 422
        assert client.get("/api/v1/screenings", params={"q": "x" * 201}).status_code == 422
        assert client.get("/api/v1/screenings", params=[("cinema_ids", "luna")] * 24).status_code == 422


def test_revision_query_uses_index(dataset):
    with dataset[1].connect() as db:
        plan = db.execute(text("EXPLAIN QUERY PLAN SELECT * FROM seat_jobs WHERE provider='kinoteka' AND provider_cinema='venue' AND cinema_event='event' AND starts_at_ms=1")).all()
        assert "ix_seat_public_revision" in str(plan)


def test_warsaw_date_filter_handles_25_hour_dst_day(dataset):
    instants = ["2026-10-24T21:59:59+00:00", "2026-10-24T22:00:00+00:00",
                "2026-10-25T22:59:59+00:00", "2026-10-25T23:00:00+00:00"]
    with sqlite3.connect(dataset[0]) as db:
        for ordinal, instant in enumerate(instants):
            db.execute("UPDATE screenings SET starts_at_ms=? WHERE snapshot_id=? AND ordinal=?",
                       (int(datetime.fromisoformat(instant).timestamp() * 1000), dataset[2], ordinal))
    with TestClient(create_app(Settings(database_path=dataset[0]))) as client:
        result = client.get("/api/v1/screenings", params={"date": "2026-10-25"}).json()
    assert result["total"] == 2
    assert {r["cinema_id"] for r in result["screenings"]} == {"luna", "kultura"}


def test_maximum_page_and_stable_identity_across_refresh(dataset, tmp_path):
    original = row_for(dataset).screening_key
    rows = [dict(dataset[3][0])]
    rows += [dict(dataset[3][2], title_raw=f"Film {i}", title_norm=f"film {i}",
                  booking_url=f"https://rezerwacja.kinokultura.pl/MSI/OrderTickets.aspx?event_id={60000+i}")
             for i in range(199)]
    source = tmp_path / "large.json"
    source.write_text(json.dumps(dict(generated_at=datetime.fromtimestamp(NOW / 1000, UTC).isoformat(), screenings=rows)), encoding="utf-8")
    import_snapshot(dataset[0], source, "UTC")
    result = page(dataset)
    assert result.total == 200 and len(result.screenings) == 200
    assert result.screenings[0].screening_key == original


def test_malformed_count_does_not_erase_previous_valid_counts(dataset):
    add_job(dataset, offset=-15, observations=[("success", START - 900000, (10, 20, 30), {})])
    add_job(dataset, observations=[("success", NOW - 1000, (10, 5990, 6000), {})])
    a = row_for(dataset).availability
    assert a.latest_attempt.outcome == "invalid_data"
    assert a.last_counts.capacity == 30
    assert a.freshness.reason == "update_failed"


def test_saved_luna_ended_sales_is_closed_in_public_projection_without_rewriting(dataset):
    details = {'response_text': 'Sprzedaż biletów na to wydarzenie została zakończona. PRIVATE'}
    job = add_job(dataset, 'luna', observations=[('invalid_data', NOW - 1000, None, details)])
    a = row_for(dataset, 'luna').availability
    assert a.booking_status == 'closed_confirmed'
    assert a.latest_valid.kind == 'closed_confirmed'
    assert 'PRIVATE' not in page(dataset).model_dump_json()
    with sqlite3.connect(dataset[0]) as db:
        assert db.execute('SELECT outcome FROM seat_observations WHERE job_id=?', (job,)).fetchone()[0] == 'invalid_data'


@pytest.mark.parametrize('phase,status,expected', [('seat_map',400,'sold_out_confirmed'), ('screening',400,'unknown'), ('seat_map',500,'unknown')])
def test_saved_multikino_explicit_soldout_projection_is_scoped(dataset, phase, status, expected):
    path, _, _, rows = dataset
    row = next(r for r in rows if r['cinema_id'] == 'luna')
    url = 'https://www.multikino.pl/rezerwacja-biletow/podsumowanie/0040/HO00002931/111463'
    row.update(cinema_id='0040', booking_url=url)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE screenings SET cinema_id='0040',booking_url=? WHERE cinema_id='luna'", (url,))
    details={'phase': phase,'provider_message': '<p><strong>Reason:</strong> seats sold out</p>','response_text': 'PRIVATE'}
    job = add_job(dataset, '0040', observations=[('upstream_error',NOW - 1000,None,details)])
    with sqlite3.connect(path) as db:
        db.execute('UPDATE seat_observations SET http_status=? WHERE job_id=?', (status,job))
    a = row_for(dataset,'0040').availability
    assert a.booking_status == expected
    assert 'PRIVATE' not in page(dataset).model_dump_json()
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT outcome FROM seat_observations WHERE job_id=?', (job,)).fetchone()[0] == 'upstream_error'

@pytest.mark.parametrize('message', [
    'sprzedaż biletów na to wydarzenie została zakończona',
    'Sprzedaż biletów na to wydarzenie została\n zakończona',
])
def test_unusual_saved_luna_ended_text_remains_technical_in_api(dataset, message):
    add_job(dataset, 'luna', observations=[('invalid_data', NOW - 1000, None, {'response_text': message})])
    assert row_for(dataset,'luna').availability.booking_status == 'unknown'


def test_unusual_saved_multikino_soldout_whitespace_remains_technical_in_api(dataset):
    path, _, _, rows = dataset
    row = next(r for r in rows if r['cinema_id'] == 'luna')
    url = 'https://www.multikino.pl/rezerwacja-biletow/podsumowanie/0040/HO00002931/111463'
    row.update(cinema_id='0040',booking_url=url)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE screenings SET cinema_id='0040',booking_url=? WHERE cinema_id='luna'",(url,))
    details={'phase':'seat_map','provider_message':'<p><strong>Reason:</strong> seats\n sold out</p>'}
    job=add_job(dataset,'0040',observations=[('upstream_error',NOW-1000,None,details)])
    with sqlite3.connect(path) as db:
        db.execute('UPDATE seat_observations SET http_status=400 WHERE job_id=?',(job,))
    assert row_for(dataset,'0040').availability.booking_status == 'unknown'
