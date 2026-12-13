import asyncio
import json
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text

from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server import film_enrichment as worker


@pytest.fixture
def dataset(tmp_path):
    path = tmp_path / "production.sqlite3"
    migrate(path)
    now = datetime.now(UTC)
    rows = [dict(cinema_id=cinema, cinema_name=cinema, title_raw=title,
                 title_norm=title.lower(), starts_at=(now + timedelta(hours=i + 1)).isoformat(),
                 scraped_at=now.isoformat(), duration_min=None, language="org", tags=[],
                 booking_url=f"https://example.com/{i}", poster_url=None)
            for i, (cinema, title) in enumerate([("one", "Film A"), ("two", "Film A"), ("one", "Film B")])]
    source = tmp_path / "source.json"
    source.write_text(json.dumps(dict(generated_at=now.isoformat(), screenings=rows)), encoding="utf-8")
    snapshot = import_snapshot(path, source, "UTC")["snapshot_id"]
    engine = database_engine(path, readonly=False)
    yield path, engine, snapshot, int(now.timestamp() * 1000)
    engine.dispose()


def group(tmdb_id=None):
    return dict(film_key='["film a", null]', title="Film A", screening_ordinals=[0, 1],
                film_metadata={"tmdb_id": tmdb_id, "director": "Director", "runtime_minutes": 90,
                               "runtime_scope": "cinema_film_page", "synopsis_excerpt": "retired"},
                metadata_sources=[], url=None)


def test_catalogue_reuses_only_verified_film_facts(dataset):
    _, engine, _, now = dataset
    url = "https://www.themoviedb.org/movie/123"
    record = dict(source_url=url, tmdb_id=123, director="Old", release_year=1994,
                  runtime_minutes=120, genres="Drama")
    with engine.begin() as db:
        db.execute(text("INSERT INTO film_sources VALUES (:url,:now,:payload)"),
                   dict(url=url, now=now, payload=json.dumps(record)))
    matched, other, unknown = group(123), group(321), group()
    worker.reuse_catalogue(engine, [matched, other, unknown])
    m = matched["film_metadata"]
    assert m["director"] == "Director" and m["release_year"] == 1994
    assert m["runtime_minutes"] == 90 and m["field_sources"]["genres"] == url
    assert "genres" not in other["film_metadata"] and "genres" not in unknown["film_metadata"]


def test_bounded_selection_promotion_and_provider_runtime_isolation(dataset):
    path, engine, snapshot, now = dataset
    chosen_snapshot, selected = worker.select_work(engine, now, 1)
    assert chosen_snapshot == snapshot
    assert len(selected) == 2
    own = {"one|Film A": {"runtime_minutes": 110, "source_url": "https://example.com/film"}}
    worker.publish(engine, snapshot, selected, [group()], now, own)
    with engine.begin() as db:
        first = db.execute(text("SELECT f.film_id,p.payload FROM screening_films f JOIN film_payloads p ON p.id=f.payload_id ORDER BY f.ordinal")).all()
    assert json.loads(first[0][1])["metadata"]["runtime_minutes"] == 110
    assert "runtime_minutes" not in json.loads(first[1][1])["metadata"]
    assert "synopsis_excerpt" not in first[0][1]
    worker.publish(engine, snapshot, selected, [group(123)], now + 1, own)
    with engine.begin() as db:
        assert db.execute(text("SELECT id FROM films WHERE tmdb_id=123")).scalar_one() == first[0][0]
    _, remaining = worker.select_work(engine, now + 2, 1)
    assert [r["title_raw"] for r in remaining] == ["Film B"]
    # Conflicting verified identity never changes the previous film record.
    worker.publish(engine, snapshot, selected, [group(456)], now + 3, own)
    with engine.begin() as db:
        assert db.execute(text("SELECT count(*) FROM films")).scalar_one() == 2
        assert db.execute(text("SELECT id FROM films WHERE tmdb_id=123")).scalar_one() == first[0][0]


def test_http_work_releases_database_transactions_and_failed_run_is_visible(dataset, tmp_path, monkeypatch):
    path, engine, snapshot, now = dataset

    class Details:
        errors = []

        def __init__(self, cache):
            pass

        async def enrich(self, screenings):
            # A second writer can acquire a lock during the upstream stage.
            with engine.begin() as db:
                db.execute(text("UPDATE film_enrichment_runs SET warnings_count=1"))
            raise TimeoutError("secret upstream URL must not be saved")

    monkeypatch.setattr(worker, "ProviderFilmService", Details)
    with pytest.raises(TimeoutError):
        asyncio.run(worker.run(path, tmp_path / "cache", 1))
    health = worker.metadata_health(path, now + 1000)
    assert health["status"] == "failed"
    assert health["error_type"] == "TimeoutError"
    assert "secret" not in json.dumps(health)
    with engine.begin() as db:
        assert db.execute(text("SELECT count(*) FROM screening_films")).scalar_one() == 0


def test_health_does_not_recover_failure_merely_because_next_run_started(dataset):
    path, engine, snapshot, now = dataset
    with engine.begin() as db:
        db.execute(text("INSERT INTO film_enrichment_runs (id,status,started_at_ms,finished_at_ms,error_type) VALUES ('old','failed',:now,:now,'TimeoutError')"), {"now": now})
        db.execute(text("INSERT INTO film_enrichment_runs (id,status,started_at_ms) VALUES ('new','running',:now)"), {"now": now + 100})
    health = worker.metadata_health(path, now + 200)
    assert health["previous_problem"] == "failed"
    assert health["error_type"] == "TimeoutError"
    with engine.begin() as db:
        db.execute(text("UPDATE film_enrichment_runs SET status='complete',finished_at_ms=:now WHERE id='new'"), {"now": now + 300})
    assert worker.metadata_health(path, now + 400)["status"] == "complete"
    assert "previous_problem" not in worker.metadata_health(path, now + 400)


def test_missing_key_and_stale_runs_are_not_silently_healthy(dataset):
    path, engine, snapshot, now = dataset
    with engine.begin() as db:
        db.execute(text("INSERT INTO film_enrichment_runs (id,status,started_at_ms,finished_at_ms,warnings_json) VALUES ('new','complete',:now,:now,:warnings)"), {"now": now, "warnings": '[{"error_type":"KeyUnavailable"}]'})
    assert worker.metadata_health(path, now + 100)["status"] == "configuration_error"
    with engine.begin() as db:
        db.execute(text("UPDATE film_enrichment_runs SET warnings_json='[]'"))
    assert worker.metadata_health(path, now + 7 * 3600_000)["status"] == "stale"
