import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from cinema_agg.server import ticket_prices as prices
from cinema_agg.server.ticket_price_sources import (
    Reader,
    canonical,
    eligibility,
    grosz,
    msi_offers,
    bilety_offers,
    offer,
    fetch,
    rest_offer,
    ujazdowski_offers,
    cinema_city_offers,
    resolve_ticket_amount,
    multikino_offer,
)
from cinema_agg.server.database import database_engine
from cinema_agg.server.repository import screenings_page
from test_public_screenings_api import dataset, NOW, START  # noqa:F401


@pytest.mark.parametrize(
    "name",
    [
        "Normalny",
        "NORMALNY26",
        "Normalny tydzień",
        "Film Dnia.",
        "Bilet Kinowy",
        "Tania Środa",
        "bilet do kina normalny 20 zł",
    ],
)
def test_adult_tariffs(name):
    assert eligibility(name) == "adult"


@pytest.mark.parametrize(
    "name",
    [
        "Normalny z Kartą Widza",
        "Bilet ulgowy",
        "Senior",
        "Karta Lunatyka",
        "Studencki",
        "Rodzinny",
        "Rodzinny Normalny",
        "Grupowy",
        "Tajemnicza promocja",
        "Dzieci",
        "Voucher",
        "bilet do kina z kartą widza kupioną w 2025 r 12 zł",
    ],
)
def test_restricted_and_unrecognised_not_adult(name):
    assert eligibility(name) != "adult"


@pytest.mark.parametrize("value", [True, -1, "NaN", "Infinity", "19.501", None, 0])
def test_bad_money(value):
    with pytest.raises(ValueError):
        grosz(value)


@pytest.mark.parametrize(
    "name,total,base,fee",
    [("NORMALNY 30", 3140, 3000, 140), ("NORMALNY26", 2685, 2600, 85)],
)
def test_wisla_uses_verified_nominal_label_and_actual_fee_difference(
    name, total, base, fee
):
    q = resolve_ticket_amount("wisla", offer(name, total))
    assert q["ticket_grosz"] == base and q["online_fee_grosz"] == fee
    assert q["total_grosz"] == total
    assert (
        resolve_ticket_amount("atlantic", offer(name, total))["online_fee_grosz"]
        is None
    )
    assert (
        resolve_ticket_amount("wisla", offer("NORMALNY 40", total))["ticket_grosz"]
        is None
    )


def test_luna_reviewed_price_point_is_not_a_global_commission_rule():
    q = resolve_ticket_amount("luna", offer("NORMALNY", 2700))
    assert q["ticket_grosz"] == 2500 and q["online_fee_grosz"] == 200 and q["estimated"]
    assert (
        resolve_ticket_amount("luna", offer("NORMALNY", 1950))["ticket_grosz"] is None
    )
    assert (
        resolve_ticket_amount("elektronik", offer("NORMALNY", 2700))["ticket_grosz"]
        is None
    )
    known = offer("Normalny", 2700, ticket=2600, total=2700, online_fee=100)
    assert resolve_ticket_amount("luna", known) == known
    result = prices.view(
        dict(
            starts_at_ms=START,
            checked_at_ms=NOW,
            outcome="success",
            offers_json=json.dumps([q]),
        ),
        NOW + 1,
    )
    assert result.reason == "inferred_from_verified_luna_price_point"


@pytest.mark.parametrize(
    "cinema", ["atlantic", "tecza", "amondo", "muranow", "iluzjon", "kultura"]
)
def test_known_nominal_tariff_can_display_when_online_fee_is_unknown(cinema):
    q = resolve_ticket_amount(cinema, offer("Normalny", 2800))
    assert q["ticket_grosz"] == 2800 and q["online_fee_grosz"] is None
    result = prices.view(
        dict(
            starts_at_ms=START,
            checked_at_ms=NOW,
            outcome="success",
            offers_json=json.dumps([q]),
        ),
        NOW + 1,
    )
    assert result.amount_grosz == 2800 and result.kind == "normal"


def test_kultura_checkout_confirmation_applies_only_to_reviewed_price_category():
    q = resolve_ticket_amount("kultura", offer("Normalny tydzień", 2200))
    assert (
        q["ticket_grosz"] == 2200
        and q["online_fee_grosz"] == 0
        and q["total_grosz"] == 2200
    )
    assert (
        resolve_ticket_amount("kultura", offer("Normalny tydzień", 2500))[
            "online_fee_grosz"
        ]
        is None
    )


@pytest.mark.parametrize("fee", [300, 250, 0])
def test_multikino_uses_returned_fee_not_one_constant(fee):
    q = multikino_offer(
        dict(
            name="bilet strefa Lux Super Promo", priceInCents=2190, feePriceInCents=fee
        )
    )
    assert (
        q["ticket_grosz"] == 2190 - fee
        and q["online_fee_grosz"] == fee
        and q["total_grosz"] == 2190
    )
    with pytest.raises(ValueError):
        multikino_offer(
            dict(name="bilet strefa Lux", priceInCents=2190, feePriceInCents=2190)
        )


def test_msi_uses_actual_price_not_number_in_label_and_validates_screening():
    html = '<p>12 października 2026,16:00</p><span class="legend-ticket-price"><span>NORMALNY26</span><span class="bold">26,85 PLN</span></span><span class="legend-ticket-price"><span>Senior</span><span class="bold">15,00 PLN</span></span>'
    result = msi_offers(html, START)
    assert len(result) == 1 and result[0]["base_grosz"] == 2685
    assert result[0]["ticket_grosz"] is None
    with pytest.raises(ValueError):
        msi_offers(html, START + 60000)


def test_numbered_prices_exclude_sold_cheap_seats_and_concessions():
    def seat(status, price):
        return dict(
            object_type="seat",
            object_active="1",
            object_status=status,
            object_price_variants=[
                dict(
                    ocw_wariant_nazwa="Normalny",
                    ocw_cena=price,
                    ocw_cena_bez_prowizji=price - 100,
                ),
                dict(
                    ocw_wariant_nazwa="Ulgowy", ocw_cena=500, ocw_cena_bez_prowizji=400
                ),
            ],
        )

    html = (
        "<p>12.10.2026,16:00</p><script>seats="
        + json.dumps([seat("1", 1000), seat("0", 2200)], separators=(",", ":"))
        + ";</script>"
    )
    result = bilety_offers(html, START, "1")
    assert (
        len(result) == 1 and result[0]["total_grosz"] == 2200 and result[0]["complete"]
    )
    assert result[0]["ticket_grosz"] == 2100 and result[0]["online_fee_grosz"] == 100
    assert not bilety_offers(html.replace("Ulgowy", "Nieznana oferta"), START, "1")[0][
        "complete"
    ]
    with pytest.raises(ValueError):
        bilety_offers(
            html.replace(
                '"ocw_cena_bez_prowizji":2100', '"ocw_cena_bez_prowizji":null'
            ),
            START,
            "1",
        )


def test_price_view_never_calls_unknown_fees_cheapest_and_expires_availability():
    row = dict(
        starts_at_ms=START,
        checked_at_ms=NOW,
        outcome="success",
        offers_json=json.dumps(
            [offer("Normalny", 2100, available=True, complete=True)]
        ),
    )
    assert prices.view(row, NOW + 1).kind == "unknown"
    row["offers_json"] = json.dumps(
        [
            offer(
                "Normalny",
                2100,
                total=2200,
                ticket=2100,
                online_fee=100,
                available=True,
                complete=True,
            )
        ]
    )
    assert prices.view(row, NOW + 1).kind == "from"
    assert prices.view(row, NOW + 16 * prices.MINUTE).kind == "unknown"
    assert prices.view(row, NOW + 7 * 3600000).kind == "unknown"
    row["outcome"] = "network_error"
    assert prices.view(row, NOW + 1).kind == "normal"


def test_unapproved_hosts_and_cross_venue_redirects_are_never_requested():
    calls = []

    def handler(r):
        calls.append(str(r.url))
        return httpx.Response(
            302, headers={"Location": "https://example.invalid/other"}
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError):
            Reader(client, {"kinomuranow.pl"}).read(
                "https://kinomuranow.pl/tickets/1/buy"
            )
    assert len(calls) == 1
    with pytest.raises(ValueError):
        canonical(
            "0040",
            "https://www.multikino.pl/rezerwacja-biletow/podsumowanie/0013/HO00003001/1",
        )


def test_queue_survives_snapshots_paces_shared_provider_and_keeps_good_quote(dataset):
    path, reader, snapshot, rows = dataset
    engine = database_engine(path, readonly=False)
    assert prices.plan(engine, NOW) == 3
    jobs = prices.claim(engine, NOW)
    assert len(jobs) == 3 and prices.claim(engine, NOW + 1) == []
    job = next(j for j in jobs if j["cinema_id"] == "kinoteka")
    prices.finish(
        engine,
        job,
        dict(
            outcome="success",
            reason="ok",
            offers=[offer("Normalny", 2600, total=2750, ticket=2600, online_fee=150)],
        ),
        NOW + 2,
    )
    prices.finish(
        engine, job, dict(outcome="network_error", reason="network_error"), NOW + 3
    )
    page = screenings_page(reader, limit=20, offset=0, now=NOW + 4)
    row = next(r for r in page.screenings if r.cinema_id == "kinoteka")
    assert row.ticket_price.amount_grosz == 2600 and row.ticket_price.kind == "normal"
    assert row.ticket_price.online_fee_grosz == 150
    assert (
        next(r for r in page.screenings if r.cinema_id == "muranow").ticket_price.kind
        == "unknown"
    )
    assert prices.plan(engine, NOW + 5) == 0
    assert prices.claim(engine, START + 1) == []
    engine.dispose()


def test_rest_price_get_does_not_create_order_or_hold_seat_and_checks_identity():
    venue = "9ef78349-db9c-4dfc-85aa-96d030082c0d"
    event = "45951bf6-db5e-45f9-8164-e5a7bb45427b"
    url = f"https://bilety.kinoteka.pl/#/screen?screeningId={event}&cinemaId={venue}"
    requests = []

    def handler(r):
        requests.append((r.method, r.url.path))
        if r.url.path.endswith("/tickets"):
            return httpx.Response(
                200,
                json=[
                    dict(
                        name="Film Dnia.",
                        price=15,
                        priceWithMandatoryExtraFees=16.5,
                        extraFees=[
                            dict(name="Opłata internetowa", price=1.5, isOptional=False)
                        ],
                    ),
                    dict(name="Senior.", price=10, priceWithMandatoryExtraFees=11.5),
                ],
            )
        if r.url.path.endswith("/screen"):
            return httpx.Response(
                200, json=[dict(id="hall", seats=[dict(kind=0, id="seat")])]
            )
        return httpx.Response(
            200,
            json=dict(
                id=event,
                cinemaId=venue,
                screeningTimeFrom=datetime.fromtimestamp(
                    START / 1000, ZoneInfo("UTC")
                ).isoformat(),
                screenId="hall",
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(
            dict(cinema_id="kinoteka", booking_url=url, starts_at_ms=START), client
        )
        assert len(result) == 1 and result[0]["ticket_grosz"] == 1500
        assert result[0]["online_fee_grosz"] == 150
        with pytest.raises(ValueError):
            fetch(
                dict(cinema_id="kinoteka", booking_url=url, starts_at_ms=START + 60000),
                client,
            )
    assert all(method == "GET" for method, _ in requests) and not any(
        "order" in p for _, p in requests
    )


def test_multikino_ignores_sold_cheap_zone_sofas_packages_and_card_tariffs():
    venue, event = "0040", "117379"

    def seat(zone, status, sofa=0):
        return dict(
            areaCategoryCode=zone,
            areaNumber=1,
            rowIndex=0,
            columnIndex=len(zone),
            seatStatus=status,
            sofaSeatCount=sofa,
            seatsInGroup=["sofa1", "sofa2"] if sofa else [],
        )

    def ticket(zone, amount):
        return dict(
            name="bilet strefa Lux Super Promo",
            areaCategoryCode=zone,
            priceInCents=amount,
            isApplicable=True,
            isPackage=False,
            cardNumber=None,
        )

    tariffs = [
        ticket("sold", 1000),
        ticket("available", 2000),
        ticket("sofa", 500),
        {**ticket("available", 100), "cardNumber": "required"},
        {**ticket("available", 200), "isPackage": True},
    ]
    requests = []

    def handler(r):
        requests.append((r.method, r.url.path))
        if r.url.path.endswith("/auth/token"):
            return httpx.Response(200, json={})
        if "/showings/" in r.url.path:
            return httpx.Response(
                200,
                json={
                    "result": dict(
                        id=int(event),
                        venueCode=venue,
                        showTimeWithTimeZone=datetime.fromtimestamp(
                            START / 1000, ZoneInfo("UTC")
                        ).isoformat(),
                    )
                },
            )
        if r.url.path.endswith("/tickets"):
            return httpx.Response(
                200,
                json={
                    "result": [
                        dict(
                            type="Default",
                            isDefaultTicketGroup=True,
                            isApplicable=True,
                            tickets=tariffs,
                        )
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "result": dict(
                    seatRows=[
                        dict(
                            columns=[
                                seat("sold", 1),
                                seat("available", 0),
                                seat("sofa", 0, 2),
                            ]
                        )
                    ]
                )
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(
            dict(
                cinema_id=venue,
                booking_url=f"https://www.multikino.pl/rezerwacja-biletow/podsumowanie/{venue}/HO00003001/{event}",
                starts_at_ms=START,
            ),
            client,
        )
    assert len(result) == 1 and result[0]["base_grosz"] == 2000
    assert result[0]["ticket_grosz"] is None
    assert all(
        method == "GET" or path.endswith("/auth/token") for method, path in requests
    )


def test_explicit_closed_online_sales_are_not_a_parser_error():
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(
                200, text="Sprzedaż internetowa zakończona, zapraszamy do kasy kina."
            )
        )
    ) as client:
        from cinema_agg.server.ticket_price_sources import PriceAvailabilityError

        with pytest.raises(PriceAvailabilityError) as error:
            fetch(
                dict(
                    cinema_id="muranow",
                    booking_url="https://kinomuranow.pl/tickets/29881/buy",
                    starts_at_ms=START,
                ),
                client,
            )
        assert error.value.outcome == "sales_unavailable"
    assert (
        msi_offers("Sprzedaż biletów dla wybranego wydarzenia jest niedostępna", START)
        == []
    )
    assert bilety_offers("Sprzedaż internetowa zakończona", START, "1") == []


def test_ticket_amount_excludes_only_online_fee_not_hall_supplements():
    quote = rest_offer(
        dict(
            name="Bilet Kinowy",
            price=34.9,
            priceWithMandatoryExtraFees=46.4,
            extraFees=[
                dict(name="Dopłata internetowa", price=1.5, isOptional=False),
                dict(name="Dream", price=10, isOptional=False),
                dict(name="Okulary", price=4, isOptional=True),
            ],
        )
    )
    assert quote["ticket_grosz"] == 4490 and quote["online_fee_grosz"] == 150
    row = dict(
        starts_at_ms=START,
        checked_at_ms=NOW,
        outcome="success",
        offers_json=json.dumps([quote]),
    )
    result = prices.view(row, NOW + 1)
    assert result.amount_grosz == 4490 and result.online_total_grosz == 4640
    assert not result.fees_included


def test_missing_or_unreconciled_fee_breakdown_never_becomes_box_office_price():
    quote = rest_offer(
        dict(name="Normalny", price=26, priceWithMandatoryExtraFees=27.5)
    )
    assert quote["ticket_grosz"] is None
    with pytest.raises(ValueError):
        rest_offer(
            dict(
                name="Normalny",
                price=26,
                priceWithMandatoryExtraFees=27.5,
                extraFees=[],
            )
        )
    with pytest.raises(ValueError):
        offer("Normalny", 2600, total=2750, ticket=2600, online_fee=200)


def test_cheapest_ticket_compares_base_prices_not_online_totals():
    quotes = [
        offer("Normalny", 2000, ticket=2000, total=2300, online_fee=300),
        offer("Film Dnia", 2100, ticket=2100, total=2200, online_fee=100),
    ]
    result = prices.view(
        dict(
            starts_at_ms=START,
            checked_at_ms=NOW,
            outcome="success",
            offers_json=json.dumps(quotes),
        ),
        NOW + 1,
    )
    assert result.amount_grosz == 2000 and result.online_fee_grosz == 300


def test_ujazdowski_normal_ticket_excludes_card_fares_and_checks_unit_price():
    def row(name, price):
        return f'<tr class="ticket-table-row"><td>{name}</td><td>{price},00 zł</td><td><select class="selectTicket"><option value="1${price},00${price},00">1</option></select></td></tr>'

    html = (
        "<p>12 października 2026 16:00</p><table>"
        + row("bilet do kina normalny 20 zł", 20)
        + row("bilet do kina ulgowy 18", 18)
        + row("bilet do kina z karta widza wt-pt", 14)
        + "</table>"
    )
    result = ujazdowski_offers(html, START)
    assert len(result) == 1 and result[0]["ticket_grosz"] == 2000
    assert result[0]["online_fee_grosz"] is None
    with pytest.raises(ValueError):
        ujazdowski_offers(html, START + 60000)
    with pytest.raises(ValueError):
        ujazdowski_offers(html.replace("1$20,00$20,00", "1$19,00$19,00"), START)


def test_ujazdowski_posts_only_initial_framework_state_and_checks_booking_identity():
    url = "https://bilety.u-jazdowski.pl/MSI/Default.aspx?event_id=1&typetran=0&returnlink=%7e%2fmvc%2fpl%3fsort%3dFlow%26date%3d2026-12"
    calls = []

    def handler(r):
        calls.append(r)
        if r.method == "POST":
            assert r.headers["Origin"] == "https://bilety.u-jazdowski.pl"
            assert b"ticket156" not in r.content and b"__VIEWSTATE" in r.content
            return httpx.Response(
                302,
                headers={"Location": "/MSI/OrderTickets.aspx?event_id=2&typetran=0"},
            )
        if r.url.path.endswith("OrderTickets.aspx"):
            return httpx.Response(200, text="Not the requested screening")
        return httpx.Response(
            200,
            text='<body onload="Run();"><input type="hidden" name="__VIEWSTATE" value="framework"><input type="hidden" name="ticket156" value="10"></body>',
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError, match="identity mismatch"):
            fetch(
                dict(cinema_id="ujazdowski", booking_url=url, starts_at_ms=START),
                client,
            )
    assert len(calls) == 3
    with pytest.raises(ValueError):
        canonical(
            "ujazdowski", url.replace("%7e%2fmvc%2fpl", "https%3A%2F%2Fexample.com")
        )


@pytest.mark.parametrize(
    "low,high,ticket",
    [
        (34.1, 38.1, 3590),
        (32.1, 37.1, 3490),
        (43.1, 47.1, 4490),
        (23.1, 23.1, 2090),
        (49.1, 53.1, 5090),
    ],
)
def test_city_range_inference_tracks_actual_wednesday_and_format_prices(
    low, high, ticket
):
    presentation = dict(
        showPrice=True,
        priceLevels=[
            dict(ticketGroupId=1, name="Miejsca dostępne", minPrice=low, maxPrice=high)
        ],
    )
    quotes = cinema_city_offers(presentation)
    assert len(quotes) == 1 and quotes[0]["ticket_grosz"] == ticket
    result = prices.view(
        dict(
            starts_at_ms=START,
            checked_at_ms=NOW,
            outcome="success",
            offers_json=json.dumps(quotes),
        ),
        NOW + 1,
    )
    assert result.kind == "estimated" and result.amount_grosz == ticket
    assert result.online_fee_grosz == 220 and not result.fees_included
    assert result.reason == "inferred_adult_from_screening_range"
    presentation["priceLevels"] *= 2
    assert cinema_city_offers(presentation) == []


def test_city_price_fetch_validates_venue_time_and_only_reads_presentation():
    url = "https://tickets.cinema-city.pl/api/order/12345?lang=pl"
    presentation = dict(
        id=12345,
        locationId=1074,
        dateTime=datetime.fromtimestamp(
            START / 1000, ZoneInfo("Europe/Warsaw")
        ).strftime("%Y-%m-%d %H:%M:%S"),
        showPrice=True,
        priceLevels=[
            dict(ticketGroupId=1, name="Miejsca dostępne", minPrice=34.1, maxPrice=38.1)
        ],
    )
    calls = []

    def handler(r):
        calls.append(r)
        assert r.method == "GET" and r.url.path == "/api/presentations/12345"
        return httpx.Response(200, json={"presentation": presentation})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        row = dict(cinema_id="1074", booking_url=url, starts_at_ms=START)
        assert fetch(row, client)[0]["ticket_grosz"] == 3590
        presentation["locationId"] = 1061
        with pytest.raises(ValueError, match="venue mismatch"):
            fetch(row, client)
        presentation["locationId"] = 1074
        with pytest.raises(ValueError, match="time mismatch"):
            fetch({**row, "starts_at_ms": START + 60000}, client)
    assert len(calls) == 3


def test_general_admission_uses_read_only_ga_tariffs():
    venue = "9ef78349-db9c-4dfc-85aa-96d030082c0d"
    event = "45951bf6-db5e-45f9-8164-e5a7bb45427b"
    calls = []

    def handler(request):
        calls.append(request.url.path)
        assert request.method == "GET"
        if request.url.path.endswith("/ga/tickets"):
            return httpx.Response(
                200,
                json=[
                    dict(
                        name="WATCH DOCS normalny 22",
                        price=22,
                        priceWithMandatoryExtraFees=23.5,
                        extraFees=[
                            dict(name="Opłata internetowa", price=1.5, isOptional=False)
                        ],
                    )
                ],
            )
        assert request.url.path.endswith("/screening/" + event)
        return httpx.Response(
            200,
            json=dict(
                id=event,
                cinemaId=venue,
                generalAdmission=True,
                screeningTimeFrom=datetime.fromtimestamp(
                    START / 1000, ZoneInfo("UTC")
                ).isoformat(),
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(
            dict(
                cinema_id="kinoteka",
                booking_url=f"https://bilety.kinoteka.pl/#/screen?screeningId={event}&cinemaId={venue}",
                starts_at_ms=START,
            ),
            client,
        )
    assert len(calls) == 2
    assert result[0]["ticket_grosz"] == 2200 and result[0]["online_fee_grosz"] == 150
    assert eligibility("WATCH DOCS ulgowy 16") != "adult"


def test_explicit_free_ticket_is_valid_but_missing_price_is_not():
    with pytest.raises(ValueError):
        offer("Normalny", 0)
    quote = rest_offer(dict(name="Normalny", price=0, priceWithMandatoryExtraFees=0))
    assert quote["ticket_grosz"] == 0
    assert (
        prices.view(
            dict(
                starts_at_ms=START,
                checked_at_ms=NOW,
                outcome="success",
                offers_json=json.dumps([quote]),
            ),
            NOW + 1,
        ).amount_grosz
        == 0
    )
    with pytest.raises(ValueError):
        rest_offer(dict(name="Normalny", price=None, priceWithMandatoryExtraFees=0))


def test_iluzjon_broken_film_page_uses_published_exact_booking_link():
    stamp = datetime.fromtimestamp(START / 1000, ZoneInfo("Europe/Warsaw")).strftime(
        "%Y-%m-%d-%H-%M"
    )
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.host == "www.iluzjon.fn.org.pl":
            return httpx.Response(500)
        if request.url.path == "/":
            return httpx.Response(
                200,
                text=f'<a href="/index.php/kup-bilet/kandydaci-smierci-{stamp}">Buy</a><a href="/index.php/kup-bilet/other-{stamp}">Wrong film</a>',
            )
        assert request.url.path == "/index.php/kup-bilet/kandydaci-smierci-" + stamp
        return httpx.Response(200, text="Bilet normalny Cena jednostkowa: 25,00")

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = fetch(
            dict(
                cinema_id="iluzjon",
                booking_url="https://www.iluzjon.fn.org.pl/filmy/info/7766/kandydaci-smierci.html?rep=843",
                starts_at_ms=START,
            ),
            client,
        )
    assert len(calls) == 3 and result[0]["base_grosz"] == 2500


def test_repeated_single_event_errors_do_not_pause_chain(dataset):
    from sqlalchemy import text

    path, _, _, _ = dataset
    engine = database_engine(path, readonly=False)
    prices.plan(engine, NOW)
    job = next(j for j in prices.claim(engine, NOW) if j["provider"] == "kinoteka")
    for i in range(5):
        prices.finish(
            engine,
            {**job, "failures": i},
            dict(outcome="upstream_error", reason="http_500"),
            NOW + i,
        )
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM ticket_price_providers WHERE provider='kinoteka'"
                )
            ).scalar_one()
            == 0
        )
    engine.dispose()


def test_chain_circuit_requires_distinct_recent_failures_and_respects_success(dataset):
    from sqlalchemy import text

    path, _, _, _ = dataset
    engine = database_engine(path, readonly=False)
    prices.plan(engine, NOW)
    job = next(j for j in prices.claim(engine, NOW) if j["provider"] == "kinoteka")
    with engine.begin() as db:
        for number in (1, 2):
            db.execute(
                text(
                    "INSERT INTO ticket_prices (id,cinema_id,booking_url,starts_at_ms,title,provider,next_attempt_ms,last_attempt_ms,outcome,reason,failures,active) VALUES (:id,:cinema_id,:url,:starts_at_ms,:title,:provider,0,:now,'upstream_error','http_500',1,1)"
                ),
                {
                    **job,
                    "id": job["id"] + str(number),
                    "url": job["booking_url"] + str(number),
                    "now": NOW,
                },
            )
    prices.finish(
        engine, job, dict(outcome="upstream_error", reason="http_500"), NOW + 1
    )
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM ticket_price_providers WHERE provider='kinoteka'"
                )
            ).scalar_one()
            > NOW
        )
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE ticket_price_providers SET cooldown_until_ms=0 WHERE provider='kinoteka'"
            )
        )
        db.execute(
            text("UPDATE ticket_prices SET outcome='success' WHERE id=:id"),
            {"id": job["id"] + "1"},
        )
    prices.finish(
        engine, job, dict(outcome="upstream_error", reason="http_500"), NOW + 2
    )
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM ticket_price_providers WHERE provider='kinoteka'"
                )
            ).scalar_one()
            == 0
        )
    prices.finish(engine, job, dict(outcome="blocked", reason="http_429"), NOW + 3)
    with engine.connect() as db:
        assert (
            db.execute(
                text(
                    "SELECT cooldown_until_ms FROM ticket_price_providers WHERE provider='kinoteka'"
                )
            ).scalar_one()
            >= NOW + prices.DAY
        )
    engine.dispose()


def test_soon_cached_refresh_precedes_unchecked_later_screening(dataset):
    from sqlalchemy import text

    path, _, _, _ = dataset
    engine = database_engine(path, readonly=False)
    prices.plan(engine, NOW)
    with engine.begin() as db:
        row = dict(
            db.execute(text("SELECT * FROM ticket_prices WHERE provider='kinoteka'"))
            .mappings()
            .one()
        )
        db.execute(
            text(
                "UPDATE ticket_prices SET checked_at_ms=:now, starts_at_ms=:soon WHERE id=:id"
            ),
            {"id": row["id"], "now": NOW - 1000, "soon": NOW + 3600000},
        )
        db.execute(
            text(
                "INSERT INTO ticket_prices (id,cinema_id,booking_url,starts_at_ms,title,provider,next_attempt_ms,failures,active) VALUES (:id,:cinema_id,:url,:starts_at_ms,:title,:provider,0,0,1)"
            ),
            {
                **row,
                "id": row["id"] + "later",
                "url": row["booking_url"] + "later",
                "starts_at_ms": NOW + 2 * 3600000,
            },
        )
    assert (
        next(j for j in prices.claim(engine, NOW) if j["provider"] == "kinoteka")["id"]
        == row["id"]
    )
    engine.dispose()


def test_bilety24_explicit_free_seat_variant():
    seat = dict(
        object_type="seat",
        object_active="1",
        object_status="0",
        object_price_variants=[
            dict(ocw_wariant_nazwa="Normalny", ocw_cena=0, ocw_cena_bez_prowizji=0)
        ],
    )
    html = "<p>12.10.2026,16:00</p><script>seats=" + json.dumps([seat]) + ";</script>"
    quotes = bilety_offers(html, START, "1")
    assert (
        len(quotes) == 1
        and quotes[0]["ticket_grosz"] == 0
        and quotes[0]["online_fee_grosz"] == 0
    )


def test_price_refresh_precedes_changing_freshness_boundary():
    checked = NOW
    start = checked + 4 * prices.DAY
    assert prices.fresh_until("cinema_city", start, checked) == checked + 2 * prices.DAY
    assert (
        prices.refresh_at("cinema_city", start, checked)
        == checked + 2 * prices.DAY - 60 * prices.MINUTE
    )
    assert (
        prices.fresh_until("multikino", checked + prices.DAY, checked)
        == checked + prices.DAY
    )
    assert (
        prices.refresh_at("helios", start, checked) == checked + 5 * 60 * prices.MINUTE
    )


def test_old_quotes_are_rescheduled_but_leases_and_failure_backoff_are_protected(
    dataset,
):
    from sqlalchemy import text

    path, _, _, _ = dataset
    engine = database_engine(path, readonly=False)
    prices.plan(engine, NOW)
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE ticket_prices SET checked_at_ms=:checked,starts_at_ms=:start,next_attempt_ms=:later,outcome='success' WHERE provider='kinoteka'"
            ),
            {
                "checked": NOW - 2 * prices.DAY,
                "start": NOW + prices.DAY,
                "later": NOW + prices.DAY,
            },
        )
    assert prices.reconcile_refreshes(engine, NOW) == 1
    job = next(j for j in prices.claim(engine, NOW) if j["provider"] == "kinoteka")
    assert prices.reconcile_refreshes(engine, NOW + 1) == 0
    assert not any(
        j["provider"] == "kinoteka"
        for j in prices.claim(engine, NOW + prices.MINUTE + 1)
    )
    prices.finish(
        engine,
        job,
        dict(outcome="timeout", reason="provider_timeout"),
        NOW + prices.MINUTE + 2,
    )
    assert prices.reconcile_refreshes(engine, NOW + prices.MINUTE + 3) == 0
    engine.dispose()


def test_stale_price_coverage_triggers_health_even_with_fresh_worker(dataset):
    from sqlalchemy import text

    path, _, _, _ = dataset
    (path.parent / "ticket-prices-enabled").touch()
    engine = database_engine(path, readonly=False)
    prices.plan(engine, NOW)
    quotes = json.dumps(
        [offer("Normalny", 2200, total=2200, ticket=2200, online_fee=0)]
    )
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE ticket_prices SET outcome='success',checked_at_ms=:checked,offers_json=:offers,starts_at_ms=:start"
            ),
            {
                "checked": NOW - 2 * prices.DAY,
                "start": NOW + prices.DAY - 1,
                "offers": quotes,
            },
        )
        db.execute(
            text("UPDATE ticket_price_worker SET heartbeat_ms=:now"), {"now": NOW}
        )
    result = prices.health(path, NOW)
    assert result["status"] == "attention" and result["freshness_attention"]
    assert result["next24h"]["stale_over_30m"] == 3
    assert len(result["stale_quotes"]) == 3
    assert all(row["checked_at_ms"] == NOW - 2 * prices.DAY for row in result["stale_quotes"])
    assert "booking_url" not in result["stale_quotes"][0]
    engine.dispose()


def test_explicit_muranow_unavailability_and_absent_amondo_are_not_parser_failures():
    from cinema_agg.server.ticket_price_sources import PriceAvailabilityError

    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(200, text="<main>Brak miejsc</main>")
        )
    ) as client:
        with pytest.raises(PriceAvailabilityError) as error:
            fetch(
                dict(
                    cinema_id="muranow",
                    booking_url="https://kinomuranow.pl/tickets/29943/buy",
                    starts_at_ms=START,
                ),
                client,
            )
        assert error.value.outcome == "sales_unavailable"
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=[]))
    ) as client:
        with pytest.raises(PriceAvailabilityError) as error:
            fetch(
                dict(
                    cinema_id="amondo",
                    booking_url="https://biletomat.pl/embeddables/repertoire?organizerId=1772&showId=31169",
                    starts_at_ms=START,
                ),
                client,
            )
        assert error.value.outcome == "listing_absent"
