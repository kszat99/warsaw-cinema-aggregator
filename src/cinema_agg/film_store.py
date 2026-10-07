"""Durable enrichment store, separate from seat-worker database transactions."""

import json
from contextlib import closing
import sqlite3
from pathlib import Path


def without_descriptions(value):
    """Remove retired plot fields, including from previously cached metadata."""
    if isinstance(value, dict):
        return {key: without_descriptions(item) for key, item in value.items()
                if key not in {"synopsis_excerpt", "synopsis_kind", "overview"}}
    if isinstance(value, list):
        return [without_descriptions(item) for item in value]
    return value


class FilmStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self.connect()) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS movie_sources (url TEXT PRIMARY KEY, payload TEXT NOT NULL)"
            )
            db.execute(
                "CREATE TABLE IF NOT EXISTS film_records (film_key TEXT PRIMARY KEY, tmdb_id INTEGER, payload TEXT NOT NULL)"
            )

    def connect(self):
        return sqlite3.connect(self.path, timeout=5)

    def sources(self):
        with closing(self.connect()) as db, db:
            return {
                url: without_descriptions(json.loads(payload))
                for url, payload in db.execute("SELECT url,payload FROM movie_sources")
            }

    def save(self, sources, rows=()):
        # Called only after HTTP work; never hold a transaction during fetching.
        with closing(self.connect()) as db, db:
            db.executemany(
                "INSERT INTO movie_sources VALUES (?,?) ON CONFLICT(url) DO UPDATE SET payload=excluded.payload",
                [(m["source_url"], json.dumps(without_descriptions(m), ensure_ascii=False)) for m in sources],
            )
            db.executemany(
                "INSERT INTO film_records VALUES (?,?,?) ON CONFLICT(film_key) DO UPDATE SET tmdb_id=excluded.tmdb_id,payload=excluded.payload",
                [
                    (
                        r["film_key"],
                        (r.get("film_metadata") or {}).get("tmdb_id"),
                        json.dumps(without_descriptions(r), ensure_ascii=False),
                    )
                    for r in rows
                ],
            )
