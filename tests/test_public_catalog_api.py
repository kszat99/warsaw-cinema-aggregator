import json
import sqlite3

import pytest
from fastapi.testclient import TestClient

from cinema_agg.server.app import create_app
from cinema_agg.server.database import migrate
from cinema_agg.server.importer import import_snapshot
from cinema_agg.server.settings import Settings


@pytest.fixture
def catalog_data(tmp_path):
    path = tmp_path / "catalog.sqlite3"
    migrate(path)
    row = dict(cinema_id="kinoteka", cinema_name="Kinoteka", title_raw="Test",
               title_norm="test", starts_at="2026-10-25T22:30:00Z",
               scraped_at="2026-10-24T12:00:00Z", duration_min=None,
               language="org", tags=[], booking_url=None, poster_url=None)
    # Warsaw's 25-hour daylight-saving transition day includes both rows.
    other = dict(row, starts_at="2026-10-24T22:30:00Z")
    source = tmp_path / "input.json"
    source.write_text(json.dumps(dict(generated_at=row["scraped_at"],
                                      screenings=[row, other])), encoding="utf-8")
    snapshot = import_snapshot(path, source, "UTC")["snapshot_id"]
    return path, snapshot


def test_catalog_remains_available_without_database(tmp_path):
    path = tmp_path / "absent.sqlite3"
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/cinemas")
        assert result.status_code == 200
        venues = result.json()["cinemas"]
        assert len(venues) == 24
        assert sum(v["seat_tracking_enabled"] for v in venues) == 20
        assert next(v for v in venues if v["id"] == "1060")["restriction"]
        assert client.get("/api/v1/dates").status_code == 503
    assert not path.exists()


def test_dates_count_full_snapshot_and_preserve_unknown_empty(catalog_data):
    path, snapshot = catalog_data
    before = path.read_bytes()
    with TestClient(create_app(Settings(database_path=path))) as client:
        client.get("/api/v1/screenings", params={"limit": 1})
        result = client.get("/api/v1/dates", params={
            "start_date": "2026-10-25", "days": 2, "snapshot_id": snapshot,
        }).json()
        assert result["snapshot"]["id"] == snapshot
        assert result["dates"][0]["stored_screenings"] == 2
        scopes = result["dates"][0]["cinemas"]
        assert len(scopes) == 24
        assert scopes[0]["verification"] == "stored_unverified"
        assert scopes[1]["verification"] == "unverified"
        assert result["dates"][1]["stored_screenings"] == 0
        filtered = client.get("/api/v1/dates", params={
            "start_date": "2026-10-25", "cinema_id": "luna",
        }).json()
        assert all(d["stored_screenings"] == 0 for d in filtered["dates"])
    assert path.read_bytes() == before


def test_only_published_results_verify_snapshot(catalog_data):
    path, snapshot = catalog_data
    with sqlite3.connect(path) as db:
        for run, status, link, outcome in [
            ("published", "partial", snapshot, "accepted"),
            ("unfinished", "running", None, "http_error"),
        ]:
            db.execute("INSERT INTO fetch_runs(id,started_at_ms,finished_at_ms,status,snapshot_id) VALUES (?,?,?,?,?)",
                       (run, 100, 200 if link else None, status, link))
            db.execute("INSERT INTO fetch_results(run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES (?,?,?,?,?,?,?,?)",
                       (run, "kinoteka", "2026-10-25", outcome, 2, 2, 10, 150))
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/dates", params={
            "start_date": "2026-10-25", "days": 1,
        }).json()["dates"][0]["cinemas"][0]
        assert result["verification"] == "verified"
        assert result["published_fetch_outcome"] == "accepted"
        assert result["attempted_at"] == "1970-01-01T00:00:00.150000Z"


def test_detail_matches_list_and_survives_new_snapshot(catalog_data, tmp_path):
    path, snapshot = catalog_data
    with TestClient(create_app(Settings(database_path=path))) as client:
        listing = client.get("/api/v1/screenings").json()
        row = listing["screenings"][0]
        detail = client.get("/api/v1/screenings/" + row["id"])
        assert detail.status_code == 200
        assert detail.json()["screenings"][0] == row
        assert detail.json()["total"] == 1
        assert detail.json()["next_offset"] is None
        newer = dict(row)
        for key in ("id", "screening_key", "temporal_status", "schedule_status",
                    "booking_link_kind", "film", "availability", "ticket_price"):
            newer.pop(key)
        source = tmp_path / "newer.json"
        source.write_text(json.dumps(dict(generated_at="2026-10-26T12:00:00Z",
                                          screenings=[newer])), encoding="utf-8")
        import_snapshot(path, source, "UTC")
        assert client.get("/api/v1/screenings").json()["snapshot"]["id"] != snapshot
        pinned = client.get("/api/v1/screenings/" + row["id"]).json()
        assert pinned["snapshot"]["id"] == snapshot
        assert pinned["screenings"][0] == row
        assert client.get(f"/api/v1/screenings/{snapshot}:99999").status_code == 404
        assert client.get("/api/v1/screenings/invalid").status_code == 422
        assert client.get("/api/v1/screenings/" + "0"*64 + ":0").status_code == 404


@pytest.mark.parametrize("params", [
    {"days": 0}, {"days": 15}, {"start_date": "bad"},
    {"snapshot_id": "bad"}, {"cinema_id": "' OR 1=1 --"},
    {"snapshot_id": "0"*64},
    {"start_date": "9999-12-31"},
])
def test_catalog_validation(catalog_data, params):
    with TestClient(create_app(Settings(database_path=catalog_data[0]))) as client:
        expected = 404 if params == {"snapshot_id": "0"*64} else 422
        assert client.get("/api/v1/dates", params=params).status_code == expected


def test_empty_database_dates_are_unknown(tmp_path):
    path = tmp_path / "empty.sqlite3"
    migrate(path)
    with TestClient(create_app(Settings(database_path=path))) as client:
        result = client.get("/api/v1/dates").json()
        assert result["snapshot"] is None
        assert len(result["dates"]) == 14
        assert all(s["verification"] == "unverified"
                   for d in result["dates"] for s in d["cinemas"])


@pytest.mark.parametrize("outcome,expected", [
    ("day_elapsed_retained", "elapsed_retained"),
    ("http_error", "retained"), ("empty_unconfirmed", "retained"),
])
def test_retained_rows_are_not_verified(catalog_data, outcome, expected):
    path, snapshot = catalog_data
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO fetch_runs(id,started_at_ms,finished_at_ms,status,snapshot_id) VALUES (?,?,?,?,?)",
                   ("retained", 100, 200, "partial", snapshot))
        db.execute("INSERT INTO fetch_results(run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES (?,?,?,?,?,?,?,?)",
                   ("retained", "kinoteka", "2026-10-25", outcome, 0, 2, 10, 150))
    with TestClient(create_app(Settings(database_path=path))) as client:
        scopes = client.get("/api/v1/dates", params={
            "start_date": "2026-10-25", "days": 1,
        }).json()["dates"][0]["cinemas"]
        assert scopes[0]["verification"] == expected
        assert scopes[0]["stored_screenings"] == 2
