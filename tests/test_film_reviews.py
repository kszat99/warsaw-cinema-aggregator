import json
from datetime import UTC, datetime

import pytest

from cinema_agg.film_identity import evidence_for
from cinema_agg.server.film_metadata import combine_verified, facets
from cinema_agg.server.public_contracts import FilmView
from cinema_agg.server.public_projection import film_view
from prototype.reviews import Conflict, Reviews, scope


def movie(key, identity=None, version="standard"):
    return dict(
        id=key,
        title="A",
        version=version,
        title_variants=["A"],
        film=dict(
            id="id-" + key,
            tmdb_id=identity,
            identity_status="tmdb_verified" if identity else "provisional",
            director="Alice",
            production_year=1980,
            field_sources={"director": "https://cinema.example/a"},
        ),
        screenings=[
            dict(
                cinema_name="Test", starts_at="2026-12-13T10:00:00Z", runtime_minutes=94
            )
        ],
    )


def test_projection_and_unanimous_verified_facts():
    metadata = dict(
        production_year=1980,
        release_year=1981,
        tmdb_id=1,
        director="Joel Coen, Ethan Coen",
        genres="Kryminalny/Crime, Dramat",
        field_sources={"release_year": "https://example.com/a?token=hidden"},
    )
    f = film_view(
        dict(
            film_id="a",
            film_payload=json.dumps(
                dict(identity_status="tmdb_verified", metadata=metadata)
            ),
            enriched_at_ms=1000,
        )
    )
    assert f.production_year == 1980 and f.release_year == 1981
    assert f.directors == ["Joel Coen", "Ethan Coen"] and f.genre_keys == [
        "kryminał",
        "dramat",
    ]
    assert f.field_sources["release_year"] == "https://example.com/a"
    base = FilmView(
        id="b",
        tmdb_id=1,
        identity_status="tmdb_verified",
        enriched_at=datetime.now(UTC),
    )
    assert combine_verified(base, [f]).release_year == 1981
    assert (
        combine_verified(
            base, [f, f.model_copy(update={"release_year": 1979})]
        ).release_year
        is None
    )
    assert (
        combine_verified(base, [f.model_copy(update={"tmdb_id": 2})]).release_year
        is None
    )
    assert facets("Diuna - Maraton", None, None)["event_type"] == "marathon"
    assert facets("Maratończyk", None, None)["event_type"] == "film"


def test_localized_title_needs_director_and_two_cast_members():
    source = dict(cinema_title="Polski tytuł", director="Alice", cast="Bob, Cam")
    details = dict(
        id=7,
        title="Polski tytuł",
        original_title="Original",
        release_date="1981-05-01",
        credits=dict(
            crew=[dict(name="Alice", job="Director")],
            cast=[dict(name="Bob"), dict(name="Cam")],
        ),
    )
    assert evidence_for(details, source)["tmdb_id"] == 7
    for changes in [
        dict(director="Else"),
        dict(cast="Bob"),
        dict(production_year=1980),
        dict(cinema_title="Other"),
    ]:
        assert evidence_for(details, {**source, **changes}) is None
    assert evidence_for(
        details, dict(original_title="Original", production_year=1981, cast="Bob, Cam")
    )
    assert not evidence_for(
        details, dict(original_title="Original", production_year=1981, cast="Bob")
    )


@pytest.fixture
def store(tmp_path):
    result = Reviews(tmp_path / "local.sqlite3")
    result.remember(
        [
            dict(
                tmdb_id=7,
                display_title="A",
                release_year=1981,
                genres="Crime",
                runtime_minutes=100,
            )
        ]
    )
    return result


def test_manual_identity_corrections_history_and_undo(store):
    item = movie("1")
    week = dict(as_of="today", movies=[item])
    key = scope(item)
    assert store.project(week, queue=True)["rows"][0]["candidates"] == [7]
    store.save(week, key, 0, dict(tmdb_id=7, director="Bob", note="Reviewed"))
    result = Reviews(store.path).project(week)["movies"][0]
    assert (
        result["film"]["release_year"] == 1981
        and result["film"]["production_year"] == 1980
    )
    assert (
        result["film"]["director"] == "Bob"
        and "director" not in result["film"]["field_sources"]
    )
    assert "note" not in result["film"] and "runtime_minutes" not in result["film"]
    assert item["film"]["director"] == "Alice"
    with pytest.raises(Conflict):
        store.save(week, key, 0, dict(tmdb_id=9))
    store.save(week, key, 1, None)
    assert store.project(week)["movies"][0]["film"]["tmdb_id"] is None
    store.save(week, key, 2, dict(rejected=[7], event_type="collection"))
    updated = store.project(week, queue=True)["rows"][0]
    assert updated["candidates"] == [] and updated["film"]["event_type"] == "collection"
    item["film"]["production_year"] = 2000
    assert store.project(week, queue=True)["rows"][0]["history"] == []


def test_merge_only_compatible_and_reversible(store):
    a, b, c = movie("1"), movie("2", 7), movie("3", 7, "ukrainian")
    week = dict(as_of="today", movies=[a, b, c])
    for bad in (
        dict(tmdb_id=7, merge_into=scope(c)),
        dict(tmdb_id=8, merge_into=scope(b)),
        dict(tmdb_id=7, rejected=[7]),
        dict(tmdb_id=True),
        dict(event_type="invalid"),
        dict(unexpected="x"),
    ):
        with pytest.raises(ValueError):
            store.save(week, scope(a), 0, bad)
    store.save(week, scope(a), 0, dict(tmdb_id=7, merge_into=scope(b)))
    merged = store.project(week)["movies"]
    assert len(merged) == 2 and len(merged[0]["screenings"]) == 2
    store.save(week, scope(a), 1, None)
    assert len(store.project(week)["movies"]) == 3


def test_rejected_identity_cannot_supply_scores_or_metadata(store):
    item = movie("1", 7)
    week = dict(as_of="today", movies=[item])
    with pytest.raises(ValueError):
        store.save(week, scope(item), 0, dict(tmdb_id=2))
    store.save(week, scope(item), 0, dict(rejected=[7]))
    film = store.project(week)["movies"][0]["film"]
    assert (
        film["tmdb_id"] is None
        and not film.get("release_year")
        and not film.get("ratings_url")
    )
    assert film["director"] == "Alice"
