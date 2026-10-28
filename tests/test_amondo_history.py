import json

import httpx
from sqlalchemy import text

from cinema_agg.server.amondo_history import verified_event_id
from cinema_agg.server.amondo_probe import probe
from cinema_agg.server.seat_pilot import MINUTE, claim, finish, plan
from test_amondo_probe import START, responses
from test_seat_pilot import NOW, engine  # noqa: F401


def fallback_result(*, available=False, wrong_event=False, status=200):
    events, sales, _ = responses(available=available, wrong_event=wrong_event)
    sales[0]["saleInfo"]["primarySale"]["availability"].update(
        soldOut=not available,
        finished=not available,
    )
    calls = []

    def handle(request):
        calls.append(request)
        if len(calls) == 1:
            return httpx.Response(200, json=[])
        return httpx.Response(status, json=sales)

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = probe(client, "33127", START, verified_event_id="123")
    return result, calls


def test_old_event_status_never_proves_current_screening_closed_or_sold_out():
    result, calls = fallback_result()
    assert result["outcome"] == "listing_absent"
    assert result["available"] is None and result["capacity"] is None
    details = result["diagnostics"]
    assert details["previously_verified_event_availability"]["sold_out"] is True
    assert details["previously_verified_event_availability"]["finished"] is True
    assert not any(
        key in details
        for key in ["sold_out", "sold_out_confirmed", "finished", "sales_status"]
    )
    assert "event reports sold out" in details["reason"]
    assert (
        result["diagnostics"]["identity_source"] == "previous_success_exact_show_start"
    )
    assert result["diagnostics"]["repertoire_listing_absent"] is True
    assert len(calls) == 2
    assert calls[1].url.params["events"] == "123"
    assert all(r.method == "GET" for r in calls)


def test_available_saved_event_does_not_establish_current_time_or_numeric_recovery():
    result, calls = fallback_result(available=True)
    assert result["outcome"] == "listing_absent"
    assert result["available"] is None
    assert len(calls) == 2  # In particular no seat-map call for a possibly moved event.
    assert "identity is unconfirmed" in result["diagnostics"]["reason"]


def test_fallback_mismatch_and_http_error_are_technical_failures():
    result, _ = fallback_result(wrong_event=True)
    assert result["outcome"] == "data_validation_error"
    assert result["capacity"] is None
    result, _ = fallback_result(status=500)
    assert result["outcome"] == "upstream_error"
    assert result["http_status"] == 500


def test_missing_listing_diagnostics_bounded_and_never_substitute_nearby_date():
    events, _, _ = responses()
    events *= 30
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=events))
    ) as client:
        result = probe(client, "33127", START + MINUTE)
    assert result["outcome"] == "listing_absent"
    assert result["diagnostics"]["returned_events"] == 30
    assert len(result["diagnostics"]["returned_event_samples"]) == 5
    assert result["capacity"] is None


def test_seat_map_404_keeps_place_mode_diagnostics_without_inventing_inventory():
    payloads = responses()
    calls = []

    def handle(request):
        calls.append(request)
        if len(calls) == 3:
            return httpx.Response(404, json={})
        return httpx.Response(200, json=payloads[len(calls) - 1])

    with httpx.Client(transport=httpx.MockTransport(handle)) as client:
        result = probe(client, "33127", START)
    assert result["outcome"] == "upstream_error"
    assert result["capacity"] is None
    assert result["diagnostics"]["phase"] == "seat_map"
    assert result["diagnostics"]["numbered_available_places"] == 1
    assert result["diagnostics"]["unnumbered_available_places"] == 0


def seeded_job(engine):
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE screenings SET cinema_id='amondo',cinema_name='Kino Amondo',booking_url='https://biletomat.pl/embeddables/repertoire?organizerId=1772&showId=33127'"
            )
        )
    plan(engine, NOW, cinema_id="amondo")
    job = claim(engine, NOW, dispatch_group="amondo")
    assert job is not None
    result = dict(
        outcome="success",
        available=1,
        unavailable=1,
        capacity=2,
        http_status=200,
        cooldown_ms=0,
        diagnostics={"event_id": "123", "phase": "seat_map"},
    )
    assert verified_event_id(engine, job) is None  # Running does not count as proof.
    assert finish(engine, job, result, NOW + 100)
    return job


def test_history_lookup_exact_venue_show_start_and_success_only(engine):
    job = seeded_job(engine)
    assert verified_event_id(engine, job) == "123"
    for key, value in [
        ("starts_at_ms", job["starts_at_ms"] + MINUTE),
        ("cinema_event", "999"),
        ("cinema_id", "another"),
        ("provider_cinema", "999"),
        ("provider", "another"),
    ]:
        assert verified_event_id(engine, {**job, key: value}) is None


def test_conflicting_or_malformed_verified_identity_is_not_reused(engine):
    job = seeded_job(engine)
    with engine.begin() as db:
        db.execute(
            text(
                "INSERT INTO seat_observations(id,job_id,attempted_at_ms,finished_at_ms,outcome,diagnostics_json) VALUES ('conflict',:job,:now,:now,'success',:d)"
            ),
            {
                "job": job["id"],
                "now": NOW + 200,
                "d": json.dumps({"phase": "seat_map", "event_id": "456"}),
            },
        )
    assert verified_event_id(engine, job) is None
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE seat_observations SET diagnostics_json='not-json' WHERE id='conflict'"
            )
        )
    assert verified_event_id(engine, job) is None
