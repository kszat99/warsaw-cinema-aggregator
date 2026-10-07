"""Durable enrichment store, separate from seat-worker database transactions."""

import json
from contextlib import closing
import sqlite3
from pathlib import Path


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
                url: json.loads(payload)
                for url, payload in db.execute("SELECT url,payload FROM movie_sources")
            }

    def save(self, sources, rows=()):
        # Called only after HTTP work; never hold a transaction during fetching.
        with closing(self.connect()) as db, db:
            db.executemany(
                "INSERT INTO movie_sources VALUES (?,?) ON CONFLICT(url) DO UPDATE SET payload=excluded.payload",
                [(m["source_url"], json.dumps(m, ensure_ascii=False)) for m in sources],
            )
            db.executemany(
                "INSERT INTO film_records VALUES (?,?,?) ON CONFLICT(film_key) DO UPDATE SET tmdb_id=excluded.tmdb_id,payload=excluded.payload",
                [
                    (
                        r["film_key"],
                        (r.get("film_metadata") or {}).get("tmdb_id"),
                        json.dumps(r, ensure_ascii=False),
                    )
                    for r in rows
                ],
            )
