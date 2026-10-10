import socket

import httpx

from cinema_agg.server.seat_providers import provider_spacing_ms, transport_details
from cinema_agg.server.amondo_probe import sold_out_evidence


def test_transport_evidence_does_not_include_secrets():
    error = httpx.ConnectError("secret request token")
    error.__cause__ = socket.gaierror(-2, "private hostname")
    details = transport_details(error)
    assert details == {
        "transport_error": "dns_error",
        "exception_chain": ["ConnectError", "gaierror"],
    }
    assert "secret" not in str(details) and "hostname" not in str(details)
    assert (
        transport_details(httpx.ReadTimeout("token"))["transport_error"]
        == "read_timeout"
    )


def test_multikino_peak_burst_fits_window_without_parallel_requests():
    # 27 simultaneous jobs, observed median request <1s, one dispatch tick/job.
    assert 27 * (1000 + 1000 + provider_spacing_ms("multikino")) <= 120000
    assert provider_spacing_ms("cinema_city") == 2000


def test_cinema_city_peak_burst_budget_with_serial_pacing():
    # Observed25-job burst; normal requests <=1.2s plus dispatch tick <=1s.
    # Leaves15seconds for contention/slower requests; no concurrency increase.
    assert 25 * (1200 + 1000 + provider_spacing_ms("cinema_city")) <= 105000


def test_sold_out_requires_exact_screening():
    from datetime import datetime

    start = int(datetime.fromisoformat("2026-10-07T19:30:00+02:00").timestamp() * 1000)
    html = '<div class="fw-tabs"><ul><li>Śr, 07.10.</li></ul><div><section><h3>Film</h3><p><strong>BILETY NA POKAZ ZOSTAŁY WYPRZEDANE</strong></p><div class="time-wrap"><span class="time">Sala I, 19:30</span></div></section></div></div>'
    assert sold_out_evidence(html, "Film", start)["sold_out_confirmed"]
    assert sold_out_evidence(html, "Different film", start) is None
    assert sold_out_evidence(html, "Film", start + 60000) is None
    assert sold_out_evidence(html, "Film", start + 86400000) is None
