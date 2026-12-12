from datetime import datetime

import httpx
import pytest

from cinema_agg.server.helios_probe import CINEMA, booking_identity, probe


def test_schedule_api_fetches_requested_day_and_movie_title():
    import asyncio
    from datetime import date
    from cinema_agg.server.helios_probe import fetch_screenings
    def handler(request):
        assert request.url.params['dateTimeFrom'].startswith('2026-10-03')
        if request.url.path.endswith('/movie'):
            return httpx.Response(200,json=[dict(id='film',title='Test film',duration=98)])
        return httpx.Response(200,json=[dict(id=EVENT,cinemaId=CINEMA,movieId='film',screeningTimeFrom='2026-10-03T21:00:00+02:00',release='2D/NAP')])
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_screenings(client,date(2026,10,3))
    rows=asyncio.run(run())
    assert len(rows)==1 and rows[0].title_raw=='Test film'
    assert rows[0].starts_at.day==3

EVENT = "92e3dfda-95cd-4bbc-a7e1-e75709fc8ef0"
SEAT = "71997fcb-b05d-4c95-acd6-2bc6dcf81429"
LOCK = "29621ded-4123-4c98-a21e-50cc429bfb09"
START = int(datetime.fromisoformat("2026-10-02T21:00:00+02:00").timestamp() * 1000)


@pytest.mark.parametrize("phase_message,expected", [
    (dict(code=420, message="Nie znaleziono seansu"), "screening_missing"),
    (dict(code=999, message="Other problem"), "upstream_error"),
])
def test_explicit_missing_screening_requests_verification(phase_message, expected):
    with httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(404, json=dict(error=phase_message))
    )) as client:
        result = probe(client, EVENT, START)
    assert result["outcome"] == expected


def run(mode="ok"):
    def handler(request):
        assert request.method == "GET"
        assert request.url.host == "restapi.helios.pl"
        if request.url.path.endswith("/occupancy"):
            return httpx.Response(
                200,
                json=dict(
                    occupiedSeats=[SEAT],
                    lockGroups=[dict(lockedSeats=[SEAT, LOCK])],
                    totalOccupied=1,
                    seatsLeft=8 if mode == "mismatch" else 9,
                ),
            )
        if mode == "500":
            return httpx.Response(500, text="temporary error")
        return httpx.Response(
            200,
            json=dict(
                id=EVENT,
                cinemaId=CINEMA,
                screeningTimeFrom="2026-10-02T22:00:00+02:00"
                if mode == "moved"
                else "2026-10-02T21:00:00+02:00",
                generalAdmission=False,
                maxOccupancy=10,
                saleTimeTo="2026-10-02T21:30:00+02:00",
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        return probe(client, EVENT, START)


def test_occupied_and_blocked_union_without_double_counting():
    result = run()
    assert (result["available"], result["unavailable"], result["capacity"]) == (
        8,
        2,
        10,
    )
    assert result["diagnostics"]["provider_occupied"] == 1
    assert result["diagnostics"]["blocked_not_occupied"] == 1


@pytest.mark.parametrize("mode", ["moved", "mismatch"])
def test_invalid_data_keeps_evidence_without_counts(mode):
    result = run(mode)
    assert result["outcome"] == "invalid_data"
    assert result["capacity"] is None
    assert "response_text" in result["diagnostics"]


def test_http_500_is_retryable_upstream_error_not_sales_closure():
    assert run("500")["outcome"] == "upstream_error"


def test_identity_rejects_other_cinemas_and_hosts():
    url = "https://bilety.helios.pl/screen/" + EVENT + "?cinemaId=" + CINEMA
    assert booking_identity(url) == (CINEMA, EVENT)
    with pytest.raises(ValueError):
        booking_identity(url.replace("bilety.helios.pl", "example.com"))
    with pytest.raises(ValueError):
        booking_identity(url.replace(CINEMA, EVENT))
