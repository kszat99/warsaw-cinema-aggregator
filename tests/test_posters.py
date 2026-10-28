import asyncio
import json
from datetime import datetime
from unittest.mock import patch

import httpx

from cinema_agg.models import Screening
from cinema_agg.posters import PosterService, choose_match, enrich_posters, write_review


def test_unique_exact_title_is_accepted_with_or_without_year(tmp_path):
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"results": [{"id": 1, "title": "Kura", "poster_path": "/a.jpg", "release_date": "2026-01-01"}]}))
    client = httpx.AsyncClient(transport=transport)

    async def check():
        with patch("cinema_agg.posters.httpx.AsyncClient", return_value=client):
            result = await PosterService("dummy", tmp_path / "one.json").resolve("Kura")
        assert result["url"] == "https://image.tmdb.org/t/p/w342/a.jpg"
        assert result["tmdb_id"] == 1
        assert result['candidates'][0]['release_date'] == '2026-01-01'
        assert result['candidates'][0]['tmdb_url'] == 'https://www.themoviedb.org/movie/1'
        write_review([{'title': 'Kura', 'cinema': 'one', 'cinema_id': 'one', **result}], tmp_path/'review')
        page = (tmp_path/'review'/'index.html').read_text(encoding='utf-8')
        assert 'data-missing="false"' in page
        second = httpx.AsyncClient(transport=transport)
        with patch("cinema_agg.posters.httpx.AsyncClient", return_value=second):
            result = await PosterService("dummy", tmp_path / "two.json").resolve("Kura (2026)")
        assert result["url"] == "https://image.tmdb.org/t/p/w342/a.jpg"

    asyncio.run(check())


def test_matching_rejects_partial_titles_and_ambiguous_remakes():
    old = {"id": 1, "title": "Obcy musi fruwać", "poster_path": "/a.jpg", "release_date": "1993-01-01"}
    assert choose_match([old], ["Obcy"]) is None
    first = {**old, "title": "Obcy"}
    second = {**first, "id": 2, "release_date": "2026-01-01"}
    assert choose_match([first, second], ["Obcy"]) is None
    assert choose_match([first, second], ["Obcy"], "2026") == second


def test_legacy_cache_is_not_trusted(tmp_path):
    path = tmp_path / "cache.json"
    path.write_text(json.dumps({"kura": "https://wrong.example/a.jpg"}))
    assert PosterService("", path).cache == {}


def test_provider_poster_is_shared_and_review_has_one_escaped_card(tmp_path):
    def row(cinema, image):
        return Screening(cinema_id=cinema, cinema_name=cinema, title_raw="<Kura>", title_norm="kura", starts_at=datetime(2026, 10, 6, 12), poster_url=image)
    rows = [row("one", "https://one.example/a.jpg"), row("two", "https://two.example/b.jpg"), row("three", None)]
    decisions = asyncio.run(enrich_posters(rows, PosterService("", tmp_path / "cache.json")))
    assert rows[0].poster_url == "https://one.example/a.jpg"
    assert rows[1].poster_url == rows[0].poster_url
    assert rows[2].poster_url == rows[0].poster_url
    assert len(decisions) == 1
    assert len(decisions[0]['alternatives']) == 2
    assert decisions[0]['cinemas'] == ['one', 'three', 'two']
    write_review(decisions, tmp_path)
    page = (tmp_path / "index.html").read_text()
    assert "&lt;Kura&gt;" in page
    assert "<Kura>" not in page
    assert page.count('<article ') == 1


def test_language_and_hall_labels_share_but_conflicting_years_do_not(tmp_path):
    def row(title, image=None):
        return Screening(cinema_id='one', cinema_name='one', title_raw=title, title_norm=title.lower(), starts_at=datetime(2026, 10, 6, 12), poster_url=image)
    rows = [row('Obcy (1979)', 'https://old.example/a.jpg'), row('Obcy (2026)', 'https://new.example/a.jpg'), row('Obcy musi fruwać'), row('Kura - napisy', 'https://cinema.example/kura.jpg'), row('Kura (Mała Sala)')]
    decisions = asyncio.run(enrich_posters(rows, PosterService('', tmp_path/'cache.json')))
    assert len(decisions) == 4
    assert rows[0].poster_url != rows[1].poster_url
    assert rows[2].poster_url is None
    assert rows[3].poster_url == rows[4].poster_url


def test_reviewed_ukrainian_alias_shares_provider_poster(tmp_path):
    rows = [Screening(cinema_id='57', cinema_name='Helios', title_raw='Veriti - UA', title_norm='veriti', starts_at=datetime(2026, 10, 7, 20)), Screening(cinema_id='1074', cinema_name='City', title_raw='Verity. Coraz większy mrok', title_norm='verity', starts_at=datetime(2026, 10, 7, 21), poster_url='https://cinema.example/verity.jpg')]
    groups = asyncio.run(enrich_posters(rows, PosterService('', tmp_path/'cache.json')))
    assert len(groups) == 1
    assert rows[0].poster_url == rows[1].poster_url


def test_kultura_known_hall_suffixes_share_one_enrichment_identity(tmp_path):
    rows = [
        Screening(cinema_id=cinema, cinema_name=cinema, title_raw=title,
                  title_norm=title.lower(), starts_at=datetime(2026, 11, 1, 18),
                  poster_url='https://cinema.example/hope.jpg' if cinema == 'kinoteka' else None)
        for cinema, title in [
            ('kinoteka', 'Witajcie w Hope'),
            ('kultura', 'Witajcie w Hope (Rejs)'),
            ('kultura', 'Witajcie w Hope (Kultura)'),
        ]
    ]
    groups = asyncio.run(enrich_posters(rows, PosterService('', tmp_path/'cache.json')))
    assert len(groups) == 1
    assert groups[0]['title'] == 'Witajcie w Hope'
    assert all(s.poster_url == 'https://cinema.example/hope.jpg' for s in rows)
    assert rows[1].title_raw == 'Witajcie w Hope (Rejs)'
