import json
from datetime import datetime

import httpx
import pytest

from cinema_agg.server.multikino_probe import booking_identity, parse, probe

START = int(datetime.fromisoformat("2026-10-02T22:10:00+02:00").timestamp() * 1000)


@pytest.mark.parametrize("phase", ["auth", "screening", "seats"])
def test_only_showing_details_404_requests_schedule_verification(phase):
    def handler(request):
        current = (
            "auth"
            if request.url.path.endswith("/auth/token")
            else "seats"
            if request.url.path.endswith("/seats")
            else "screening"
        )
        if current == phase:
            return httpx.Response(
                404, json={"responseCode": 4, "errorMessage": "missing"}
            )
        return httpx.Response(
            200,
            json={
                "result": dict(
                    id=111463,
                    venueCode="0040",
                    showTimeWithTimeZone="2026-10-02T22:10:00+02:00",
                )
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe(client, "111463", START)
    assert result["outcome"] == (
        "screening_missing" if phase == "screening" else "upstream_error"
    )
    assert result["available"] is None


def seat(col, status=0, sofa=0, group=None):
    return dict(
        areaCategoryCode="0001",
        areaNumber=1,
        rowIndex=1,
        columnIndex=col,
        seatStatus=status,
        sofaSeatCount=sofa,
        seatsInGroup=group,
    )


def test_sold_reserved_and_not_bookable_are_all_unavailable():
    result = parse(
        dict(
            seatRows=[
                dict(
                    columns=[
                        seat(i, s)
                        for i, s in enumerate([0, 3, 7, 1, 4, 8, 9, 10, 11, 12])
                    ]
                )
            ]
        )
    )
    assert (result["available"], result["unavailable"], result["capacity"]) == (
        3,
        7,
        10,
    )
    assert result["diagnostics"]["sold_status_seats"] == 3
    assert result["diagnostics"]["reserved_status_seats"] == 3


def test_sofa_counts_physical_places_without_double_counting():
    group = ["0001_001_001_001", "0001_001_001_002"]
    result = parse(
        dict(
            seatRows=[
                dict(
                    columns=[seat(1, sofa=2, group=group), seat(2, sofa=2, group=group)]
                )
            ]
        )
    )
    assert result["capacity"] == 2 and result["available"] == 2


@pytest.mark.parametrize("seats", [[seat(1, 99)], [seat(1), seat(1)], []])
def test_unknown_or_duplicate_maps_rejected(seats):
    with pytest.raises(ValueError):
        parse(dict(seatRows=[dict(columns=seats)]))


@pytest.mark.parametrize("venue", ["0040", "0013", "0024", "0025", "0052"])
def test_guest_auth_only_post_and_tokens_never_retained(venue):
    calls = []

    def handler(request):
        calls.append(request)
        if request.url.path.endswith("/auth/token"):
            assert request.method == "POST"
            return httpx.Response(
                200,
                headers={"Set-Cookie": "microservicesToken=secret"},
                json={"result": {"token": "secret"}},
            )
        assert request.method == "GET"
        if request.url.path.endswith("/seats"):
            return httpx.Response(
                200, json={"result": {"seatRows": [{"columns": [seat(1)]}]}}
            )
        return httpx.Response(
            200,
            json={
                "result": dict(
                    id=111463,
                    venueCode=venue,
                    showTimeWithTimeZone="2026-10-02T22:10:00+02:00",
                    isBookingClosed=False,
                    isSoldOut=False,
                )
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe(client, "111463", START, cinema=venue)
        assert not client.cookies
    assert result["outcome"] == "success" and len(calls) == 3
    assert "secret" not in json.dumps(result)


def test_auth_error_body_not_saved():
    with httpx.Client(
        transport=httpx.MockTransport(
            lambda r: httpx.Response(500, text="secret-auth-response")
        )
    ) as client:
        result = probe(client, "111463", START)
    assert result["outcome"] == "upstream_error"
    assert "secret-auth-response" not in json.dumps(result)


def test_only_configured_multikino_booking_links_accepted():
    url = "https://www.multikino.pl/rezerwacja-biletow/podsumowanie/0040/HO00002931/111463"
    assert booking_identity(url) == ("0040", "111463")
    assert booking_identity(url.replace("0040", "0013")) == ("0013", "111463")
    for venue in ["0024", "0025", "0052"]:
        assert booking_identity(url.replace("0040", venue)) == (venue, "111463")
    with pytest.raises(ValueError):
        booking_identity(url.replace("0040", "9999"))


def test_zlote_tarasy_metadata_must_match_requested_venue():
    def handler(request):
        if request.url.path.endswith("/auth/token"):
            return httpx.Response(200, json={})
        assert "/0013/" in request.url.path
        return httpx.Response(
            200,
            json={
                "result": dict(
                    id=111463,
                    venueCode="0040",
                    showTimeWithTimeZone="2026-10-02T22:10:00+02:00",
                )
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe(client, "111463", START, cinema="0013")
    assert result["outcome"] == "invalid_data"

@pytest.mark.parametrize('status,message,expected', [
    (400, '<p>Unfortunately there has been an error with your order.</p><p><strong>Reason:</strong> seats sold out</p><p>Please try again later.</p>', 'sales_unavailable'),
    (500, '<p><strong>Reason:</strong> seats sold out</p>', 'upstream_error'),
    (400, 'Unable to retrieve seats. Try later.', 'upstream_error'),
    (400, '<p><strong>Reason:</strong> seats sold out temporarily? unknown</p>', 'upstream_error'),
])
def test_only_explicit_validated_seat_map_400_is_sold_out(status, message, expected):
    def handler(request):
        if request.url.path.endswith('/auth/token'):
            return httpx.Response(200, json={})
        if request.url.path.endswith('/seats'):
            return httpx.Response(status, json={'errorMessage': message})
        return httpx.Response(200, json={'result': dict(id=111463, venueCode='0040', showTimeWithTimeZone='2026-10-02T22:10:00+02:00')})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = probe(client, '111463', START)
    assert result['outcome'] == expected
    assert result['available'] is result['capacity'] is None
    assert result.get('diagnostics', {}).get('sold_out_confirmed', False) == (expected == 'sales_unavailable')


def test_sold_out_message_before_session_identity_check_is_not_availability():
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(400, json={'errorMessage': '<p><strong>Reason:</strong> seats sold out</p>'}))) as client:
        result = probe(client, '111463', START)
    assert result['outcome'] == 'upstream_error'
    assert 'sold_out_confirmed' not in result['diagnostics']
