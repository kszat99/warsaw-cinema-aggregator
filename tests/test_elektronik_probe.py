import json
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx
import pytest

from cinema_agg.server.elektronik_probe import booking_identity, probe

START = int(
    datetime(2026, 10, 2, 18, tzinfo=ZoneInfo("Europe/Warsaw")).timestamp() * 1000
)
HEADER = "Kura (Mała Sala) | 02.10.2026, 18:00"
GENERAL = (
    HEADER
    + '<p>Wybór miejsc nienumerowanych</p><div class="b24-unnumbered-ticket"><input class="b24_qty_new" data-id="998200" max="8"></div>'
)


def run(html, status=200):
    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "kinoelektronik.pl"
        assert request.url.path == "/kup-bilety/"
        return httpx.Response(status, text=html)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return probe(client, "998200", START)


def seat(identity, status=0, active=1):
    return dict(
        object_type="seat",
        object_id=identity,
        object_status=status,
        object_active=active,
    )


def numbered(objects):
    return HEADER + "<script>seats = " + json.dumps(objects) + ";</script>"


def test_numbered_counts_active_seats_and_excludes_row_labels():
    result = run(
        numbered(
            [seat("1"), seat("2", 1), seat("3", 1, 0), dict(object_type="rowName")]
        )
    )
    assert result["outcome"] == "success"
    assert (result["available"], result["unavailable"], result["capacity"]) == (1, 1, 2)


@pytest.mark.parametrize(
    "objects", [[seat("1", 9)], [seat("1"), seat("1")], [], [seat(None)]]
)
def test_bad_maps_are_not_sold_out(objects):
    result = run(numbered(objects))
    assert result["outcome"] == "invalid_data"
    assert result["capacity"] is None
    assert "response_text" in result["diagnostics"]


def test_general_admission_does_not_invent_seat_counts_or_remaining_stock():
    result = run(GENERAL)
    assert result["outcome"] == "availability_only"
    assert result["available"] is result["unavailable"] is result["capacity"] is None
    assert result["diagnostics"]["remaining_quantity_known"] is False


@pytest.mark.parametrize(
    "html",
    [
        HEADER,
        GENERAL.replace('max="8"', 'max="0"'),
        GENERAL.replace('max="8"', 'max="8" disabled'),
        GENERAL.replace("998200", "123"),
        GENERAL.replace("18:00", "19:00"),
    ],
)
def test_missing_or_wrong_event_controls_are_not_availability(html):
    assert run(html)["outcome"] == "invalid_data"


def test_explicit_unavailability_and_http_failures_are_distinct():
    inactive = run("Sprzedaż nie jest aktywna.")
    assert inactive['outcome'] == 'sales_unavailable'
    assert inactive['diagnostics']['sold_out_confirmed'] is False
    assert run("Brak dostępnych biletów")["outcome"] == "sales_unavailable"
    assert (
        run("Wszystkie bilety zostały wyprzedane")["diagnostics"]["sold_out_confirmed"]
        is True
    )
    assert run("not found", 404)["outcome"] == "upstream_error"
    assert run("oops", 500)["outcome"] == "upstream_error"
    assert run("rate limit", 429)["outcome"] == "blocked"


def test_unapproved_origins_and_duplicate_ids_rejected():
    assert booking_identity("https://kinoelektronik.pl/kup-bilety/?id=998200") == (
        "elektronik",
        "998200",
    )
    for url in [
        "https://example.com/kup-bilety/?id=998200",
        "https://kinoelektronik.pl/kup-bilety/?id=1&id=2",
    ]:
        with pytest.raises(ValueError):
            booking_identity(url)


def test_luna_origin_is_scoped_and_unnumbered_counts_remain_unknown():
    def handler(request):
        assert request.url.host == "kinoluna.bilety24.pl"
        assert request.method == "GET"
        return httpx.Response(200, text=GENERAL)

    with httpx.Client(transport=httpx.MockTransport(handler)) as c:
        result = probe(c, "998200", START, cinema="luna")
    assert result["outcome"] == "availability_only"
    assert result["capacity"] is None
    with pytest.raises(ValueError):
        booking_identity("https://kinoelektronik.pl/kup-bilety/?id=1", "luna")

@pytest.mark.parametrize("cinema", ["luna", "elektronik"])
def test_explicit_ended_sales_without_date_is_not_identity_failure(cinema):
    html = '<p>Sprzedaż biletów na to wydarzenie została <span>zakończona</span>.</p><p>Mamy bilety w innym terminie.</p>'
    def handler(request):
        assert request.url.params['id'] == '998200'
        return httpx.Response(200, text=html)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe(client, '998200', START, cinema=cinema)
    assert result['outcome'] == 'sales_unavailable'
    assert result['available'] is result['capacity'] is None
    assert result['diagnostics']['finished'] is True
    assert result['diagnostics']['sold_out_confirmed'] is False
    assert 'sales have ended' in result['diagnostics']['reason']


def test_ended_sales_text_in_script_or_http_error_is_not_availability_evidence():
    phrase = 'Sprzedaż biletów na to wydarzenie została zakończona'
    assert run('<script>' + phrase + '</script>')['outcome'] == 'invalid_data'
    assert run(phrase, 500)['outcome'] == 'upstream_error'
