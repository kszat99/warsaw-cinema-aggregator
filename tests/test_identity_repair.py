import hashlib
import json

from sqlalchemy import text

from cinema_agg.server.film_enrichment import publish, select_work
from cinema_agg.server.identity_repair import corrected_payload, run
from cinema_agg.server.screening_history import preserve
from test_film_enrichment_worker import dataset, group  # noqa: F401


def reference():
    return dict(
        id=456,
        title="Film A",
        original_title="Film A",
        release_date="2026-09-30",
        credits=dict(
            crew=[dict(job="Director", name="Modern Director")],
            cast=[dict(name="Actor One"), dict(name="Actor Two")],
        ),
    )


def payload():
    return dict(
        display_title="Film A",
        identity_status="tmdb_verified",
        metadata=dict(
            tmdb_id=123,
            original_title="Film A",
            director="Modern Director",
            cast="Actor One, Actor Two",
            source_url="https://cinema.example/film",
            release_year=1968,
            release_date="1968-11-07",
            runtime_minutes=166,
            runtime_scope="base_film",
            field_sources=dict(runtime_minutes="https://www.themoviedb.org/movie/123"),
        ),
    )


def test_repair_needs_independent_director_and_two_actors():
    original = payload()
    body, evidence = corrected_payload(original, reference(), 123)
    updated = json.loads(body)
    assert updated["metadata"]["tmdb_id"] == 456
    assert updated["metadata"]["release_year"] == 2026
    assert "runtime_minutes" not in updated["metadata"]
    assert original["metadata"]["tmdb_id"] == 123
    for changes in (
        dict(director="Classic Director"),
        dict(cast="Actor One"),
        dict(field_sources=dict(director="https://www.themoviedb.org/movie/123")),
    ):
        bad = payload()
        bad["metadata"].update(changes)
        assert corrected_payload(bad, reference(), 123) is None


def test_audited_relink_preserves_classic_payloads_and_observations_and_is_idempotent(
    dataset,
):
    path, engine, snapshot, now = dataset
    _, selected = select_work(engine, now, 1)
    old = group(123)
    old["film_metadata"] = payload()["metadata"]
    publish(engine, snapshot, selected, [old], now)
    classic = payload()
    classic["metadata"]["director"] = "Classic Director"
    encoded = json.dumps(classic)
    classic_id = hashlib.sha256(encoded.encode()).hexdigest()
    with engine.begin() as db:
        db.execute(
            text("INSERT INTO films VALUES('modern',456,:now,:now)"), {"now": now}
        )
        db.execute(
            text("INSERT INTO film_payloads VALUES(:id,:payload)"),
            dict(id=classic_id, payload=encoded),
        )
        db.execute(
            text("UPDATE screening_films SET payload_id=:id WHERE ordinal=1"),
            {"id": classic_id},
        )
        rows = [
            dict(r)
            for r in db.execute(
                text(
                    "SELECT s.*,f.film_id,f.payload_id,f.enriched_at_ms FROM screenings s JOIN screening_films f ON s.snapshot_id=f.snapshot_id AND s.ordinal=f.ordinal"
                )
            ).mappings()
        ]
        preserve(db, rows, now - 86400000)
        observations = db.execute(
            text("SELECT count(*) FROM seat_observations")
        ).scalar_one()
    preview = run(engine, engine, reference(), 123, now)
    assert preview["screening_films"] == preview["history_films"] == 1
    applied = run(engine, engine, reference(), 123, now, apply=True)
    assert applied["screening_films"] == applied["history_films"] == 1
    with engine.connect() as db:
        assert (
            db.execute(
                text("SELECT film_id FROM screening_films WHERE ordinal=0")
            ).scalar_one()
            == "modern"
        )
        assert (
            db.execute(
                text("SELECT payload_id FROM screening_films WHERE ordinal=1")
            ).scalar_one()
            == classic_id
        )
        assert (
            db.execute(text("SELECT count(*) FROM film_link_corrections")).scalar_one()
            == 2
        )
        assert (
            db.execute(text("SELECT count(*) FROM seat_observations")).scalar_one()
            == observations
        )
    repeated = run(engine, engine, reference(), 123, now, apply=True)
    assert repeated["screening_films"] == repeated["history_films"] == 0


def test_unverified_title_alias_does_not_adopt_verified_film(dataset):
    path, engine, snapshot, now = dataset
    _, selected = select_work(engine, now, 1)
    publish(engine, snapshot, selected, [group(123)], now)
    publish(engine, snapshot, selected, [group()], now + 1)
    with engine.connect() as db:
        provisional = db.execute(
            text(
                "SELECT f.id,f.tmdb_id FROM films f JOIN screening_films s ON f.id=s.film_id LIMIT 1"
            )
        ).one()
    assert provisional[1] is None
    publish(engine, snapshot, selected, [group()], now + 2)
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT film_id FROM screening_films LIMIT 1")).scalar_one()
            == provisional[0]
        )
