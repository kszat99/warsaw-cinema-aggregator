"""Private review decisions for the loopback preview. Never write to the VPS."""

import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from cinema_agg.posters import title_key
from cinema_agg.server.film_metadata import STABLE, TYPES, facets


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)
    tmdb_id: StrictInt | None = Field(default=None, gt=0, le=2147483647)
    rejected: list[StrictInt] = Field(default_factory=list, max_length=50)
    original_title: str | None = Field(default=None, min_length=1, max_length=300)
    director: str | None = Field(default=None, min_length=1, max_length=500)
    cast: str | None = Field(default=None, min_length=1, max_length=1000)
    genres: str | None = Field(default=None, min_length=1, max_length=300)
    production_year: int | None = Field(default=None, ge=1870, le=2200)
    release_year: int | None = Field(default=None, ge=1870, le=2200)
    event_type: str | None = None
    merge_into: str | None = Field(default=None, min_length=1, max_length=100)
    note: str = Field(default="", max_length=500)

    @model_validator(mode="after")
    def consistent(self):
        if self.event_type is not None and self.event_type not in TYPES:
            raise ValueError("Invalid event")
        if (
            any(not 0 < x <= 2147483647 for x in self.rejected)
            or self.tmdb_id in self.rejected
        ):
            raise ValueError("Invalid rejection")
        return self


def scope(movie):
    film = movie.get("film") or {}
    # Reject reuse after a changed identity, edition or conflicting new evidence.
    values = [
        movie["id"],
        movie["title"],
        movie["version"],
        film.get("id"),
        film.get("tmdb_id"),
        film.get("original_title"),
        film.get("director"),
        film.get("production_year"),
    ]
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def summary(movie):
    f = movie.get("film") or {}
    return {
        "title": movie["title"],
        "id": movie["id"],
        "version": movie["version"],
        "film": {
            k: f.get(k)
            for k in (*STABLE, "tmdb_id", "source_urls", "field_sources", "event_type")
        },
        "venues": Counter(s["cinema_name"] for s in movie["screenings"]),
        "count": len(movie["screenings"]),
    }


class Conflict(Exception):
    pass


class Reviews:
    conflict = Conflict

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS reviews (
                    revision INTEGER PRIMARY KEY, scope TEXT NOT NULL,
                    title TEXT NOT NULL, changed TEXT NOT NULL, decision TEXT NOT NULL);
                CREATE INDEX IF NOT EXISTS review_scope ON reviews(scope, revision);
                CREATE TABLE IF NOT EXISTS catalogue (
                    id INTEGER PRIMARY KEY, payload TEXT NOT NULL);
            """)

    def remember(self, records):
        with closing(sqlite3.connect(self.path)) as db, db:
            for record in records:
                identity = record.get("tmdb_id")
                if type(identity) is not int or identity <= 0:
                    continue
                old = db.execute(
                    "SELECT payload FROM catalogue WHERE id=?", (identity,)
                ).fetchone()
                item = json.loads(old[0]) if old else {}
                for key in (*STABLE, "display_title"):
                    if record.get(key):
                        item[key] = record[key]
                db.execute(
                    "INSERT OR REPLACE INTO catalogue VALUES (?,?)",
                    (identity, json.dumps(item, ensure_ascii=False)),
                )

    def save(self, week, key, revision, patch):
        movies = {scope(m): m for m in week["movies"]}
        if key not in movies or type(revision) is not int:
            raise Conflict
        movie = movies[key]
        original = (movie.get("film") or {}).get("tmdb_id")
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            rows = db.execute(
                "SELECT revision,decision FROM reviews WHERE scope=? ORDER BY revision DESC LIMIT 2",
                (key,),
            ).fetchall()
            if revision != (rows[0][0] if rows else 0):
                raise Conflict
            if patch is None:
                if not rows:
                    raise Conflict
                patch = json.loads(rows[1][1]) if len(rows) > 1 else {}
            change = Decision.model_validate(patch)
            if (
                original
                and change.tmdb_id
                and original != change.tmdb_id
                and original not in change.rejected
            ):
                raise ValueError("Reject the previous ID first")
            if change.merge_into:
                target = movies.get(change.merge_into)
                if (
                    not target
                    or target is movie
                    or movie["version"] != target["version"]
                    or not change.tmdb_id
                    or (target.get("film") or {}).get("tmdb_id") != change.tmdb_id
                    or target["film"].get("identity_status") != "tmdb_verified"
                ):
                    raise ValueError("Invalid merge")
            db.execute(
                "INSERT INTO reviews(scope,title,changed,decision) VALUES (?,?,?,?)",
                (
                    key,
                    movie["title"],
                    datetime.now(UTC).isoformat(),
                    change.model_dump_json(exclude_defaults=True),
                ),
            )

    def state(self):
        with closing(sqlite3.connect(self.path)) as db:
            records = {
                i: json.loads(body)
                for i, body in db.execute("SELECT id,payload FROM catalogue")
            }
            logs = {}
            for rev, key, changed, decision in db.execute(
                "SELECT revision,scope,changed,decision FROM reviews ORDER BY revision DESC"
            ):
                logs.setdefault(key, []).append(
                    dict(revision=rev, changed=changed, decision=json.loads(decision))
                )
            return records, logs

    def project(self, week, *, queue=False):
        records, logs = self.state()
        index = {}
        for identity, record in records.items():
            for field in ("display_title", "original_title"):
                if record.get(field):
                    index.setdefault(title_key(record[field]), set()).add(identity)
        rows, movies, merges = [], {}, {}
        for raw in week["movies"]:
            key = scope(raw)
            history = logs.get(key, [])
            change = history[0]["decision"] if history else {}
            film = dict(raw.get("film") or {})
            sources = dict(film.get("field_sources") or {})
            old = film.get("tmdb_id")
            rejected = change.get("rejected", [])
            identity = change.get("tmdb_id", None if old in rejected else old)
            if old != identity:
                film.update(
                    tmdb_id=identity,
                    identity_status="manual" if identity else "provisional",
                    ratings_url=f"/api/v1/films/{identity}/ratings"
                    if identity
                    else None,
                )
                film.pop("id", None)
                if old:
                    for field, url in list(sources.items()):
                        if "themoviedb.org/" in url:
                            film.pop(field, None)
                            sources.pop(field)
                    film.pop("release_year", None)
                    if film.get("runtime_scope") == "base_film":
                        film.pop("runtime_minutes", None)
            record = records.get(identity, {})
            for field in STABLE:
                if field in change:
                    film[field] = change[field]
                    sources.pop(field, None)
                elif not film.get(field) and record.get(field):
                    film[field] = record[field]
                    sources[field] = f"https://www.themoviedb.org/movie/{identity}"
            film["field_sources"] = sources
            film.update(facets(raw["title"], film.get("director"), film.get("genres")))
            if "event_type" in change:
                film["event_type"] = change["event_type"]
            film["missing_fields"] = [
                field for field in film.get("missing_fields", []) if not film.get(field)
            ]
            movie = {**raw, "film": film}
            movies[key] = movie
            if change.get("merge_into"):
                merges[key] = change["merge_into"]
            if queue:
                candidates = set()
                for label in (
                    raw["title"],
                    film.get("original_title"),
                    *raw.get("title_variants", []),
                ):
                    if label:
                        candidates.update(index.get(title_key(label), ()))
                rows.append(
                    dict(
                        **summary(movie),
                        key=key,
                        history=history,
                        original=old,
                        base=summary(raw)["film"],
                        candidates=sorted(candidates.difference(rejected))[:10],
                    )
                )
        if queue:
            return dict(as_of=week["as_of"], rows=rows, catalogue=records)
        for key, target in merges.items():
            if target not in movies or target in merges:
                continue
            left, right = movies[key], movies[target]
            if not left["film"].get("tmdb_id") or left["film"]["tmdb_id"] != right[
                "film"
            ].get("tmdb_id"):
                continue
            shows = sorted(
                left["screenings"] + right["screenings"], key=lambda s: s["starts_at"]
            )
            movies[target] = dict(
                right,
                screenings=shows,
                screening_count=len(shows),
                title_variants=sorted(
                    set(
                        [
                            *right["title_variants"],
                            *left["title_variants"],
                            left["title"],
                        ]
                    )
                ),
            )
            del movies[key]
        return dict(week, movies=list(movies.values()))
