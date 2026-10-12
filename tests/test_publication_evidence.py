import asyncio
from datetime import date

import pytest
from sqlalchemy import text

from cinema_agg.server.catalog import date_catalog
from cinema_agg.server.collector import collect
from cinema_agg.server.database import database_engine
from cinema_agg.server.horizon import publish_horizon
from cinema_agg.server.publication_evidence import backfill, manifest
from cinema_agg.server.retention import run as retain
from test_collector import page, row, setup
from test_horizon import NOW, scope


def catalog(path, day):
    engine = database_engine(path, readonly=True)
    try:
        return (
            date_catalog(
                engine,
                snapshot_id=None,
                start_date=date.fromisoformat(day),
                days=1,
                cinema_id="kinoteka",
                now=NOW,
            )
            .dates[0]
            .cinemas[0]
        )
    finally:
        engine.dispose()


def regular(path, day="2026-09-29", fail=False):
    async def fetch(cinema, target):
        if fail:
            raise RuntimeError("failed")
        return [row(cinema=cinema, day=str(target), title="Current")]

    return asyncio.run(
        collect(path, ["kinoteka"], [date.fromisoformat(day)], fetch, delay_seconds=0)
    )


def test_horizon_and_regular_inherit_exact_unmodified_scopes(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    regular(path)
    near_source = page(path).snapshot.id
    future = publish_horizon(
        path,
        [row(cinema="kinoteka", day="2026-10-01")],
        [{**scope(), "observed_at_ms": NOW}],
        NOW,
    )
    near = catalog(path, "2026-09-29")
    assert near.verification == "verified" and near.verification_inherited
    assert near.verified_source_snapshot_id == near_source
    regular(path)
    result = catalog(path, "2026-10-01")
    assert result.verification == "verified" and result.verification_inherited
    assert result.verified_source_kind == "horizon"
    assert result.verified_source_snapshot_id == future["snapshot_id"]
    assert int(result.last_verified_at.timestamp() * 1000) == NOW


def test_horizon_quarantine_retains_old_verification_provenance(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    first = publish_horizon(
        path,
        [row(cinema="kinoteka", day="2026-10-01", title=str(i)) for i in range(6)],
        [{**scope(count=6), "observed_at_ms": NOW}],
        NOW,
    )
    publish_horizon(
        path,
        [
            row(cinema="kinoteka", day="2026-10-01"),
            row(cinema="kinoteka", day="2026-10-02"),
        ],
        [scope(), scope(day="2026-10-02")],
        NOW,
    )
    result = catalog(path, "2026-10-01")
    assert result.verification == "retained"
    assert result.published_fetch_outcome == "count_drop_quarantined"
    assert result.stored_screenings == 6
    assert result.verified_source_snapshot_id == first["snapshot_id"]


def test_empty_and_failed_unpublished_horizon_attempts_are_durable_not_verified(
    tmp_path,
):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    before = page(path).snapshot.id
    publish_horizon(
        path,
        [],
        [
            scope(outcome="empty_unconfirmed", count=0),
            scope(day="2026-10-02", outcome="fetch_error", count=0),
        ],
        NOW,
    )
    assert page(path).snapshot.id == before
    assert catalog(path, "2026-10-01").verification == "unverified"
    engine = database_engine(path, readonly=True)
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT count(*) FROM horizon_scope_attempts WHERE publication_id IS NULL"
                )
            ).scalar_one()
            == 2
        )
    engine.dispose()


def test_changed_rows_cannot_inherit_verification(tmp_path):
    from cinema_agg.server.contracts import LegacySnapshot
    from cinema_agg.server.importer import store_snapshot
    from datetime import UTC, datetime, timedelta

    path = setup(tmp_path, [row(cinema="kinoteka")])
    regular(path)
    baseline = page(path)
    data = LegacySnapshot(
        generated_at=datetime.now(UTC) + timedelta(seconds=1),
        screenings=[row(cinema="kinoteka", title="Unverified replacement")],
    )
    engine = database_engine(path, readonly=False)
    with engine.begin() as db:
        store_snapshot(db, data, data.model_dump_json().encode(), "UTC")
    engine.dispose()
    assert catalog(path, "2026-09-29").verification == "stored_unverified"
    assert page(path).snapshot.id != baseline.snapshot.id


def test_staging_count_mismatch_cannot_verify_or_overwrite(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    result = publish_horizon(
        path, [row(cinema="kinoteka", day="2026-10-01")], [scope(count=2)], NOW
    )
    assert result["snapshot_id"] is None
    assert result["scope_issues"][0]["outcome"] == "staging_count_mismatch"


def test_manifest_is_multiset_and_includes_scrape_time():
    from cinema_agg.server.importer import prepare_snapshot
    from cinema_agg.server.contracts import LegacySnapshot

    data = LegacySnapshot(
        generated_at="2026-09-29T10:00:00+02:00",
        screenings=[row(cinema="kinoteka"), row(cinema="kinoteka", title="Another")],
    )
    prepared = prepare_snapshot(data, b"test", "UTC")
    assert prepared.scopes == manifest(list(reversed(prepared.rows)))
    changed = [{**r, "scraped_at_ms": r["scraped_at_ms"] + 1} for r in prepared.rows]
    assert manifest(changed) != prepared.scopes


def test_provenance_survives_source_snapshot_expiry(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    regular(path)
    source = page(path).snapshot.id
    publish_horizon(path, [row(cinema="kinoteka", day="2026-10-01")], [scope()], NOW)
    engine = database_engine(path, readonly=False)
    with engine.connect() as db:
        generated = db.execute(
            text("SELECT generated_at_ms FROM imports WHERE id=:id"), {"id": source}
        ).scalar_one()
    retain(engine, generated + 8 * 86_400_000, apply=True)
    result = catalog(path, "2026-09-29")
    assert result.verification == "verified"
    assert result.verified_source_snapshot_id == source
    with engine.connect() as db:
        assert not db.execute(text("PRAGMA foreign_key_check")).all()
    engine.dispose()


def test_backfill_recovers_published_regular_only_and_is_idempotent(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    regular(path)
    source = page(path).snapshot.id
    publish_horizon(path, [row(cinema="kinoteka", day="2026-10-01")], [scope()], NOW)
    engine = database_engine(path, readonly=False)
    with engine.begin() as db:
        db.execute(text("DELETE FROM snapshot_scope_evidence"))
    engine.dispose()
    backfill(path)
    assert catalog(path, "2026-09-29").verified_source_snapshot_id == source
    assert catalog(path, "2026-10-01").verification == "stored_unverified"
    assert backfill(path)["mismatched_scopes"] == 0


def test_partial_regular_refresh_retains_last_verified_source(tmp_path):
    path = setup(tmp_path, [row(cinema="kinoteka")])
    regular(path)
    source = page(path).snapshot.id

    async def fetch(cinema, target):
        if str(target) == "2026-09-29":
            raise RuntimeError("transport failed")
        return [row(cinema=cinema, day=str(target))]

    asyncio.run(
        collect(
            path,
            ["kinoteka"],
            [date(2026, 9, 29), date(2026, 9, 30)],
            fetch,
            delay_seconds=0,
        )
    )
    result = catalog(path, "2026-09-29")
    assert result.verification == "retained"
    assert result.published_fetch_outcome == "fetch_error"
    assert result.verified_source_snapshot_id == source
    assert result.last_verified_at is not None


def test_failed_horizon_publication_rolls_back_rows_and_evidence(tmp_path, monkeypatch):
    from cinema_agg.server import horizon

    path = setup(tmp_path, [row(cinema="kinoteka")])
    before = page(path).snapshot.id
    real = horizon.horizon_attempts

    def fail(db, results, snapshot):
        real(db, results, snapshot)
        raise RuntimeError("publication interrupted")

    monkeypatch.setattr(horizon, "horizon_attempts", fail)
    with pytest.raises(RuntimeError):
        publish_horizon(
            path, [row(cinema="kinoteka", day="2026-10-01")], [scope()], NOW
        )
    assert page(path).snapshot.id == before
    engine = database_engine(path, readonly=True)
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT count(*) FROM horizon_scope_attempts")).scalar_one()
            == 0
        )
        assert (
            db.execute(
                text("SELECT count(*) FROM snapshot_scope_evidence")
            ).scalar_one()
            == 0
        )
    engine.dispose()
