import json
import sqlite3
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy import event

from cinema_agg.server import discovery, discovery_upcoming as upcoming, ratings
from cinema_agg.server.app import create_app
from cinema_agg.server.discovery_views import DiscoveryFilm, discovery_page
from cinema_agg.server.film_enrichment import publish, select_work
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.screening_history import preserve
from cinema_agg.server.settings import Settings
from test_film_enrichment_worker import dataset, group  # noqa: F401


def film_dataset(dataset):
    path, engine, snapshot, now = dataset
    _, selected = select_work(engine, now, 1)
    publish(engine, snapshot, selected, [group(123)], now)
    with engine.begin() as db:
        identity = db.execute(
            text("SELECT id FROM films WHERE tmdb_id=123")
        ).scalar_one()
        # Both a historical and a future showing for the same film.
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='1074',booking_url='https://tickets.cinema-city.pl/order/123?lang=pl' WHERE ordinal=0"
            )
        )
        db.execute(
            text("UPDATE screenings SET starts_at_ms=:past WHERE ordinal=0"),
            {"past": now - discovery.DAY},
        )
    return path, engine, snapshot, now, identity


def observation(engine, now, offset, unavailable, *, outcome="success", cinema="1074"):
    start = now - discovery.DAY
    job = f"job{offset}{outcome}{cinema}"
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO seat_jobs(id,cinema_event,provider_cinema,title,starts_at_ms,source_observed_ms,"
                "offset_minutes,purpose,due_at_ms,deadline_ms,state,provider,cinema_id) "
                "VALUES(:id,'123',:cinema,'Film A',:start,:start,:offset,'scheduled',:due,:deadline,'done','cinema_city',:cinema)"
            ),
            dict(
                id=job,
                cinema=cinema,
                start=start,
                offset=offset,
                due=start + offset * 60000,
                deadline=start + (offset + 2) * 60000,
            ),
        )
        db.execute(
            text(
                "INSERT INTO seat_observations(id,job_id,attempted_at_ms,finished_at_ms,outcome,available,unavailable,capacity) "
                "VALUES(:id,:id,:attempt,:finish,:outcome,:free,:taken,:capacity)"
            ),
            dict(
                id=job,
                attempt=start + offset * 60000,
                finish=start + offset * 60000 + 1000,
                outcome=outcome,
                free=100 - unavailable if unavailable is not None else None,
                taken=unavailable,
                capacity=100 if unavailable is not None else None,
            ),
        )


def test_final_sample_only_failures_do_not_erase_counts_and_revisions_do_not_multiply(
    dataset,
):
    path, engine, snapshot, now, identity = film_dataset(dataset)
    observation(engine, now, -5, 20)
    observation(engine, now, 5, 40)
    observation(engine, now, 10, None, outcome="network_error")
    # Historic post-cutoff samples do not supersede the configured eligible sample.
    observation(engine, now, 40, 80)
    with engine.begin() as db:
        rows = [
            dict(r)
            for r in db.execute(
                text(
                    "SELECT s.*,f.film_id,f.payload_id,f.enriched_at_ms FROM screenings s JOIN screening_films f ON f.snapshot_id=s.snapshot_id AND f.ordinal=s.ordinal"
                )
            ).mappings()
        ]
        preserve(db, rows, now - 10 * discovery.DAY)
    result = discovery.build_local(engine, now)
    assert result["status"] == "published"
    lists = {r.kind: r for r in discovery_page(engine, now).lists}
    ranked = lists["popular"].items[0]
    assert ranked.film_id == identity
    assert ranked.unavailable_seats == 40
    assert ranked.measured_screenings == ranked.known_screenings == 1
    assert (
        lists["arrivals"].items == []
    )  # durable older evidence, not migration-time novelty
    assert discovery.build_local(engine, now)["status"] == "unchanged"


def test_partial_coverage_first_seen_and_cleanup_survive(dataset):
    path, engine, snapshot, now, identity = film_dataset(dataset)
    observation(engine, now, -5, 20)
    # Move second film A screening into the measured window, then preserve a future
    # showing via a distinct revision; two known past events, one sampled event.
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='1061',booking_url='https://tickets.cinema-city.pl/order/456?lang=pl',starts_at_ms=:past WHERE ordinal=1"
            ),
            {"past": now - discovery.DAY},
        )
    discovery.build_local(engine, now)
    page = discovery_page(engine, now)
    popular = next(r for r in page.lists if r.kind == "popular")
    assert popular.partial_coverage
    assert popular.items[0].known_screenings == 2
    with engine.connect() as db:
        first = db.execute(
            text("SELECT first_seen_ms FROM film_discovery WHERE film_id=:id"),
            {"id": identity},
        ).scalar_one()
    # Empty later body cannot reset durable first-discovery evidence.
    with engine.begin() as db:
        db.execute(text("DELETE FROM screening_films"))
        db.execute(text("DELETE FROM screenings"))
    discovery.build_local(engine, now + 3600000)
    with engine.connect() as db:
        assert (
            db.execute(
                text("SELECT first_seen_ms FROM film_discovery WHERE film_id=:id"),
                {"id": identity},
            ).scalar_one()
            == first
        )


def test_arrivals_are_first_discovered_not_production_release_and_api_is_read_only(
    dataset,
):
    path, engine, snapshot, now, identity = film_dataset(dataset)
    discovery.build_local(engine, now)
    arrivals = next(
        r for r in discovery_page(engine, now).lists if r.kind == "arrivals"
    )
    assert [i.film_id for i in arrivals.items] == [identity]
    with TestClient(create_app(Settings(database_path=path))) as client:
        response = client.get("/api/v1/discovery")
        assert response.status_code == 200
        assert response.json()["scope"] == "all_tracked_cinemas"
        movies = client.get("/api/v1/movies", params={"film_id": identity}).json()
        assert movies["total_screenings"] == 2
        assert len(movies["movies"]) == 1
        assert client.get("/api/v1/movies?film_id=invalid").status_code == 422


def test_windows_use_complete_warsaw_days_through_dst():
    now = int(datetime.fromisoformat("2026-10-27T12:00:00+01:00").timestamp() * 1000)
    start, end = discovery.windows(now)
    assert (
        datetime.fromtimestamp(start / 1000, discovery.WARSAW).isoformat()
        == "2026-10-20T00:00:00+02:00"
    )
    assert (
        datetime.fromtimestamp(end / 1000, discovery.WARSAW).isoformat()
        == "2026-10-27T00:00:00+01:00"
    )
    assert end - start == 169 * 3600000


def test_republication_keeps_film_link_only_for_unchanged_screening(dataset):
    path, engine, snapshot, now = dataset
    _, selected = select_work(engine, now, 1)
    publish(engine, snapshot, selected, [group(123)], now)
    source = path.parent / "source.json"
    data = json.loads(source.read_text(encoding="utf-8"))
    refreshed = datetime.fromisoformat(data["generated_at"]) + timedelta(minutes=1)
    data["generated_at"] = refreshed.isoformat()
    for row in data["screenings"]:
        row["scraped_at"] = refreshed.isoformat()
    data["screenings"][1]["poster_url"] = "https://example.com/other.jpg"
    source.write_text(json.dumps(data), encoding="utf-8")
    new = import_snapshot(path, source, "UTC")["snapshot_id"]
    with engine.connect() as db:
        links = db.execute(
            text("SELECT ordinal,film_id FROM screening_films WHERE snapshot_id=:id"),
            {"id": new},
        ).all()
    assert [row.ordinal for row in links] == [0]
    discovery.build_local(engine, now + 60000)
    with TestClient(create_app(Settings(database_path=path))) as client:
        arrivals = next(
            section for section in client.get("/api/v1/discovery").json()["lists"]
            if section["kind"] == "arrivals"
        )
        card = arrivals["items"][0]
        assert card["has_upcoming_screenings"]
        assert client.get(card["screenings_url"]).json()["total_screenings"] >= 1


def test_cinema_city_lalka_asset_joins_verified_film_in_popularity_and_movies(dataset):
    path, engine, snapshot, now, identity = film_dataset(dataset)
    _, selected = select_work(engine, now, 2)
    # The first (historical) showing is no longer selected by enrichment.
    publish(engine, snapshot, selected, [{
        **group(1321666), "title": "Lalka", "screening_ordinals": [0],
    }], now + 1)
    with engine.begin() as db:
        db.execute(text("DELETE FROM screening_films WHERE ordinal=0"))
        db.execute(text("UPDATE screenings SET title_raw='Lalka',poster_url=:poster WHERE ordinal=0"),
                   {"poster": "https://www.cinema-city.pl/xmedia-cw/repo/feats/posters/8384O2R.jpg"})
        db.execute(text("UPDATE screenings SET title_raw='Lalka' WHERE ordinal=1"))
    observation(engine, now, -5, 20)
    discovery.build_local(engine, now + 2)
    ranked = next(r for r in discovery_page(engine, now + 2).lists if r.kind == "popular")
    assert [(item.tmdb_id, item.unavailable_seats) for item in ranked.items] == [(1321666, 20)]
    with TestClient(create_app(Settings(database_path=path))) as client:
        assert client.get(ranked.items[0].screenings_url).json()["total_screenings"] == 2


def test_verified_metadata_survives_a_newer_provisional_payload(dataset):
    path, engine, snapshot, now, identity = film_dataset(dataset)
    with engine.begin() as db:
        body=json.dumps(dict(display_title='Film A',identity_status='provisional',metadata={}))
        db.execute(text("INSERT INTO film_payloads VALUES('weak',:body)"),{'body':body})
        db.execute(text("UPDATE screening_films SET payload_id='weak',enriched_at_ms=:later WHERE ordinal=1"),{'later':now+100})
    discovery.build_local(engine,now+200)
    arrivals=next(section for section in discovery_page(engine,now+200).lists if section.kind=='arrivals')
    assert arrivals.items[0].film_id==identity
    assert arrivals.items[0].tmdb_id==123
    assert arrivals.items[0].identity_status=='tmdb_verified'


def candidate(identity=999):
    return dict(
        id=identity,
        title="Future Film",
        original_title="Original Film",
        popularity=20,
        poster_path="/poster.jpg",
    )


def release(identity, day):
    return dict(
        id=identity,
        results=[
            dict(
                iso_3166_1="US",
                release_dates=[dict(type=3, release_date="2020-01-01T00:00:00Z")],
            ),
            dict(
                iso_3166_1="PL",
                release_dates=[dict(type=3, release_date=day + "T00:00:00Z")],
            ),
        ],
    )


def test_polish_release_preferred_even_if_already_released_abroad(dataset):
    _, engine, _, now = dataset
    day = (
        datetime.fromtimestamp(now / 1000, discovery.WARSAW).date() + timedelta(days=20)
    ).isoformat()
    film = upcoming.candidates(dict(results=[candidate()]))[0]
    selected = upcoming.choose(
        film, upcoming.release_events(release(999, day), 999), now
    )
    assert selected.release_scope == "poland"
    assert selected.display_release_date == day
    assert selected.international_release_date == "2020-01-01"
    future = upcoming.choose(
        film, [dict(country="US", release_date=day, release_type=3)], now
    )
    assert future.release_scope == "international"
    assert future.polish_release_date is None
    assert (
        upcoming.choose(
            film, [dict(country="US", release_date="2020-01-01", release_type=3)], now
        )
        is None
    )


def test_staged_paced_upcoming_and_network_does_not_hold_write_lock(dataset):
    path, engine, _, now = dataset
    day = (
        datetime.fromtimestamp(now / 1000, discovery.WARSAW).date() + timedelta(days=20)
    ).isoformat()
    calls = []

    def handler(request):
        # Must be possible during HTTP; no write transaction held across a request.
        with engine.begin() as db:
            db.execute(text("UPDATE discovery_worker SET heartbeat_ms=1"))
        calls.append(str(request.url.path))
        return httpx.Response(
            200,
            json=release(999, day)
            if request.url.path.endswith("release_dates")
            else dict(results=[candidate()]),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert upcoming.step(engine, client, "test", now) == "international"
        assert upcoming.step(engine, client, "test", now + 1000) == "waiting"
        assert upcoming.step(engine, client, "test", now + 61000) == "details"
        assert (
            next(
                r for r in discovery_page(engine, now).lists if r.kind == "upcoming"
            ).items
            == []
        )
        assert upcoming.step(engine, client, "test", now + 122000) == "published"
    assert len(calls) == 3
    assert (
        next(
            r
            for r in discovery_page(engine, now + 122000).lists
            if r.kind == "upcoming"
        )
        .items[0]
        .tmdb_id
        == 999
    )
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM film_release_events")).scalar_one()
            == 2
        )
    # The same durable source budget is visible to the ratings worker.
    assert ratings.claim(engine, "tmdb", now + 123000) is None


def test_failed_refresh_preserves_last_good_and_stops_on_block(dataset):
    path, engine, _, now = dataset
    old = DiscoveryFilm(tmdb_id=456, title="Good Film", identity_status="tmdb_verified")
    discovery.publish_list(
        engine, "upcoming", [old], now - 3600000, now, now + discovery.DAY, None
    )
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(429, headers={"Retry-After": "172800"})
        )
    ) as client:
        assert upcoming.step(engine, client, "test", now) == "upstream_error"
        assert upcoming.step(engine, client, "test", now + 61000) == "waiting"
    view = next(r for r in discovery_page(engine, now).lists if r.kind == "upcoming")
    assert view.status == "update_failed"
    assert view.items[0].tmdb_id == 456
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM rating_provider_state WHERE source='tmdb'"
                )
            ).scalar_one()
            == now + 172800000
        )


@pytest.mark.parametrize(
    "bad",
    [
        dict(results=[dict(id=1, title="x", popularity=float("nan"))]),
        dict(
            results=[dict(id=1, title="x", popularity=10, poster_path="https://evil/")]
        ),
        dict(results=None),
    ],
)
def test_invalid_upcoming_candidates_rejected(bad):
    with pytest.raises(ValueError):
        upcoming.candidates(bad)


def test_failed_arrivals_publication_is_rebuilt_with_same_revision(dataset):
    _, engine, _, now, _ = film_dataset(dataset)
    discovery.build_local(engine, now)
    with engine.begin() as db:
        db.execute(text("UPDATE discovery_lists SET revision=NULL,error_type='build_failed' WHERE kind='arrivals'"))
    assert discovery.build_local(engine, now)["status"] == "published"
    assert all(r.status == "ok" for r in discovery_page(engine, now).lists if r.kind != "upcoming")


def test_upcoming_busy_commit_rolls_back_reservation_without_network_replay(dataset):
    path, engine, _, now = dataset
    event.listen(engine, "connect", lambda db, record: db.execute("PRAGMA busy_timeout=1"))
    holder = sqlite3.connect(path)
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=dict(results=[candidate()]))

    try:
        holder.execute("BEGIN")
        holder.execute("SELECT * FROM rating_provider_state").fetchall()
        with httpx.Client(transport=httpx.MockTransport(handle)) as client:
            assert upcoming.step(engine, client, "test", now) == "database_busy"
            assert calls == []
            holder.rollback()
            with engine.connect() as db:
                assert db.execute(text("SELECT last_request_ms FROM rating_provider_state WHERE source='tmdb'")).scalar_one() == 0
                assert db.execute(text("SELECT next_due_ms FROM discovery_upcoming")).scalar_one() == 0
            assert upcoming.step(engine, client, "test", now + 1000) == "international"
            assert len(calls) == 1
    finally:
        holder.close()


def test_busy_discovery_read_defers_and_preserves_last_good_lists(dataset):
    path, engine, _, now, _ = film_dataset(dataset)
    discovery.build_local(engine, now)
    before = discovery_page(engine, now)
    event.listen(engine, "connect", lambda db, record: db.execute("PRAGMA busy_timeout=1"))
    holder = sqlite3.connect(path)
    try:
        holder.execute("BEGIN EXCLUSIVE")
        assert discovery.build_local(engine, now + 1000) == {"status": "database_busy"}
    finally:
        holder.rollback()
        holder.close()
    assert discovery_page(engine, now) == before
