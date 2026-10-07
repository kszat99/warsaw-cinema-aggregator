import asyncio
import json
from datetime import datetime
from unittest.mock import patch

import httpx

from cinema_agg.film_store import FilmStore
from cinema_agg.models import Screening
from cinema_agg.provider_enrichment import ProviderFilmService
from cinema_agg.provider_films import (
    approved_url,
    discover,
    merge_provider,
    parse_provider,
)


def kinoteka(title="Tony", runtime=106):
    fields = {
        "Oryginalny tytuł": title,
        "Reżyseria": "Matt Johnson",
        "Obsada": "Dominic Sessa, Antonio Banderas",
        "Gatunek": "dramat, komedia",
        "Data premiery": "04.09.2026",
        "Czas trwania filmu": f"{runtime} min",
        "Czas trwania reklam": "15 min",
    }
    return (
        f"<h1>{title}</h1><dl>"
        + "".join(f"<dt>{k}:</dt><dd>{v}</dd>" for k, v in fields.items())
        + "</dl>"
    )


def test_provider_runtime_excludes_ads_and_release_is_not_production_year():
    m = parse_provider(kinoteka(), "https://kinoteka.pl/film/tony/", "kinoteka")
    assert m["runtime_minutes"] == 106
    assert m["provider_release_date"] == "2026-09-04"
    assert m.get("production_year") is None
    assert m["director"] == "Matt Johnson"
    assert "komedia" in m["genres"]


def test_next_movie_extracts_explicit_structured_film_not_trailer_or_other_node():
    movie = {
        "filmId": {"value": "HO00002297"},
        "filmName": {"value": "Odyseja"},
        "duration": {"numberValue": 172},
        "director": {"value": "Christopher Nolan"},
        "posterImage": {"src": "/poster.jpg"},
        "panelImage": {"src": "/still.jpg"},
    }
    m = parse_provider(
        '<script id="__NEXT_DATA__">'
        + json.dumps({"props": {"film": movie}})
        + "</script>",
        "https://www.multikino.pl/filmy/odyseja",
        "multikino",
    )
    assert m["provider_movie_id"] == "HO00002297"
    assert m["poster_url"].endswith("/poster.jpg")
    assert m["runtime_minutes"] == 172


def test_other_provider_never_overwrites_own_fields_or_infers_cut_runtime():
    own = {
        "display_title": "Tony",
        "director": "Matt Johnson",
        "source_url": "https://own.example/film",
    }
    other = {
        **own,
        "source_url": "https://other.example/film",
        "runtime_minutes": 120,
        "genres": "Drama",
    }
    result = merge_provider(own, [other])
    assert result.get("runtime_minutes") is None
    assert result["genres"] == "Drama"
    assert result["field_sources"]["genres"] == other["source_url"]
    wrong = {**other, "director": "Other director", "genres": "Horror"}
    assert merge_provider(own, [other, wrong])["genres"] == "Drama"


def test_discovery_and_redirect_host_allowlist():
    links = discover(
        '<a class="e-movie__heading-link" href="/film/tony/">Tony</a><a class="e-movie__heading-link" href="https://evil.example/film/tony">Tony</a>',
        "kinoteka",
    )
    assert links == {"tony": ["https://kinoteka.pl/film/tony/"]}
    assert (
        approved_url("https://kinoteka.pl.evil.example/film/tony/", "kinoteka") is None
    )
    assert (
        approved_url("https://" + "user:" + "pass@kinoteka.pl/film/tony/", "kinoteka")
        is None
    )


def test_store_survives_reopening_without_network(tmp_path):
    source = parse_provider(kinoteka(), "https://kinoteka.pl/film/tony/", "kinoteka")
    path = tmp_path / "film.sqlite3"
    FilmStore(path).save([source], [{"film_key": "tony", "film_metadata": source}])
    assert FilmStore(path).sources()[source["source_url"]]["runtime_minutes"] == 106


def test_blocked_own_provider_uses_other_cinema_page_and_persists(tmp_path):
    calls = []

    def handle(request):
        calls.append(str(request.url))
        if request.url.host == "www.cinema-city.pl":
            return httpx.Response(403)
        if request.url.host == "www.multikino.pl":
            return httpx.Response(200, text="<urlset></urlset>")
        if request.url.path == "/repertuar/":
            return httpx.Response(
                200, text='<a class="e-movie__heading-link" href="/film/tony/">Tony</a>'
            )
        return httpx.Response(200, text=kinoteka())

    async def run():
        service = ProviderFilmService(tmp_path / "cache.json")
        rows = [
            Screening(
                cinema_id="1074",
                cinema_name="City",
                title_raw="Tony",
                title_norm="tony",
                starts_at=datetime(2026, 10, 7, 20),
                booking_url="https://tickets.cinema-city.pl/order/123",
            )
        ]
        real_client = httpx.AsyncClient
        with patch(
            "cinema_agg.provider_enrichment.httpx.AsyncClient",
            side_effect=lambda **kwargs: real_client(
                transport=httpx.MockTransport(handle)
            ),
        ):
            result = await service.enrich(rows)
        assert result["1074|Tony"]["director"] == "Matt Johnson"
        assert "runtime_minutes" not in result["1074|Tony"]
        assert service.errors[0]["http_status"] == 403
        assert (
            service.store.sources()["https://kinoteka.pl/film/tony/"]["runtime_minutes"]
            == 106
        )

    asyncio.run(run())
    assert len(calls) == 4


def test_sitemap_discovers_only_movie_pages_not_news_or_booking():
    xml = "<urlset><url><loc>https://www.multikino.pl/filmy/rolling-loud-film</loc></url><url><loc>https://www.multikino.pl/newsy/rolling-loud</loc></url><url><loc>https://evil.example/filmy/rolling-loud</loc></url></urlset>"
    assert discover(xml, "multikino") == {
        "rolling loud film": ["https://www.multikino.pl/filmy/rolling-loud-film"]
    }
