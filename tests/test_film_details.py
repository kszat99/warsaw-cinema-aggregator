import asyncio
from datetime import datetime
from unittest.mock import patch

import httpx

from cinema_agg.film_details import FilmDetailService, detail_url, parse_details
from cinema_agg.models import Screening
from cinema_agg.posters import PosterService, enrich_posters, write_review


def muranow_page():
    fields = {
        "original-title": "Rose",
        "production-year": "2026",
        "director": "Markus Schleinzer",
        "duration": "94 min",
    }
    return (
        '<h1>"Róża" pokaz przedpremierowy w ramach cyklu Spotkania Filozoficzne</h1>'
        + "".join(
            f'<div class="field--name-field-movie-{k}"><div class="field__item">{v}</div></div>'
            for k, v in fields.items()
        )
        + """<img class="image-style-slide" src="/still.jpg">
        <img class="image-style-wide" src="/program-banner.jpg">
        <img class="image-style-wide" src="/rose_plakat.jpg">
        <div class="field--name-body"><p>SPOTKANIA FILOZOFICZNE to cykl spotkań z publicznością i zaproszonymi gośćmi.</p>
        <p>O filmie:</p><p>A traveller arrives at a remote village and must hide a secret while building a new life among suspicious neighbours in a changing world.</p></div>
        <div><p>Press quote and newsletter must never become the synopsis.</p></div>"""
    )


def screening(cinema, title, url=None):
    return Screening(
        cinema_id=cinema,
        cinema_name=cinema,
        title_raw=title,
        title_norm=title.lower(),
        starts_at=datetime(2026, 10, 7, 19),
        booking_url=url,
    )


def test_explicit_film_fields_poster_and_plot_exclude_event_and_stills():
    result = parse_details(
        muranow_page(), "https://kinomuranow.pl/film/rose", "muranow"
    )
    assert result["display_title"] == "Róża"
    assert result["original_title"] == "Rose"
    assert result["production_year"] == 2026
    assert result["director"] == "Markus Schleinzer"
    assert result["runtime_minutes"] == 94
    assert result["poster_url"] == "https://kinomuranow.pl/rose_plakat.jpg"
    assert result["synopsis_excerpt"].startswith("A traveller")
    assert len(result["synopsis_excerpt"].split()) <= 24
    assert "Press quote" not in result["synopsis_excerpt"]


def test_iluzjon_explicit_poster_field_uses_site_base_and_production_year():
    html = (
        '<base href="https://www.iluzjon.fn.org.pl/"><h2>Orlando</h2>'
        + "".join(
            f"<dl><dt>{k}:</dt><dd>{v}</dd></dl>"
            for k, v in [
                ("Tytuł oryg.", "Orlando"),
                ("Rok produkcji", "1992"),
                ("Reżyseria", "Sally Potter"),
                ("Czas trwania", "93 min."),
            ]
        )
        + '<div class="movie-cover"><img src="public/still.jpg"></div><div class="plakat"><img src="public/poster.jpg"></div>'
    )
    result = parse_details(
        html, "https://www.iluzjon.fn.org.pl/filmy/info/4142/orlando.html", "iluzjon"
    )
    assert result["poster_url"] == "https://www.iluzjon.fn.org.pl/public/poster.jpg"
    assert result["production_year"] == 1992 and result["runtime_minutes"] == 93
    assert detail_url(
        "https://www.iluzjon.fn.org.pl/filmy/info/4142/orlando.html?rep=533", "iluzjon"
    ).endswith("orlando.html")
    assert detail_url("https://evil.example/film/rose", "muranow") is None


def test_film_page_cached_across_screenings_and_later_review_runs(tmp_path):
    calls = []

    def handle(request):
        calls.append(str(request.url))
        return httpx.Response(
            200, text="<h2>Orlando</h2><dl><dt>Rok produkcji:</dt><dd>1992</dd></dl>"
        )

    async def run():
        rows = [
            screening(
                "iluzjon",
                "Orlando",
                f"https://www.iluzjon.fn.org.pl/filmy/info/4142/orlando.html?rep={i}",
            )
            for i in [1, 2]
        ]
        for _ in range(2):
            client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
            with patch(
                "cinema_agg.film_details.httpx.AsyncClient", return_value=client
            ):
                result = await FilmDetailService(tmp_path / "cache.json").enrich(rows)
                assert len(result) == 1

    asyncio.run(run())
    assert len(calls) == 1


def test_correlated_preview_shares_poster_but_keeps_booking_labels(tmp_path):
    special = screening(
        "muranow",
        '"Róża" pokaz przedpremierowy w ramach cyklu Spotkania Filozoficzne',
        "https://kinomuranow.pl/tickets/1/buy",
    )
    regular = screening(
        "iluzjon", "Róża", "https://www.iluzjon.fn.org.pl/filmy/info/1/roza.html"
    )
    metadata = parse_details(
        muranow_page(), "https://kinomuranow.pl/film/rose", "muranow"
    )

    class NoLookup:
        async def resolve(self, title):
            raise AssertionError("Cinema poster should avoid TMDB lookup")

    rows = asyncio.run(
        enrich_posters(
            [special, regular],
            NoLookup(),
            film_details={f"muranow|{special.title_raw}": metadata},
        )
    )
    assert len(rows) == 1 and rows[0]["screening_count"] == 2
    assert special.poster_url == regular.poster_url == metadata["poster_url"]
    assert special.title_raw in [b["title_raw"] for b in rows[0]["booking_links"]]
    write_review(rows, tmp_path)
    page = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "Production year" in page and "Markus Schleinzer" in page
    assert "Film details / full description" in page


def test_transliterated_original_title_keeps_translated_title_for_matching(tmp_path):
    async def run():
        def handle(request):
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": 1,
                            "title": "Mój sąsiad Totoro",
                            "original_title": "となりのトトロ",
                            "release_date": "1988-04-16",
                            "poster_path": "/poster.jpg",
                        }
                    ]
                },
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with patch("cinema_agg.posters.httpx.AsyncClient", return_value=client):
            decision = await PosterService("test", tmp_path / "tmdb.json").resolve(
                "Mój sąsiad Totoro (1988)", original_title="Tonari no Totoro"
            )
        assert decision["tmdb_id"] == 1 and decision["url"]

    asyncio.run(run())


def test_year_conflict_shows_candidate_without_accepting_it(tmp_path):
    async def run():
        def handle(request):
            results = (
                []
                if "primary_release_year" in request.url.params
                else [
                    {
                        "id": 1,
                        "title": "Podglądacz",
                        "original_title": "Peeping Tom",
                        "release_date": "1960-04-07",
                        "poster_path": "/poster.jpg",
                    }
                ]
            )
            return httpx.Response(200, json={"results": results})

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        with patch("cinema_agg.posters.httpx.AsyncClient", return_value=client):
            decision = await PosterService("test", tmp_path / "tmdb.json").resolve(
                "Podglądacz (1957)", original_title="Peeping Tom"
            )
        assert decision["url"] is None
        assert "conflicts" in decision["reason"]
        assert decision["candidates"][0]["release_date"].startswith("1960")

    asyncio.run(run())


def test_unapproved_redirect_is_not_followed_or_cached(tmp_path):
    calls = []

    async def run():
        def handle(request):
            calls.append(str(request.url))
            return httpx.Response(
                302, headers={"Location": "https://evil.example/filmy/info/1/film.html"}
            )

        client = httpx.AsyncClient(transport=httpx.MockTransport(handle))
        service = FilmDetailService(tmp_path / "cache.json")
        with patch("cinema_agg.film_details.httpx.AsyncClient", return_value=client):
            assert (
                await service.enrich(
                    [
                        screening(
                            "iluzjon",
                            "Film",
                            "https://www.iluzjon.fn.org.pl/filmy/info/1/film.html",
                        )
                    ]
                    * 2
                )
                == {}
            )
        assert len(service.errors) == 1
        assert not service.cache

    asyncio.run(run())
    assert len(calls) == 1
