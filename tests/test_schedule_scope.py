import asyncio
from datetime import date

from sqlalchemy import text

from cinema_agg.server.collector import collect, legacy_catalog
from cinema_agg.server.database import database_engine
from cinema_agg.server.schedule_sources import SCHEDULE_CINEMAS, SCHEDULE_ONLY_CINEMAS
from cinema_agg.server.seat_pilot import plan
from cinema_agg.server.seat_providers import PROVIDERS, cinema_name
from test_collector import page, row, setup


def test_schedule_scope_covers_catalog_without_enabling_extra_seat_adapters():
    catalog, _ = legacy_catalog()
    assert set(SCHEDULE_CINEMAS) == set(catalog)
    assert len(SCHEDULE_CINEMAS) == len(set(SCHEDULE_CINEMAS))
    assert set(SCHEDULE_ONLY_CINEMAS).isdisjoint(PROVIDERS)
    for venue in SCHEDULE_ONLY_CINEMAS:
        assert cinema_name(venue) == catalog[venue].name


def test_schedule_only_rows_publish_without_creating_seat_jobs(tmp_path):
    path = setup(tmp_path)

    async def fetch(cinema, target):
        return [row(cinema=cinema, day=str(target), title="Film")]

    result = asyncio.run(collect(path, list(SCHEDULE_ONLY_CINEMAS),
        [date(2026, 9, 29)], fetch, delay_seconds=0))
    assert result["status"] == "complete"
    assert {r.cinema_id for r in page(path).screenings} == set(SCHEDULE_ONLY_CINEMAS)
    engine = database_engine(path, readonly=False)
    try:
        plan(engine, 1790700000000)
        with engine.connect() as db:
            assert db.execute(text("SELECT count(*) FROM seat_jobs")).scalar_one() == 0
            assert db.execute(text("SELECT count(*) FROM fetch_results WHERE outcome='accepted'")).scalar_one() == 4
    finally:
        engine.dispose()
