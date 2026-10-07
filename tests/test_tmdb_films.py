import asyncio
from unittest.mock import patch

import httpx

from cinema_agg.posters import film_title
from cinema_agg.tmdb_films import TMDBFilmService


class Posters:
    @property
    def api_key(self):
        return "non-secret-test-credential"

    async def resolve(self, title, original_title=None):
        return {"tmdb_id": 299534}


def movie(**changes):
    return {
        "id": 299534,
        "title": "Avengers: Koniec gry",
        "original_title": "Avengers: Endgame",
        "release_date": "2019-04-24",
        "runtime": 181,
        "overview": "A group of heroes reunites to reverse the devastation caused by their enemy.",
        "credits": {
            "crew": [
                {"job": "Director", "name": "Anthony Russo"},
                {"job": "Director", "name": "Joe Russo"},
            ],
            "cast": [{"name": "Robert Downey Jr."}],
        },
        **changes,
    }


def test_extended_edition_matches_base_identity_and_reuses_details(tmp_path):
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(200, json=movie())

    rows = [
        {
            "title": t,
            "year": None,
            "url": "https://cinema.example/poster.jpg",
            "film_metadata": {},
        }
        for t in [
            "AVENGERS: KONIEC GRY - WERSJA ROZSZERZONA",
            "Avengers: Koniec gry – wersja rozszerzona Infinity Vision",
        ]
    ]

    async def run():
        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with patch("cinema_agg.tmdb_films.httpx.AsyncClient", return_value=client):
            await TMDBFilmService(tmp_path / "cache.json").enrich(rows, Posters())

    asyncio.run(run())
    assert len(calls) == 1
    assert calls[0].url.params["append_to_response"] == "credits"
    for row in rows:
        metadata = row["film_metadata"]
        assert metadata["release_year"] == 2019
        assert metadata["runtime_minutes"] == 181
        assert metadata["runtime_scope"] == "base_film"
        assert "Joe Russo" in metadata["director"]
        assert row["url"] == "https://cinema.example/poster.jpg"
    assert rows[0]["title"].endswith("WERSJA ROZSZERZONA")


def test_known_year_mismatch_does_not_assign_metadata(tmp_path):
    row = {"title": "Avengers: Koniec gry", "year": "2026", "film_metadata": {}}

    async def run():
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=movie())
            )
        )
        service = TMDBFilmService(tmp_path / "cache.json")
        with patch("cinema_agg.tmdb_films.httpx.AsyncClient", return_value=client):
            await service.enrich([row], Posters())
        assert service.errors[0]["reason"] == "Detail title/year mismatch"

    asyncio.run(run())
    assert row["film_metadata"] == {}


def test_ambiguous_match_leaves_cinema_poster_without_metadata(tmp_path):
    class Ambiguous(Posters):
        async def resolve(self, title, original_title=None):
            return {"reason": "No confident match"}

    row = {
        "title": "Lalka",
        "year": None,
        "url": "https://cinema.example/poster.jpg",
        "film_metadata": {},
    }

    async def run():
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: (_ for _ in ()).throw(
                    AssertionError("No movie detail request allowed")
                )
            )
        )
        with patch("cinema_agg.tmdb_films.httpx.AsyncClient", return_value=client):
            await TMDBFilmService(tmp_path / "cache.json").enrich([row], Ambiguous())

    asyncio.run(run())
    assert row["metadata_reason"] == "No confident match"
    assert row["url"] == "https://cinema.example/poster.jpg"
    assert row["film_metadata"] == {}


def test_edition_cleaning_preserves_substantive_sequel_and_horror_titles():
    assert (
        film_title("Avengers: Koniec gry – wersja rozszerzona Infinity Vision")
        == "Avengers: Koniec gry"
    )
    assert film_title("Lalka (ale to horror)") == "Lalka (ale to horror)"
    assert film_title("Totalna magia 2") == "Totalna magia 2"


def test_source_runtime_and_year_are_preserved_with_per_field_provenance(tmp_path):
    source = {
        "production_year": 2019,
        "runtime_minutes": 200,
        "source_url": "https://cinema.example/film",
        "director": "Cinema director",
        "synopsis_excerpt": None,
        "cast": "",
    }
    row = {
        "title": "Avengers: Koniec gry",
        "year": "2019",
        "film_metadata": source,
        "metadata_sources": [source],
    }

    async def run():
        client = httpx.AsyncClient(
            transport=httpx.MockTransport(
                lambda request: httpx.Response(200, json=movie())
            )
        )
        with patch("cinema_agg.tmdb_films.httpx.AsyncClient", return_value=client):
            await TMDBFilmService(tmp_path / "cache.json").enrich([row], Posters())

    asyncio.run(run())
    metadata = row["film_metadata"]
    assert metadata["cast"] == "Robert Downey Jr."
    assert metadata["field_sources"]["cast"].startswith("https://www.themoviedb.org/")
    assert metadata["runtime_minutes"] == 200
    assert metadata["runtime_scope"] == "cinema_film_page"
    assert metadata["field_sources"]["runtime_minutes"] == source["source_url"]
    assert metadata["field_sources"]["synopsis_excerpt"].startswith(
        "https://www.themoviedb.org/"
    )


def test_verified_year_conflict_fills_poster_and_reuses_evidence(tmp_path):
    class Candidates(Posters):
        async def resolve(self, title, original_title=None):
            return {
                "candidates": [
                    {
                        "id": 11167,
                        "original_title": "Peeping Tom",
                        "url": "https://image.tmdb.org/t/p/w342/test.jpg",
                    }
                ]
            }

    source = {
        "original_title": "Peeping Tom",
        "production_year": 1957,
        "director": "Michael Powell",
        "cast": "Anna Massey, Karlheinz Böhm",
        "source_url": "https://kinomuranow.pl/film/podgladacz",
    }
    calls = []

    def handle(request):
        calls.append(request)
        return httpx.Response(
            200,
            json=movie(
                id=11167,
                title="Podglądacz",
                original_title="Peeping Tom",
                release_date="1960-05-16",
                genres=[{"name": "Thriller"}],
                credits={
                    "crew": [{"job": "Director", "name": "Michael Powell"}],
                    "cast": [{"name": "Anna Massey"}, {"name": "Karlheinz Böhm"}],
                },
            ),
        )

    async def run():
        for _ in range(2):
            row = {
                "title": "Podglądacz",
                "year": "1957",
                "url": None,
                "film_metadata": source,
            }
            client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
            with patch("cinema_agg.tmdb_films.httpx.AsyncClient", return_value=client):
                await TMDBFilmService(tmp_path / "cache.json").enrich(
                    [row], Candidates()
                )
            assert row["url"].endswith("test.jpg")
            metadata = row["film_metadata"]
            assert metadata["production_year"] == 1957
            assert metadata["release_year"] == 1960
            assert metadata["identity_evidence"]["year_conflict"]
            assert metadata["genres"] == "Thriller"

    asyncio.run(run())
    assert len(calls) == 2  # candidate verification + detail fetch, then cached
