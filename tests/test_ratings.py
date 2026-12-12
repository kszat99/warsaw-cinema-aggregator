import json
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from cinema_agg.server import ratings
from cinema_agg.server.app import create_app
from cinema_agg.server.film_enrichment import publish, select_work
from cinema_agg.server.rating_sources import fetch, letterboxd_rating, tmdb_rating
from cinema_agg.server.rating_views import ratings_view
from cinema_agg.server.settings import Settings
from test_film_enrichment_worker import dataset, group  # noqa: F401


def verified(dataset):
    path, engine, snapshot, now = dataset
    _, selected = select_work(engine, now, 1)
    publish(engine, snapshot, selected, [group(123)], now)
    ratings.plan(engine, now)
    return path, engine, now


def html(identity=123, score=3.8, votes=120, maximum=5):
    return f'<body data-tmdb-type="movie" data-tmdb-id="{identity}">' + (
        '<script type="application/ld+json">/* <![CDATA[ */'
        + json.dumps(
            {
                "@type": "Movie",
                "name": "Film A",
                "aggregateRating": {
                    "ratingValue": score,
                    "ratingCount": votes,
                    "reviewCount": 15,
                    "bestRating": maximum,
                },
            }
        )
        + "/* ]]> */</script></body>"
    )


@pytest.mark.parametrize(
    "score,votes", [(float("nan"), 2), (11, 3), (2, -1), (True, 3), (3, True)]
)
def test_invalid_tmdb_values_rejected(score, votes):
    with pytest.raises(ValueError):
        tmdb_rating(dict(id=123, vote_average=score, vote_count=votes), 123)


def test_parsers_identity_scale_and_zero_votes():
    parsed = letterboxd_rating(html(), 123, "https://letterboxd.com/film/film-a/")
    assert (parsed["score"], parsed["votes"], parsed["reviews"]) == (3.8, 120, 15)
    with pytest.raises(ValueError):
        letterboxd_rating(
            html(identity=999), 123, "https://letterboxd.com/film/film-a/"
        )
    with pytest.raises(ValueError):
        letterboxd_rating(html(maximum=10), 123, "https://letterboxd.com/film/film-a/")
    assert tmdb_rating(dict(id=123, vote_average=0, vote_count=0), 123)["score"] is None
    unpublished = '<body data-tmdb-type="movie" data-tmdb-id="123"><script type="application/ld+json">{"@type":"Movie"}</script>'
    assert (
        letterboxd_rating(unpublished, 123, "https://letterboxd.com/film/film-a/")[
            "outcome"
        ]
        == "not_published"
    )


def test_resolution_is_one_request_and_redirect_cannot_escape():
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(302, headers={"Location": "/film/film-a/"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(client, "letterboxd", 123, None, "")
    assert result == dict(
        outcome="resolved", source_url="https://letterboxd.com/film/film-a/"
    )
    assert len(calls) == 1
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                302, headers={"Location": "https://evil.example/film/a/"}
            )
        )
    ) as client:
        with pytest.raises(ValueError):
            fetch(client, "letterboxd", 123, None, "")


def test_global_pacing_duplicate_films_and_restart(dataset):
    path, engine, now = verified(dataset)
    with engine.connect() as db:
        assert db.execute(text("select count(*) from film_ratings")).scalar_one() == 3
    job = ratings.claim(engine, "letterboxd", now)
    assert job
    ratings.finish(
        engine,
        job,
        dict(outcome="resolved", source_url="https://letterboxd.com/film/film-a/"),
        now + 10,
    )
    assert ratings.claim(engine, "letterboxd", now + 59999) is None
    job = ratings.claim(engine, "letterboxd", now + 60010)
    assert job["source_url"] == "https://letterboxd.com/film/film-a/"
    ratings.finish(
        engine,
        job,
        dict(
            outcome="success",
            score=3.8,
            votes=120,
            reviews=15,
            source_url=job["source_url"],
        ),
        now + 60020,
    )
    assert ratings.claim(engine, "letterboxd", now + 2 * 60000) is None
    # Refreshing the planner cannot reset a successfully collected film's eligibility.
    with engine.begin() as db:
        db.execute(text("UPDATE rating_worker_state SET plan_revision=NULL"))
    ratings.plan(engine, now + 2 * 60000)
    assert ratings.claim(engine, "letterboxd", now + 3 * 60000) is None


def test_planner_preserves_future_eligibility_when_metadata_links_temporarily_absent(
    dataset,
):
    path, engine, now = verified(dataset)
    with engine.connect() as db:
        before = db.execute(
            text("SELECT active_until_ms FROM film_ratings WHERE source='tmdb'")
        ).scalar_one()
    with engine.begin() as db:
        db.execute(text("DELETE FROM screening_films"))
        db.execute(text("UPDATE rating_worker_state SET plan_revision=NULL"))
    ratings.plan(engine, now + 1000)
    with engine.connect() as db:
        assert (
            db.execute(
                text("SELECT active_until_ms FROM film_ratings WHERE source='tmdb'")
            ).scalar_one()
            == before
        )


def test_stale_ratings_catch_up_in_daytime_without_bypassing_pacing(dataset):
    path, engine, now = verified(dataset)
    daytime = int(datetime(2026, 11, 25, 12, tzinfo=ratings.WARSAW).timestamp() * 1000)
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE film_ratings SET checked_at_ms=:checked,active_until_ms=:until,next_attempt_ms=0,outcome='success'"
            ),
            {"checked": daytime - 3 * ratings.DAY, "until": daytime + ratings.DAY},
        )
    job = ratings.claim(engine, "tmdb", daytime)
    assert job is not None
    assert ratings.claim(engine, "tmdb", daytime + 1000) is None


def test_resolved_film_is_fetched_before_resolving_the_entire_backlog(dataset):
    path, engine, now = verified(dataset)
    job = ratings.claim(engine, "letterboxd", now)
    ratings.finish(
        engine,
        job,
        dict(outcome="resolved", source_url="https://letterboxd.com/film/film-a/"),
        now + 1,
    )
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO film_ratings(tmdb_id,source,first_seen_ms,active_until_ms,next_attempt_ms) VALUES(456,'letterboxd',:now,:end,:now)"
            ),
            {"now": now, "end": now + ratings.DAY},
        )
    following = ratings.claim(engine, "letterboxd", now + 60001)
    assert following["tmdb_id"] == 123 and following["source_url"]


def test_failed_refresh_preserves_last_good_and_respects_site_cooldown(dataset):
    path, engine, now = verified(dataset)
    job = ratings.claim(engine, "tmdb", now)
    ratings.finish(
        engine,
        job,
        dict(
            outcome="success",
            score=7.5,
            votes=32,
            reviews=None,
            source_url="https://www.themoviedb.org/movie/123",
        ),
        now + 1,
    )
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE film_ratings SET active_until_ms=:end,next_attempt_ms=0 WHERE source='tmdb'"
            ),
            {"end": now + 14 * ratings.DAY},
        )
    night = ratings.next_night(123, "tmdb", now)
    job = ratings.claim(engine, "tmdb", night)
    assert job
    ratings.finish(
        engine, job, dict(outcome="blocked", retry_after="172800"), night + 1
    )
    view = ratings_view(engine, 123, night + 2).ratings[0]
    assert view.score == 7.5 and view.votes == 32 and view.update_state == "blocked"
    assert int(view.checked_at.timestamp() * 1000) == now + 1
    assert ratings.claim(engine, "tmdb", night + ratings.DAY) is None
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM rating_provider_state WHERE source='tmdb'"
                )
            ).scalar_one()
            == night + 1 + 2 * ratings.DAY
        )


def test_night_refresh_only_and_inactive_films_stop(dataset):
    path, engine, now = verified(dataset)
    noon = int(datetime(2026, 11, 4, 12, tzinfo=ratings.WARSAW).timestamp() * 1000)
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE film_ratings SET checked_at_ms=:old,active_until_ms=:until,next_attempt_ms=0"
            ),
            {"old": noon - ratings.DAY, "until": noon + ratings.DAY},
        )
    assert ratings.claim(engine, "tmdb", noon) is None
    midnight = noon + 12 * 3600_000
    assert ratings.claim(engine, "tmdb", midnight)
    with engine.begin() as db:
        db.execute(
            text("UPDATE film_ratings SET active_until_ms=:past"), {"past": noon - 1}
        )
    assert ratings.claim(engine, "letterboxd", midnight) is None


def test_tick_network_does_not_hold_sqlite_write_lock(dataset):
    path, engine, now = verified(dataset)

    def handler(request):
        with engine.begin() as db:
            db.execute(text("UPDATE rating_worker_state SET heartbeat_ms=heartbeat_ms"))
        if request.url.host == "api.themoviedb.org":
            return httpx.Response(
                200, json=dict(id=123, vote_average=7.4, vote_count=400)
            )
        return httpx.Response(429, headers={"Retry-After": "86400"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = ratings.tick(path, client, "test-key")
    assert result["outcomes"] == dict(
        tmdb="success", letterboxd="blocked", filmweb="identity_unverified"
    )
    (path.parent / "ratings-enabled").touch()
    assert ratings.health(path, now)["status"] == "attention"


def test_public_api_is_read_only_and_explicit_about_histogram_capability(dataset):
    path, engine, now = verified(dataset)
    client = TestClient(create_app(Settings(database_path=path)))
    r = client.get("/api/v1/films/123/ratings")
    assert r.status_code == 200
    tmdb, lb, fw = r.json()["ratings"]
    assert tmdb["histogram"]["kind"] == "not_exposed"
    assert fw["histogram"]["kind"] == "not_available"
    assert fw["source"] == "filmweb" and fw["score"] is None
    assert (
        lb["histogram"]["url"]
        == "https://embed.letterboxd.com/tmdb/123/embed-histogram/"
    )
    assert lb["score"] is None and lb["votes"] is None
    assert client.get("/api/v1/films/999/ratings").status_code == 404
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "select count(*) from film_ratings where last_attempt_ms is not null"
                )
            ).scalar_one()
            == 0
        )


def test_next_night_slots_stay_in_warsaw_night_across_dst():
    for day in ("2026-03-28T12:00:00+01:00", "2026-10-24T12:00:00+02:00"):
        now = int(datetime.fromisoformat(day).timestamp() * 1000)
        for identity in range(40):
            local = datetime.fromtimestamp(
                ratings.next_night(identity, "tmdb", now) / 1000, ratings.WARSAW
            )
            assert local.date() == datetime.fromtimestamp(
                now / 1000, ratings.WARSAW
            ).date() + timedelta(days=1)
            assert 0 <= local.hour < 6


def test_repeated_provider_failure_pauses_other_films(dataset):
    path, engine, now = verified(dataset)
    for i in range(3):
        with engine.begin() as db:
            db.execute(
                text("UPDATE film_ratings SET next_attempt_ms=0 WHERE source='tmdb'")
            )
        job = ratings.claim(engine, "tmdb", now + i * 60001)
        assert job
        ratings.finish(engine, job, dict(outcome="network_error"), now + i * 60001 + 1)
    assert ratings.claim(engine, "tmdb", now + 4 * 60001) is None
    # Independent Letterboxd jobs remain eligible.
    assert ratings.claim(engine, "letterboxd", now + 4 * 60001)


def test_new_publication_reuses_exact_screening_identity_without_duplicate_jobs(
    dataset,
):
    from cinema_agg.server.importer import import_snapshot

    path, engine, now = verified(dataset)
    with engine.connect() as db:
        before = db.execute(
            text("SELECT next_attempt_ms FROM film_ratings WHERE source='tmdb'")
        ).scalar_one()
    source = path.parent / "source.json"
    data = json.loads(source.read_text(encoding="utf8"))
    data["generated_at"] = (
        datetime.fromisoformat(data["generated_at"]) + timedelta(seconds=1)
    ).isoformat()
    source.write_text(json.dumps(data), encoding="utf8")
    import_snapshot(path, source, "UTC")
    assert ratings.plan(engine, now + 1000) == 1
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM film_ratings")).scalar_one() == 3
        assert (
            db.execute(
                text("SELECT next_attempt_ms FROM film_ratings WHERE source='tmdb'")
            ).scalar_one()
            == before
        )


def test_stale_rating_precedes_new_match_search_without_bypassing_retry_time(dataset):
    path, engine, now = verified(dataset)
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE film_ratings SET checked_at_ms=:old,outcome='success',next_attempt_ms=0 WHERE source='tmdb'"
            ),
            {"old": now - 3 * ratings.DAY},
        )
        db.execute(
            text(
                "INSERT INTO film_ratings(tmdb_id,source,first_seen_ms,active_until_ms,next_attempt_ms,outcome) VALUES(999,'tmdb',:now,:until,0,'resolved')"
            ),
            {"now": now, "until": now + ratings.DAY},
        )
    job = ratings.claim(engine, "tmdb", now)
    assert job["tmdb_id"] == 123
    ratings.finish(engine, job, dict(outcome="timeout"), now + 1)
    assert ratings.claim(engine, "tmdb", now + ratings.MINUTE + 2)["tmdb_id"] == 999
