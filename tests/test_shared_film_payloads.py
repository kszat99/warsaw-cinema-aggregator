import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import text

from cinema_agg.server.database import database_engine, migrate


def test_upgrade_preserves_every_historical_value_and_deduplicates(tmp_path):
    path = tmp_path / "history.sqlite3"
    engine = database_engine(path, readonly=False, create=True)
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parents[1] / "src/cinema_agg/server/migrations"))
    original = [{"metadata": {"director": "Żółć", "runtime": 90}, "source": "cinema"},
                {"source": "cinema", "metadata": {"runtime": 90, "director": "Żółć"}},
                {"metadata": {"director": "Żółć", "runtime": 110}, "source": "cinema"}]
    with engine.begin() as db:
        config.attributes["connection"] = db
        command.upgrade(config, "0012_film_metadata")
        db.execute(text("INSERT INTO imports VALUES ('snapshot','sha','UTC',1,1,3)"))
        db.execute(text("INSERT INTO films VALUES ('film',NULL,1,1)"))
        for i, payload in enumerate(original):
            db.execute(text("INSERT INTO screenings VALUES ('snapshot',:i,'cinema','Cinema','Film','film',2,1,NULL,'org','[]',NULL,NULL)"), {"i": i})
            db.execute(text("INSERT INTO screening_films VALUES ('snapshot',:i,'film',:time,:payload)"),
                       {"i": i, "time": i + 10, "payload": json.dumps(payload, ensure_ascii=False)})
    engine.dispose()
    migrate(path)
    migrate(path)
    engine = database_engine(path, readonly=True)
    try:
        with engine.begin() as db:
            rows = db.execute(text("SELECT f.ordinal,f.film_id,f.enriched_at_ms,p.payload FROM screening_films f JOIN film_payloads p ON p.id=f.payload_id ORDER BY f.ordinal")).all()
            assert len(rows) == 3
            assert [json.loads(r[3]) for r in rows] == original
            assert [r[2] for r in rows] == [10, 11, 12]
            assert {r[1] for r in rows} == {"film"}
            assert db.execute(text("SELECT count(*) FROM film_payloads")).scalar_one() == 2
            assert not db.execute(text("PRAGMA foreign_key_check")).all()
    finally:
        engine.dispose()
