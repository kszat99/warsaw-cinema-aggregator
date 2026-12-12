import asyncio
from datetime import date

import httpx
import pytest

from cinema_agg.server.tecza_schedule import TeczaAdapter, parse
from cinema_agg.provider_films import parse_provider, discover
from cinema_agg.posters import film_title


def page(
    day="02.12.2026",
    title="Villeneuve: Maelström",
    poster="data:image/svg+xml;base64,a",
    hall="Miejscówki",
):
    return f'''<h1>Repertuar</h1><h3>środa {day}</h3><ul><li class="repertuar-wiersz">
    <img class="repertuar-wiersz-plakat" src="{poster}">
    <div class="repertuar-wiersz-tytul"><a href="https://kinotecza.pl/film/villeneuve-maelstrom/">{title}</a></div>
    <span class="repertuar-tag">88 min</span><span class="repertuar-tag">NAP</span>
    <span class="repertuar-wiersz-godzina">20:30</span><span class="repertuar-wiersz-sala">Kino Tęcza {hall}</span>
    <a class="repertuar-bilet-btn" href="https://bilety.kinotecza.pl/MSI/Default.aspx?event_id=90&amp;typetran=0">Bilety</a>
    </li></ul>'''


def test_real_date_booking_identity_and_placeholder_handling():
    rows = parse(page(), date(2026, 12, 1))
    assert (
        len(rows) == 1 and rows[0].starts_at.isoformat() == "2026-12-02T20:30:00+01:00"
    )
    assert rows[0].title_raw == "Villeneuve: Maelström" and rows[0].duration_min == 88
    assert rows[0].poster_url is None and rows[0].language == "napisy"
    assert "unnumbered" in parse(page(hall="Nienumerowane"), date(2026, 12, 1))[0].tags
    for bad in [
        page().replace("bilety.kinotecza.pl", "evil.example"),
        page(day="02.01.2027"),
        "<h1>Repertuar</h1>",
    ]:
        with pytest.raises(ValueError):
            parse(bad, date(2026, 12, 1))
    assert parse("<h1>Repertuar</h1>Repertuar wkrótce.", date(2027, 1, 1)) == []


def test_one_request_per_month_and_cached_objects_are_not_mutated(monkeypatch):
    calls = []
    delays = []

    async def wait(seconds):
        delays.append(seconds)

    monkeypatch.setattr("cinema_agg.server.tecza_schedule.asyncio.sleep", wait)

    async def handler(request):
        calls.append(str(request.url))
        return httpx.Response(
            200,
            text=page(
                day="02.12.2026"
                if request.url.params["rep_m"] == "2026-12"
                else "02.01.2027"
            ),
        )

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TeczaAdapter("tecza", "Kino Tęcza", "")
            first = await adapter.fetch_screenings(date(2026, 12, 2), client)
            first[0].title_raw = "Changed copy"
            assert (await adapter.fetch_screenings(date(2026, 12, 2), client))[
                0
            ].title_raw == "Villeneuve: Maelström"
            assert await adapter.fetch_screenings(date(2026, 12, 3), client) == []
            await adapter.fetch_screenings(date(2027, 1, 2), client)

    asyncio.run(run())
    assert len(calls) == 2
    assert delays == [45]


def test_explicit_no_tickets_keeps_screening_without_inventing_booking_or_sold_out():
    import re

    unavailable = re.sub(
        r'<a class="repertuar-bilet-btn".*?</a>',
        '<span class="repertuar-brak-biletow">Brak biletów</span>',
        page(),
    )
    row = parse(unavailable, date(2026, 12, 1))[0]
    assert row.booking_url is None and row.title_raw == "Villeneuve: Maelström"
    assert "sold_out" not in row.tags
    past = unavailable.replace(
        'class="repertuar-wiersz"', 'class="repertuar-wiersz repertuar-wiersz--miniony"'
    ).replace('<span class="repertuar-brak-biletow">Brak biletów</span>', "")
    assert parse(past, date(2026, 12, 1))[0].booking_url is None
    with pytest.raises(ValueError):
        parse(
            unavailable.replace("repertuar-brak-biletow", "unknown"), date(2026, 12, 1)
        )


def test_failed_month_is_bounded_instead_of_repeated_for_every_date():
    calls = []

    async def handler(request):
        calls.append(request)
        return httpx.Response(503)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            adapter = TeczaAdapter("tecza", "Kino Tęcza", "")
            for day in range(2, 8):
                with pytest.raises(httpx.HTTPStatusError):
                    await adapter.fetch_screenings(date(2026, 12, day), client)

    asyncio.run(run())
    assert len(calls) == 2


def test_metadata_parses_credit_line_separately_from_event_promotion():
    html = """<h1>Violetta Villas</h1><span class="repertuar-tag">126 min</span><span class="repertuar-tag">PL</span>
    <span class="repertuar-tag">Biograficzny</span><span class="repertuar-tag">12+</span>
    <div class="repertuar-opis"><p>Po seansie spotkanie z twórcami.</p><p>Violetta Villas reż. Karolina Bielawska, Polska 2026, 126’</p></div>"""
    meta = parse_provider(html, "https://kinotecza.pl/film/violetta-villas/", "tecza")
    assert (
        meta["director"],
        meta["production_year"],
        meta["country"],
        meta["runtime_minutes"],
    ) == ("Karolina Bielawska", 2026, "Polska", 126)
    assert meta["genres"] == "Biograficzny" and "synopsis" not in meta
    retrospective = parse_provider(
        '<h1>Villeneuve: Maelström</h1><span class="repertuar-tag">88 min</span>',
        "https://kinotecza.pl/film/villeneuve-maelstrom/",
        "tecza",
    )
    assert (
        retrospective["display_title"] == "Maelström"
        and retrospective["director_scope"] == "retrospective_label"
    )
    assert retrospective["director"] == "Denis Villeneuve" and not retrospective.get(
        "production_year"
    )
    assert film_title("Hokus: Królestwo magii") == "Hokus: Królestwo magii"
    links = discover(page(), "tecza")
    assert list(links.values()) == [["https://kinotecza.pl/film/villeneuve-maelstrom/"]]


def test_published_order_tickets_link_is_accepted_without_weakening_host_checks():
    body = page().replace("/MSI/Default.aspx", "/MSI/OrderTickets.aspx")
    row = parse(body, date(2026, 12, 1))[0]
    assert (
        row.booking_url
        == "https://bilety.kinotecza.pl/MSI/OrderTickets.aspx?event_id=90&typetran=0"
    )
    for wrong in ("/MSI/Other.aspx", "/MSI/OrderTickets.aspx/extra"):
        with pytest.raises(ValueError):
            parse(body.replace("/MSI/OrderTickets.aspx", wrong), date(2026, 12, 1))
