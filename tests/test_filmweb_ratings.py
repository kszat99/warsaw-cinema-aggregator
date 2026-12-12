import json
from pathlib import Path

import httpx
import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text

from cinema_agg.server import database, ratings
from cinema_agg.server.filmweb_ratings import fetch, film_id, rating
from cinema_agg.server.rating_views import ratings_view
from test_ratings import verified
from test_film_enrichment_worker import dataset  # noqa: F401


EXPECTED = dict(title="Być kochaną", original_title="Elskling", year=2024,
                director="Lilja Ingolfsdottir")


def preview(identity=42, year=2024, director="Lilja Ingolfsdottir"):
    return dict(id=identity, year=year, title={"title": "Być kochaną"},
                originalTitle={"title": "Elskling"}, directors=[{"name": director}])


def histogram(identity=42):
    return dict(id=identity, count=55, rate=7.4,
                **{f"countVote{i}": i for i in range(1, 11)})


def filmweb_job(engine, now):
    with engine.begin() as db:
        # Exact identity metadata supplied by our existing enrichment pipeline.
        raw = db.execute(text("SELECT id,payload FROM film_payloads LIMIT 1")).first()
        data = json.loads(raw.payload)
        data["display_title"] = EXPECTED["title"]
        data["metadata"].update(original_title="Elskling", production_year=2024,
                                 director=EXPECTED["director"])
        db.execute(text("UPDATE film_payloads SET payload=:p WHERE id=:id"),
                   {"p": json.dumps(data), "id": raw.id})
    return ratings.claim(engine, "filmweb", now)


def test_staged_resolution_pacing_restart_histogram_and_failure_preservation(dataset):
    path, engine, now = verified(dataset)
    calls = []

    def handler(request):
        # Provider I/O must occur outside a write transaction.
        with engine.begin() as db:
            db.execute(text("UPDATE rating_worker_state SET heartbeat_ms=heartbeat_ms"))
        calls.append(str(request.url))
        if request.url.path.endswith("search"):
            return httpx.Response(200, json={"searchHits": [
                {"id": 99, "type": "film", "matchedTitle": "Elling"},
                {"id": 42, "type": "film", "matchedTitle": "Elskling"}]})
        if request.url.path.endswith("preview"):
            return httpx.Response(200, json=preview())
        return httpx.Response(200, json=histogram())

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        job = filmweb_job(engine, now)
        first = fetch(client, job)
        assert first["outcome"] == "resolved" and first["source_url"] is None
        ratings.finish(engine, job, first, now + 1)
        assert ratings.claim(engine, "filmweb", now + 59999) is None
        # Fresh claims recover the persisted stage; no process-local cache needed.
        job = ratings.claim(engine, "filmweb", now + 60001)
        second = fetch(client, job)
        assert second["source_url"] == "https://www.filmweb.pl/film?Id=42"
        ratings.finish(engine, job, second, now + 60002)
        job = ratings.claim(engine, "filmweb", now + 120002)
        ratings.finish(engine, job, fetch(client, job), now + 120003)
    assert len(calls) == 3
    result = ratings_view(engine, 123, now + 120004).ratings[2]
    assert result.source == "filmweb" and result.score == 7.4 and result.votes == 55
    assert result.histogram.buckets == list(range(1, 11))
    assert result.histogram.first_rating == 1 and result.histogram.rating_step == 1
    assert ratings.claim(engine, "filmweb", now + 180003) is None
    ratings.finish(engine, job, {"outcome": "blocked", "retry_after": "172800"}, now + 180004)
    retained = ratings_view(engine, 123, now + 180005).ratings[2]
    assert retained.histogram == result.histogram and retained.checked_at == result.checked_at
    assert ratings.claim(engine, "filmweb", now + ratings.DAY) is None


@pytest.mark.parametrize("year,director", [(1990, "Lilja Ingolfsdottir"), (2024, "Someone Else")])
def test_same_title_wrong_year_or_director_is_not_accepted(year, director):
    job = dict(filmweb_expected=EXPECTED, filmweb_state=dict(
        expected=EXPECTED, stage="preview", candidates=[42], cursor=0, verified=[]))
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(
        200, json=preview(year=year, director=director)))) as client:
        assert fetch(client, job)["outcome"] == "identity_unverified"


def test_two_verified_candidates_are_ambiguous_and_missing_metadata_makes_no_request():
    job = dict(filmweb_expected=EXPECTED, filmweb_state=dict(
        expected=EXPECTED, stage="preview", candidates=[41, 42], cursor=1, verified=[41]))
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=preview()))) as client:
        assert fetch(client, job)["outcome"] == "identity_unverified"
    with httpx.Client(transport=httpx.MockTransport(lambda r: pytest.fail("No request expected"))) as client:
        assert fetch(client, {"filmweb_expected": {"title": "Film"}})["outcome"] == "identity_unverified"


def test_missing_year_requires_original_title_director_and_unique_candidate():
    expected = {**EXPECTED, "year": None}
    job = dict(filmweb_expected=expected, filmweb_state=dict(
        expected=expected, stage="preview", candidates=[42], cursor=0, verified=[]))
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=preview()))) as client:
        result = fetch(client, job)
    assert result["outcome"] == "resolved" and result["source_url"].endswith("Id=42")
    assert result["filmweb_state"]["verification_basis"] == "original_title_director_unique_candidate"
    job["filmweb_state"] = dict(expected=expected, stage="preview", candidates=[41,42], cursor=1, verified=[41])
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=preview()))) as client:
        assert fetch(client, job)["outcome"] == "identity_unverified"
    mismatched = preview()
    mismatched["originalTitle"]["title"] = "Another Original"
    job["filmweb_state"] = dict(expected=expected, stage="preview", candidates=[42], cursor=0, verified=[])
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json=mismatched))) as client:
        assert fetch(client, job)["outcome"] == "identity_unverified"


@pytest.mark.parametrize("mutate", [
    lambda x: x.update(id=43), lambda x: x.update(count=56),
    lambda x: x.update(countVote5=-1), lambda x: x.update(countVote1=True),
    lambda x: x.update(rate=float("nan")),
])
def test_invalid_histogram_or_identity_is_rejected(mutate):
    data = histogram()
    mutate(data)
    with pytest.raises(ValueError):
        rating(data, 42)


def test_actual_sparse_filmweb_histogram_is_valid_but_missing_nonzero_votes_are_not():
    # Production failure, Filmweb10119622: countVote1 omitted, all26 votes
    # accounted for in the other nine buckets. Never invent votes for a gap.
    data = dict(id=10119622, count=26, rate=5.69231, countVote2=2,
                countVote3=0, countVote4=4, countVote5=3, countVote6=9,
                countVote7=5, countVote8=3, countVote9=0, countVote10=0)
    result = rating(data, 10119622)
    assert result['histogram'] == [0,2,0,4,3,9,5,3,0,0]
    assert result['votes'] == sum(result['histogram']) == 26
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200,json={**data,'count':27}))) as client:
        invalid = fetch(client,dict(source_url='https://www.filmweb.pl/film?Id=10119622',description_checked_at_ms=1))
    assert invalid == dict(outcome='invalid_data',failure_scope='film',http_status=200,
                           diagnostics=dict(code='histogram_total_mismatch',votes=27,histogram_total=26))
    for bad in [None,True,-1,'0']:
        with pytest.raises(ValueError):rating({**data,'countVote1':bad},10119622)
    assert rating(dict(id=42,count=0,rate=None),42)['histogram'] == [0]*10


def test_one_film_histogram_failure_cannot_pause_the_provider_or_erase_good_values(dataset):
    path, engine, now = verified(dataset)
    job = filmweb_job(engine,now)
    ratings.finish(engine,job,rating(histogram(),42),now+1)
    for attempt in range(3):
        ratings.finish(engine,{**job,'failures':attempt},dict(outcome='invalid_data',failure_scope='film'),now+2+attempt)
    with engine.begin() as db:
        assert tuple(db.execute(text("SELECT failures,cooldown_until_ms FROM rating_provider_state WHERE source='filmweb'")).one()) == (0,0)
        row=db.execute(text("SELECT score,votes,checked_at_ms FROM film_ratings WHERE source='filmweb'")).one()
        assert tuple(row)==(7.4,55,now+1)
        db.execute(text("INSERT INTO film_ratings(tmdb_id,source,first_seen_ms,active_until_ms,next_attempt_ms) VALUES(456,'filmweb',:now,:end,0)"),{'now':now,'end':now+ratings.DAY})
    assert ratings.claim(engine,'filmweb',now+60001)['tmdb_id']==456
    # Genuine transport errors retain their provider-wide circuit breaker.
    for attempt in range(3):
        ratings.finish(engine,{**job,'failures':attempt},dict(outcome='network_error'),now+120000+attempt)
    with engine.connect() as db:
        assert db.execute(text("SELECT cooldown_until_ms FROM rating_provider_state WHERE source='filmweb'")).scalar_one()>now+120000


def test_verified_url_cannot_escape_and_blocked_response_is_not_followed():
    for url in ["https://evil.example/film?Id=42", "http://www.filmweb.pl/film?Id=42",
                "https://www.filmweb.pl/film?Id=42&Id=43"]:
        with pytest.raises(ValueError):
            film_id(url)
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"Retry-After": "86400"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(client, {"source_url": "https://www.filmweb.pl/film?Id=42"})
    assert len(calls) == 1 and result["outcome"] == "blocked"


def test_migration_preserves_existing_ratings_and_provider_budget(tmp_path):
    path = tmp_path / "old.sqlite3"
    engine = database.database_engine(path, readonly=False, create=True)
    config = Config()
    config.set_main_option("script_location", str(Path(database.__file__).parent / "migrations"))
    with engine.begin() as db:
        config.attributes["connection"] = db
        command.upgrade(config, "0020_identity_corrections")
        db.execute(text("INSERT INTO film_ratings(tmdb_id,source,first_seen_ms,active_until_ms,score,votes,checked_at_ms,next_attempt_ms) VALUES(123,'letterboxd',1,999,3.8,120,2,900)"))
        db.execute(text("UPDATE rating_provider_state SET last_request_ms=123,cooldown_until_ms=456 WHERE source='letterboxd'"))
        before = tuple(db.execute(text("SELECT * FROM film_ratings")).one())
    database.migrate(path)
    with engine.connect() as db:
        after = tuple(db.execute(text("SELECT * FROM film_ratings")).one())
        assert after == (*before, None, None)
        assert tuple(db.execute(text("SELECT last_request_ms,cooldown_until_ms FROM rating_provider_state WHERE source='letterboxd'")).one()) == (123, 456)
        assert db.execute(text("SELECT count(*) FROM rating_provider_state")).scalar_one() == 3
    engine.dispose()


def test_description_backfill_is_paced_preserves_rating_time_and_is_served_in_polish(dataset):
    path, engine, now = verified(dataset)
    job = filmweb_job(engine, now)
    with engine.begin() as db:
        db.execute(text("UPDATE film_ratings SET source_url='https://www.filmweb.pl/film?Id=42',score=7.4,votes=55,checked_at_ms=:old,outcome='success' WHERE source='filmweb'"),{'old':now-1000})
    # Undo the test claim lease only; its provider request budget remains enforced.
    with engine.begin() as db:db.execute(text("UPDATE film_ratings SET next_attempt_ms=0 WHERE source='filmweb'"))
    assert ratings.claim(engine,'filmweb',now+59999) is None
    job=ratings.claim(engine,'filmweb',now+60001)
    response=preview();response['plot']={'synopsis':'<b>Krótki polski opis.</b>','author':'Autor'}
    calls=[]
    def handler(request):
        calls.append(str(request.url));return httpx.Response(200,json=response)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=fetch(client,job)
        assert result['outcome']=='described'
        ratings.finish(engine,job,result,now+60002)
    value=ratings_view(engine,123,now+60003).ratings[2]
    assert value.score==7.4 and int(value.checked_at.timestamp()*1000)==now-1000
    assert value.description.text=='Krótki polski opis.' and value.description.language=='pl'
    assert value.description.author=='Autor' and calls[0].endswith('/preview') and len(calls)==1
    assert ratings.claim(engine,'filmweb',now+120003) is None


def test_empty_description_is_checked_once_and_wrong_id_cannot_be_saved():
    job={'source_url':'https://www.filmweb.pl/film?Id=42','description_checked_at_ms':None}
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=preview(43)))) as client:
        with pytest.raises(ValueError):fetch(client,job)
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=preview()))) as client:
        result=fetch(client,job)
    assert result['filmweb_description']['text'] is None


def test_unique_candidate_keeps_its_description_when_last_candidate_is_rejected():
    state={'expected':EXPECTED,'stage':'preview','candidates':[42,43],'cursor':0,'verified':[]}
    job={'filmweb_expected':EXPECTED,'filmweb_state':state}
    response=preview();response['plot']={'synopsis':'Opis właściwego filmu.'}
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=response))) as client:
        first=fetch(client,job)
    job['filmweb_state']=first['filmweb_state']
    bad=preview(43,year=1990);bad['plot']={'synopsis':'Opis innego filmu.'}
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(200,json=bad))) as client:
        second=fetch(client,job)
    assert second['source_url'].endswith('Id=42')
    assert second['filmweb_description']['text']=='Opis właściwego filmu.'
