from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from cinema_agg.server.app import create_app
from cinema_agg.server.database import database_engine
from cinema_agg.server.response_cache import CacheBusy, ResponseCache
from cinema_agg.server.settings import Settings
from test_movie_groups import setup


def test_ttl_lru_bytes_and_large_bypass():
    now = [0.0]
    cache = ResponseCache(
        ttl=10, max_bytes=6, max_entries=2, max_entry_bytes=4, clock=lambda: now[0]
    )
    assert cache.get("a", lambda: b"aaa", lambda: True)[1] == "MISS"
    assert cache.get("a", lambda: b"wrong", lambda: True)[1] == "HIT"
    cache.get("b", lambda: b"bbb", lambda: True)
    cache.get("c", lambda: b"ccc", lambda: True)
    assert cache.stats()["bytes"] == 6 and "a" not in cache.entries
    assert cache.get("large", lambda: b"12345", lambda: True)[1] == "BYPASS"
    now[0] = 11
    assert cache.get("c", lambda: b"new", lambda: True)[1] == "MISS"
    assert cache.stats()["bytes"] == 3


def test_single_flight_and_bounded_distinct_builders():
    cache = ResponseCache()
    started, release = Event(), Event()

    def build():
        started.set()
        assert release.wait(3)
        return b"result"

    with ThreadPoolExecutor(max_workers=4) as pool:
        first = pool.submit(cache.get, "a", build, lambda: True)
        assert started.wait(2)
        same = pool.submit(cache.get, "a", build, lambda: True)
        second = pool.submit(cache.get, "b", build, lambda: True)
        # Wait for the second builder before asking for a third distinct key.
        import time

        deadline = time.monotonic() + 2
        while cache.stats()["builders"] < 2 and time.monotonic() < deadline:
            time.sleep(0.001)
        third = pool.submit(cache.get, "c", lambda: b"third", lambda: True)
        assert cache.stats()["builders"] == 2
        release.set()
        assert first.result()[0] == same.result()[0] == second.result()[0] == b"result"
        assert third.result()[0] == b"third"
    assert cache.stats()["misses"] == 3
    assert cache.stats()["builders"] == 0


def test_error_and_changed_context_never_cached():
    cache = ResponseCache()

    def fail():
        raise ValueError("failed")

    for _ in range(2):
        with pytest.raises(ValueError):
            cache.get("error", fail, lambda: True)
    assert cache.get("changed", lambda: b"data", lambda: False)[1] == "BYPASS"
    assert cache.stats()["entries"] == 0 and cache.stats()["builders"] == 0


def test_api_cache_readonly_metadata_invalidation_and_expiry(tmp_path):
    path, snapshot = setup(tmp_path, [dict(title="Film", tmdb=1)])
    before = path.read_bytes()
    with TestClient(create_app(Settings(database_path=path))) as client:
        first = client.get("/api/v1/movies")
        second = client.get("/api/v1/movies")
        assert first.headers["x-cinema-cache"] == "MISS"
        assert second.headers["x-cinema-cache"] == "HIT"
        assert first.content == second.content
        assert path.read_bytes() == before
        assert client.get("/health/cache").json()["hits"] == 1
        engine = database_engine(path, readonly=False)
        with engine.begin() as db:
            db.execute(text("UPDATE screening_films SET enriched_at_ms=2"))
        assert client.get("/api/v1/movies").headers["x-cinema-cache"] == "MISS"
        client.get("/api/v1/movies", params=dict(snapshot_id=snapshot))
        with engine.begin() as db:
            db.execute(
                text("INSERT INTO snapshot_expirations VALUES (:id,1,0)"),
                {"id": snapshot},
            )
        assert (
            client.get("/api/v1/movies", params=dict(snapshot_id=snapshot)).status_code
            == 404
        )
        engine.dispose()


def test_cached_success_does_not_mask_missing_database(tmp_path):
    path, _ = setup(tmp_path, [dict(title="Film", tmdb=1)])
    with TestClient(create_app(Settings(database_path=path))) as client:
        assert client.get("/api/v1/movies").status_code == 200
        path.unlink()
        assert client.get("/api/v1/movies").status_code == 503
    assert not path.exists()


def test_capacity_wait_times_out_with_builders_intact():
    cache = ResponseCache(wait_seconds=0.02)
    release = Event()

    def hold():
        assert release.wait(2)
        return b"result"

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(cache.get, "a", hold, lambda: True)
        second = pool.submit(cache.get, "b", hold, lambda: True)
        import time

        deadline = time.monotonic() + 1
        while cache.stats()["builders"] < 2 and time.monotonic() < deadline:
            time.sleep(0.001)
        with pytest.raises(CacheBusy):
            cache.get("c", lambda: b"no", lambda: True)
        assert cache.stats()["builders"] == 2
        release.set()
        first.result()
        second.result()
    assert cache.stats()["waiters"] == 0


def test_warm_api_reads_coexist_with_short_database_writes(tmp_path):
    import time

    path, _ = setup(tmp_path, [dict(title="Film", tmdb=1)])
    writer = database_engine(path, readonly=False)
    with writer.begin() as db:
        db.execute(text("INSERT INTO retention_status VALUES (1,0,'test',0,0)"))
    start = Event()
    with TestClient(create_app(Settings(database_path=path))) as client:
        assert client.get("/api/v1/movies").status_code == 200

        def write():
            start.wait()
            for _ in range(20):
                with writer.begin() as db:
                    db.execute(
                        text("UPDATE retention_status SET removed_rows=removed_rows+1")
                    )
                time.sleep(0.005)

        def read():
            start.wait()
            response = client.get("/api/v1/movies")
            assert response.headers["X-Cinema-Cache"] == "HIT"
            return response.status_code

        with ThreadPoolExecutor(max_workers=9) as pool:
            writing = pool.submit(write)
            reads = [pool.submit(read) for _ in range(32)]
            start.set()
            assert all(f.result() == 200 for f in reads)
            writing.result()
    with writer.connect() as db:
        assert (
            db.execute(text("SELECT removed_rows FROM retention_status")).scalar_one()
            == 20
        )
        assert not db.execute(text("PRAGMA foreign_key_check")).all()
    writer.dispose()
