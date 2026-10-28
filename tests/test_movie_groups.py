import json
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from cinema_agg.server.app import create_app
from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.movie_groups import clean_title
from cinema_agg.server.settings import Settings


def setup(tmp_path, rows):
    path = tmp_path / "movies.sqlite3"
    migrate(path)
    data = []
    for i, row in enumerate(rows):
        data.append(
            dict(
                cinema_id=row.get("cinema", "kinoteka"),
                cinema_name="Example",
                title_raw=row["title"],
                title_norm=row["title"].casefold(),
                starts_at=(
                    datetime.fromisoformat("2026-10-13T10:00:00+02:00")
                    + timedelta(minutes=i)
                ).isoformat(),
                scraped_at="2026-10-12T10:00:00+02:00",
                language="org",
                tags=row.get("tags", []),
                booking_url="https://example.com/book",
            )
        )
    source = tmp_path / "source.json"
    source.write_text(
        json.dumps(dict(generated_at="2026-10-12T10:00:00+02:00", screenings=data)),
        encoding="utf-8",
    )
    snapshot = import_snapshot(path, source, "UTC")["snapshot_id"]
    engine = database_engine(path, readonly=False)
    with engine.begin() as db:
        for i, row in enumerate(rows):
            if not row.get("tmdb") and not row.get("metadata"):
                continue
            film = f"film-{row.get('tmdb', 'metadata')}"
            db.execute(
                text("INSERT OR IGNORE INTO films VALUES (:id,:tmdb,1,1)"),
                dict(id=film, tmdb=row.get("tmdb")),
            )
            payload = dict(
                identity_status="tmdb_verified" if row.get("tmdb") else "provisional",
                display_title=row.get("display", row["title"]),
                metadata=dict(
                    tmdb_id=row.get("tmdb"),
                    production_year=row.get("year", 2026),
                    director=row.get("director", "Director"),
                    runtime_minutes=row.get("runtime", 100),
                    runtime_scope=row.get("runtime_scope", "base_film"),
                ),
            )
            db.execute(
                text("INSERT INTO film_payloads VALUES (:id,:payload)"),
                dict(id=f"p-{i}", payload=json.dumps(payload)),
            )
            db.execute(
                text(
                    "INSERT INTO screening_films VALUES (:snapshot,:ordinal,:film,1,:payload)"
                ),
                dict(snapshot=snapshot, ordinal=i, film=film, payload=f"p-{i}"),
            )
    engine.dispose()
    return path, snapshot


def test_complete_groups_paginate_movies_not_screenings(tmp_path):
    rows = [dict(title="Film", tmdb=1)] * 205 + [dict(title="Another", tmdb=2)]
    path, snapshot = setup(tmp_path, rows)
    before = path.read_bytes()
    with TestClient(create_app(Settings(database_path=path))) as client:
        first = client.get("/api/v1/movies", params=dict(limit=1)).json()
        assert first["total"] == 2 and first["total_screenings"] == 206
        assert first["movies"][0]["screening_count"] == 205
        assert len(first["movies"][0]["screenings"]) == 205
        assert "film" not in first["movies"][0]["screenings"][0]
        second = client.get(
            "/api/v1/movies",
            params=dict(
                limit=1,
                offset=1,
                snapshot_id=snapshot,
                grouping_revision=first["grouping_revision"],
            ),
        ).json()
        assert second["movies"][0]["title"] == "Another"
        assert second["next_offset"] is None
    assert before == path.read_bytes()


def test_ukrainian_versions_separate_and_conflicting_films_not_merged(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(title="Lalka", tmdb=1),
            dict(title="Premiera: Lalka - napisy", tmdb=1),
            dict(title="Lalka - UA", tmdb=1),
            dict(title="Lalka", tmdb=2, year=1970),
            dict(title="Lalka - dubbing", tags=["UA"], tmdb=1),
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/movies").json()
    assert result["total"] == 3
    ua = next(g for g in result["movies"] if g["version"] == "ukrainian")
    assert ua["screening_count"] == 2
    assert {g["film"]["tmdb_id"] for g in result["movies"]} == {1, 2}


def test_unverified_exact_title_attaches_only_to_unique_consistent_identity(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(title="Film", tmdb=1),
            dict(title="Premiera: Film - napisy", cinema="kultura"),
            dict(title="Unknown", cinema="kultura"),
            dict(title="Unknown", cinema="kinoteka"),
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        all_movies = client.get("/api/v1/movies").json()
        filtered = client.get(
            "/api/v1/movies", params=dict(cinema_id="kultura", q="Film")
        ).json()
    assert all_movies["total"] == 3
    assert filtered["movies"][0]["id"] == all_movies["movies"][0]["id"]
    assert filtered["movies"][0]["film"]["tmdb_id"] == 1
    assert filtered["movies"][0]["grouping_reason"] == "unique_verified_title"


def test_ambiguous_title_and_conflicting_metadata_stay_separate(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(title="Film", tmdb=1),
            dict(title="Film", tmdb=2),
            dict(title="Film", cinema="kultura"),
            dict(title="Film", tmdb=1, year=1957),
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/movies").json()
    assert result["total"] == 4
    assert result["movies"][2]["grouping_reason"] == "venue_title"


def test_enrichment_change_returns_conflict_for_pinned_membership(tmp_path):
    path, snapshot = setup(
        tmp_path, [dict(title="Film"), dict(title="Another", tmdb=2)]
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        first = client.get("/api/v1/movies", params=dict(limit=1)).json()
        engine = database_engine(path, readonly=False)
        with engine.begin() as db:
            db.execute(
                text(
                    "INSERT INTO screening_films SELECT :snapshot,0,film_id,enriched_at_ms,payload_id FROM screening_films WHERE ordinal=1"
                ),
                {"snapshot": snapshot},
            )
        engine.dispose()
        assert (
            client.get(
                "/api/v1/movies",
                params=dict(
                    snapshot_id=snapshot,
                    offset=1,
                    grouping_revision=first["grouping_revision"],
                ),
            ).status_code
            == 409
        )


def test_provider_cut_runtime_stays_on_screening(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(
                title="Film - wersja rozszerzona",
                tmdb=1,
                runtime=150,
                runtime_scope="cinema_film_page",
            )
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        group = client.get("/api/v1/movies").json()["movies"][0]
    assert group["film"]["runtime_minutes"] is None
    assert group["screenings"][0]["runtime_minutes"] == 150
    assert group["screenings"][0]["title_raw"] == "Film - wersja rozszerzona"


@pytest.mark.parametrize(
    "title", ["Aqua", "Joshua", "Lalka (ale to horror)", "Film - meaningful subtitle"]
)
def test_cleanup_preserves_substantive_title(title):
    assert clean_title(title) == title


def test_empty_missing_snapshot_and_invalid_pagination(tmp_path):
    path, _ = setup(tmp_path, [dict(title="Film", tmdb=1)])
    with TestClient(create_app(Settings(database_path=path))) as client:
        assert (
            client.get("/api/v1/movies", params=dict(q="missing")).json()["total"] == 0
        )
        assert (
            client.get("/api/v1/movies", params=dict(snapshot_id="f" * 64)).status_code
            == 404
        )
        assert client.get("/api/v1/movies", params=dict(limit=51)).status_code == 422


def test_large_group_is_rejected_without_partial_screenings(tmp_path):
    path, _ = setup(tmp_path, [dict(title="Film")] * 5001)
    with TestClient(create_app(Settings(database_path=path))) as client:
        assert client.get("/api/v1/movies", params=dict(limit=1)).status_code == 422
        assert (
            client.get("/api/v1/movies", params=dict(date="2026-10-13")).status_code
            == 200
        )
        assert (
            client.get("/api/v1/movies", params=dict(date="9999-12-31")).status_code
            == 422
        )


def test_provider_identity_anchors_unenriched_title_and_co_director_order(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(title="Premiera: Film - napisy", cinema="kultura"),
            dict(title="Film", metadata=True, director="Joe Russo, Anthony Russo"),
            dict(
                title="Film",
                metadata=True,
                director="Anthony Russo & Joe Russo",
                cinema="helios",
            ),
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/movies").json()
    assert result["total"] == 1
    assert result["movies"][0]["screening_count"] == 3
    assert result["movies"][0]["grouping_reason"] == "provider_metadata"


def test_provider_director_without_year_still_groups_variants(tmp_path):
    path, _ = setup(
        tmp_path,
        [
            dict(
                title="Digger",
                metadata=True,
                year=None,
                director="Alejandro G. Iñárritu",
            ),
            dict(title="Premiera: Digger", cinema="kultura"),
            dict(title="Digger - UA", cinema="helios"),
        ],
    )
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/movies").json()
    assert result["total"] == 2
    assert sorted(g["screening_count"] for g in result["movies"]) == [1, 2]


def test_group_selection_runs_without_a_database_read_lock(tmp_path):
    from cinema_agg.server.repository import screenings_page

    path, _ = setup(tmp_path, [dict(title="Film", tmdb=1)])
    reader = database_engine(path, readonly=True)
    writer = database_engine(path, readonly=False)

    def select(all_rows, matched):
        with writer.begin() as db:
            db.execute(text("INSERT INTO retention_status VALUES (1,1,'test',0,0)"))
        return matched

    assert screenings_page(reader, limit=1, offset=0, group_selection=select).total == 1
    reader.dispose()
    writer.dispose()


def test_kultura_hall_label_does_not_split_verified_film_and_raw_title_survives(tmp_path):
    path, _ = setup(tmp_path, [
        dict(cinema='kinoteka', title='Witajcie w Hope', tmdb=123, display='Witajcie w Hope'),
        dict(cinema='kultura', title='Witajcie w Hope (Rejs)', tags=['Rejs']),
        dict(cinema='kultura', title='Witajcie w Hope (Kultura)', tags=['Kultura']),
    ])
    with TestClient(create_app(Settings(database_path=path))) as client:
        data = client.get('/api/v1/movies').json()
    assert data['total'] == 1
    movie = data['movies'][0]
    assert movie['title'] == 'Witajcie w Hope'
    assert movie['screening_count'] == 3
    assert {s['title_raw'] for s in movie['screenings']} == {
        'Witajcie w Hope', 'Witajcie w Hope (Rejs)', 'Witajcie w Hope (Kultura)',
    }
    assert {'Rejs', 'Kultura'} <= {tag for s in movie['screenings'] for tag in s['tags']}


def test_rejs_as_film_title_or_substantive_suffix_is_not_removed():
    assert clean_title('Rejs') == 'Rejs'
    assert clean_title('Film (Rejs do domu)') == 'Film (Rejs do domu)'
