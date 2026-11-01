import json
from datetime import UTC, datetime

import pytest
from sqlalchemy import text

from cinema_agg.server import retention
from cinema_agg.server.contracts import LegacySnapshot
from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.importer import store_snapshot
from cinema_agg.server.repository import SnapshotNotFound, screenings_page

NOW = 1_791_900_000_000
DAY = retention.DAY


def publish(engine, generated, *, start=NOW, url="https://example.com/book/1", count=1):
    stamp = lambda ms: datetime.fromtimestamp(ms / 1000, UTC).isoformat()
    raw = json.dumps(
        dict(
            generated_at=stamp(generated),
            screenings=[
                dict(
                    cinema_id="untracked",
                    cinema_name="Example",
                    title_raw="Example",
                    title_norm="example",
                    starts_at=stamp(start + i),
                    scraped_at=stamp(generated),
                    booking_url=url,
                )
                for i in range(count)
            ],
        )
    ).encode()
    with engine.begin() as db:
        return store_snapshot(db, LegacySnapshot.model_validate_json(raw), raw, "UTC")[
            "snapshot_id"
        ]


@pytest.fixture
def engine(tmp_path):
    path = tmp_path / "history.sqlite3"
    migrate(path)
    engine = database_engine(path, readonly=False)
    yield engine
    engine.dispose()


def test_dry_run_and_latest_protection(engine):
    old = publish(engine, NOW - 9 * DAY)
    latest = publish(engine, NOW - 8 * DAY)
    result = retention.run(engine, NOW)
    assert result["candidate_snapshots"] == 1
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM snapshot_expirations")).scalar_one()
            == 0
        )
    assert retention.run(engine, NOW, apply=True)["removed_rows"] == 1
    assert (
        screenings_page(
            engine, limit=10, offset=0, snapshot_id=latest, include_public=False
        ).total
        == 1
    )
    with pytest.raises(SnapshotNotFound):
        screenings_page(
            engine, limit=10, offset=0, snapshot_id=old, include_public=False
        )


def test_revisions_deduplicate_scrape_times_but_preserve_changed_starts(engine):
    publish(engine, NOW - 10 * DAY)
    publish(engine, NOW - 9 * DAY)
    publish(engine, NOW - 8 * DAY, start=NOW + 300000)
    publish(engine, NOW)
    assert retention.run(engine, NOW, apply=True)["removed_rows"] == 3
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM screening_history")).scalar_one() == 2
        )
        row = db.execute(
            text(
                "SELECT first_seen_ms,last_seen_ms FROM screening_history WHERE starts_at_ms=:start"
            ),
            {"start": NOW},
        ).one()
        assert tuple(row) == (NOW - 10 * DAY, NOW - 9 * DAY)
        assert db.execute(text("SELECT count(*) FROM imports")).scalar_one() == 4
        assert not db.execute(text("PRAGMA foreign_key_check")).all()


def test_metadata_and_run_evidence_survive(engine):
    old = publish(engine, NOW - 9 * DAY)
    publish(engine, NOW)
    with engine.begin() as db:
        db.execute(text("INSERT INTO films VALUES ('film',NULL,0,0)"))
        db.execute(text("INSERT INTO film_payloads VALUES ('payload','{}')"))
        db.execute(
            text("INSERT INTO screening_films VALUES (:id,0,'film',1,'payload')"),
            {"id": old},
        )
        db.execute(
            text(
                "INSERT INTO fetch_runs(id,status,started_at_ms,snapshot_id) VALUES ('run','complete',0,:id)"
            ),
            {"id": old},
        )
    retention.run(engine, NOW, apply=True)
    with engine.connect() as db:
        assert db.execute(
            text("SELECT film_id,payload_id FROM history_films")
        ).one() == ("film", "payload")
        assert (
            db.execute(text("SELECT snapshot_id FROM fetch_runs")).scalar_one() == old
        )
        assert db.execute(text("SELECT count(*) FROM seat_jobs")).scalar_one() == 0
        assert (
            db.execute(text("SELECT count(*) FROM seat_observations")).scalar_one() == 0
        )


@pytest.mark.parametrize("table", ["fetch_runs", "film_enrichment_runs"])
def test_active_operations_defer_pruning(engine, table):
    publish(engine, NOW - 9 * DAY)
    publish(engine, NOW)
    with engine.begin() as db:
        db.execute(
            text(
                f"INSERT INTO {table}(id,status,started_at_ms) VALUES ('running','running',0)"
            )
        )
    assert retention.run(engine, NOW, apply=True)["status"] == "deferred_busy"
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM screenings")).scalar_one() == 2


def test_batch_failure_rolls_back_history_expiry_and_removal(engine, monkeypatch):
    publish(engine, NOW - 9 * DAY)
    publish(engine, NOW)
    real = retention.preserve

    def fail(db, rows, seen):
        real(db, rows, seen)
        raise RuntimeError("interrupted")

    monkeypatch.setattr(retention, "preserve", fail)
    with pytest.raises(RuntimeError):
        retention.run(engine, NOW, apply=True)
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM screenings")).scalar_one() == 2
        assert (
            db.execute(text("SELECT count(*) FROM screening_history")).scalar_one() == 0
        )
        assert (
            db.execute(text("SELECT count(*) FROM snapshot_expirations")).scalar_one()
            == 0
        )


def test_bounded_resume_and_idempotency(engine, monkeypatch):
    publish(engine, NOW - 9 * DAY, count=450)
    publish(engine, NOW)
    real_sleep = retention.time.sleep

    def interrupt(_):
        raise RuntimeError("process stopped after committed batch")

    monkeypatch.setattr(retention.time, "sleep", interrupt)
    with pytest.raises(RuntimeError):
        retention.run(engine, NOW, apply=True)
    monkeypatch.setattr(retention.time, "sleep", real_sleep)
    result = retention.run(engine, NOW, apply=True)
    assert result["removed_rows"] == 250
    assert retention.run(engine, NOW, apply=True)["removed_rows"] == 0
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM screening_history")).scalar_one()
            == 450
        )
        assert (
            db.execute(
                text("SELECT removed_rows FROM snapshot_expirations")
            ).scalar_one()
            == 450
        )


def test_two_day_boundary_keeps_recent_bodies_and_preserves_expired_history(engine):
    old = publish(engine, NOW - 2 * DAY - 1)
    boundary = publish(engine, NOW - 2 * DAY)
    recent = publish(engine, NOW - DAY)
    result = retention.run(engine, NOW, apply=True)
    assert result["removed_rows"] == 1
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM screening_history")).scalar_one() == 1
        )
        assert (
            db.execute(
                text("SELECT snapshot_id FROM snapshot_expirations")
            ).scalar_one()
            == old
        )
    for snapshot in [boundary, recent]:
        assert (
            screenings_page(
                engine, limit=10, offset=0, snapshot_id=snapshot, include_public=False
            ).total
            == 1
        )


def test_backlog_is_visible_and_later_passes_catch_up(engine):
    publish(engine, NOW - 3 * DAY, count=450)
    publish(engine, NOW)
    assert retention.backlog(engine, NOW)["pending_rows"] == 450
    result = retention.run(engine, NOW, apply=True)
    assert result["removed_rows"] == 450
    assert retention.backlog(engine, NOW) == {
        "pending_rows": 0,
        "oldest_pending_ms": None,
    }
