from sqlalchemy import text

from cinema_agg.server import alerts
from cinema_agg.server.pilot_health import report, job_lines
from cinema_agg.server.seat_pilot import claim, finish, plan, MINUTE
from cinema_agg.server.settings import Settings
from test_seat_pilot import NOW, engine  # noqa: F401
import pytest


def test_booking_only_recovery_resolves_transport_without_fake_counts(engine, tmp_path):
    from cinema_agg.server.seat_incidents import incident_message
    plan(engine, NOW)
    observation(engine, NOW, 'network_error')
    observation(engine, NOW+5*MINUTE, 'availability_only')
    data = report(tmp_path/'seats.sqlite3', NOW+6*MINUTE)
    incident = data['seat_incidents'][0]
    assert incident['recovery']['outcome'] == 'availability_only'
    assert 'seat_incident_open' not in data['issues']
    rendered = incident_message(incident)
    assert 'seat counts are not exposed' in rendered
    assert 'None available' not in rendered


def test_failure_alert_includes_verified_booking_without_tracking(engine, tmp_path):
    from cinema_agg.server.seat_incidents import incident_message
    from test_seat_pilot import URL
    with engine.begin() as db:
        db.execute(text("UPDATE screenings SET booking_url=:url"),
                   {"url": URL + "&token=private&tracking=secret"})
    plan(engine, NOW)
    observation(engine, NOW, 'network_error')
    incident = report(tmp_path/'seats.sqlite3', NOW+MINUTE)['seat_incidents'][0]
    message = incident_message(incident)
    assert 'Booking: https://bilety.kinoteka.pl/' in message
    assert 'screeningId=' in message and 'cinemaId=' in message
    assert 'private' not in message and 'secret' not in message


@pytest.mark.parametrize('cinema,provider,url,outcome', [
    ('wisla','msi_wisla','https://wisla.novekino.pl/MSI/OrderTickets.aspx?event_id=123','sales_unavailable'),
    ('atlantic','msi_atlantic','https://atlantic.novekino.pl/MSI/OrderTickets.aspx?event_id=123','sales_unavailable'),
    ('amondo','amondo','https://kicket.com/embeddables/repertoire?organizerId=1772&showId=123','listing_absent'),
])
def test_expected_cutoff_retires_alert_without_fake_recovery(
    engine, tmp_path, monkeypatch, cinema, provider, url, outcome
):
    from cinema_agg.server.seat_pilot import PROVIDER_OFFSETS
    from cinema_agg.server.pilot_health import render
    monkeypatch.setitem(PROVIDER_OFFSETS, provider, (-5,0,5))
    with engine.begin() as db:
        db.execute(text('UPDATE screenings SET cinema_id=:cinema,booking_url=:url'),
                   {'cinema':cinema,'url':url})
    plan(engine,NOW)
    observation(engine,NOW,'success')
    observation(engine,NOW+5*MINUTE,outcome)
    path=tmp_path/'seats.sqlite3'
    data=report(path,NOW+6*MINUTE)
    incident=data['seat_incidents'][0]
    assert incident['expected_cutoff'] is True
    assert incident['recovery'] is None
    assert 'seat_incident_open' not in data['issues']
    assert 'EXPECTED CUTOFF (alert resolved)' in render(data)
    with engine.begin() as db:
        db.execute(text("INSERT INTO alert_state (fingerprint,state,first_seen_ms,last_seen_ms,last_notified_ms,evidence) VALUES (:fp,'open',:now,:now,:now,'{}')"),
                   {'fp':incident['fingerprint'],'now':NOW})
    original=alerts.report
    monkeypatch.setattr(alerts,'report',lambda *a,**k:{**original(*a,**k),'issues':[]})
    messages=[]
    monkeypatch.setattr(alerts,'send_telegram',lambda message,settings:(messages.append(message) or True,None))
    alerts.evaluate_alerts(path,NOW+6*MINUTE,Settings())
    assert messages == []
    with engine.connect() as db:
        state,evidence=db.execute(text('SELECT state,evidence FROM alert_state WHERE fingerprint=:fp'),{'fp':incident['fingerprint']}).one()
    assert state=='resolved' and 'expected_cutoff' in evidence


def test_prestart_unavailability_is_not_expected_cutoff(engine,tmp_path):
    plan(engine,NOW)
    observation(engine,NOW,'sales_unavailable')
    incident=report(tmp_path/'seats.sqlite3',NOW+MINUTE)['seat_incidents'][0]
    assert incident['expected_cutoff'] is False


def test_booking_only_prestart_proves_explicit_poststart_cutoff(engine,tmp_path,monkeypatch):
    from cinema_agg.server.seat_pilot import PROVIDER_OFFSETS
    from cinema_agg.server.pilot_health import render
    monkeypatch.setitem(PROVIDER_OFFSETS,'bilety24_luna',(-5,0))
    with engine.begin() as db:
        db.execute(text("UPDATE screenings SET cinema_id='luna',booking_url="
                        "'https://kinoluna.bilety24.pl/kup-bilety/?id=123'"))
    plan(engine,NOW)
    observation(engine,NOW,'availability_only')
    observation(engine,NOW+5*MINUTE,'invalid_data')
    with engine.begin() as db:
        db.execute(text("UPDATE seat_observations SET http_status=200,diagnostics_json=:d "
                        "WHERE outcome='invalid_data'"),
                   {'d':'{"response_text":"Sprzedaż nie jest aktywna."}'})
    data=report(tmp_path/'seats.sqlite3',NOW+6*MINUTE)
    assert data['seat_incidents'][0]['expected_cutoff'] is True
    assert 'seat_incident_open' not in data['issues']
    assert 'seat_errors_in_window' not in data['issues']
    assert 'None available' not in render(data)
    with engine.connect() as db:
        assert db.execute(text("SELECT outcome FROM seat_observations WHERE outcome='invalid_data'")).scalar_one()=='invalid_data'


def test_saved_sales_text_does_not_reclassify_transport_errors():
    from cinema_agg.server.seat_incidents import classify_saved_availability
    row=dict(provider='bilety24_luna',outcome='network_error',http_status=200,
             diagnostics_json='{"response_text":"Sprzedaż nie jest aktywna"}')
    assert classify_saved_availability(row)['outcome']=='network_error'


def test_poststart_without_counts_is_historical_and_not_expected_cutoff(engine,tmp_path,monkeypatch):
    from cinema_agg.server.seat_pilot import PROVIDER_OFFSETS
    monkeypatch.setitem(PROVIDER_OFFSETS,'msi_wisla',(-5,0,5))
    with engine.begin() as db:
        db.execute(text("UPDATE screenings SET cinema_id='wisla',booking_url='https://wisla.novekino.pl/MSI/OrderTickets.aspx?event_id=123'"))
    plan(engine,NOW)
    observation(engine,NOW,'invalid_data')
    observation(engine,NOW+5*MINUTE,'sales_unavailable')
    data=report(tmp_path/'seats.sqlite3',NOW+6*MINUTE)
    assert data['seat_incidents'][0]['expected_cutoff'] is False
    assert 'seat_incident_open' not in data['issues']
    assert data['incident_counts'] == {'historical_missing_snapshot': 1}


def observation(engine, when, outcome):
    job = claim(engine, when)
    assert job
    ok = outcome == "success"
    finish(
        engine,
        job,
        dict(
            outcome=outcome,
            available=20 if ok else None,
            unavailable=5 if ok else None,
            capacity=25 if ok else None,
            http_status=200 if ok else None,
            cooldown_ms=0,
        ),
        when + 100,
    )
    return job


def test_same_screening_recovery_summary_and_recurrence(engine, tmp_path, monkeypatch):
    plan(engine, NOW)
    observation(engine, NOW, "network_error")
    observation(engine, NOW + 5 * MINUTE, "success")
    path = tmp_path / "seats.sqlite3"
    data = report(path, NOW + 6 * MINUTE)
    assert "seat_errors_in_window" in data["history_issues"]
    assert "seat_errors_in_window" not in data["issues"]
    assert "seat_incident_open" not in data["issues"]
    assert data["seat_incidents"][0]["recovery"]["available"] == 20
    failed = data["evidence"]["failed_attempts"][0]
    detail = "\n".join(job_lines(failed, attempt=True))
    assert "RECOVERED:" in detail
    assert "separate scheduled T+0m check" in detail
    assert "20 available / 5 unavailable / 25 capacity" in detail
    assert "Original failed snapshot remains missing" in detail
    # Isolate incident notifications from fixture's missing refresh/backup warnings.
    original = alerts.report
    monkeypatch.setattr(
        alerts,
        "report",
        lambda *a, **k: {**original(*a, **k), "issues": ["seat_errors_in_window"]},
    )
    messages = []
    monkeypatch.setattr(
        alerts,
        "send_telegram",
        lambda message, settings: (messages.append(message) or True, None),
    )
    alerts.evaluate_alerts(path, NOW + 6 * MINUTE, Settings())
    assert messages == []  # Recovered before its first notification: history only.
    alerts.evaluate_alerts(path, NOW + 7 * MINUTE, Settings())
    assert messages == []
    observation(engine, NOW + 10 * MINUTE, "timeout")
    alerts.evaluate_alerts(path, NOW + 11 * MINUTE, Settings())
    assert messages == []  # A past screening remains historical, not a current alarm.
    # Passing time without success must never manufacture recovery.
    alerts.evaluate_alerts(path, NOW + 2 * 24 * 60 * MINUTE, Settings())
    assert messages == []


def test_other_screening_success_does_not_resolve(engine, tmp_path):
    plan(engine, NOW)
    observation(engine, NOW, "network_error")
    job = observation(engine, NOW + 5 * MINUTE, "success")
    with engine.begin() as db:
        db.execute(
            text("UPDATE seat_jobs SET cinema_event='different' WHERE id=:id"),
            {"id": job["id"]},
        )
    data = report(tmp_path / "seats.sqlite3", NOW + 6 * MINUTE)
    assert data["seat_incidents"][0]["recovery"] is None
    assert "seat_incident_open" not in data["issues"]
    assert data["incident_counts"]["historical_missing_snapshot"] == 1
    detail = "\n".join(job_lines(data["evidence"]["failed_attempts"][0], attempt=True))
    assert "UNRESOLVED:" in detail


def test_window_retains_fingerprint_and_does_not_send_age_out(engine, tmp_path, monkeypatch):
    from cinema_agg.server.pilot_health import compact_report, render

    path = tmp_path / "seats.sqlite3"
    plan(engine, NOW)
    observation(engine, NOW, "invalid_data")
    with engine.begin() as db:
        db.execute(text("UPDATE seat_jobs SET state='done',retry_at_ms=NULL"))
    sent = []
    monkeypatch.setattr(alerts, "send_telegram", lambda m, _: (sent.append(m) or True, None))
    monkeypatch.setattr(
        alerts, "report", lambda *a, **k: {**report(*a, **k), "issues": []}
    )
    alerts.evaluate_alerts(path, NOW + MINUTE, Settings())
    assert len(sent) == 1
    active = report(path, NOW + 2 * MINUTE)
    assert active["incident_counts"] == {"active": 1}
    assert "seat_incident_open" in active["issues"]
    key = active["seat_incidents"][0]["fingerprint"]
    assert active["alert_delivery"][0]["fingerprint"] == key
    assert active["alert_delivery"][0]["state"] == "open"
    assert active["notification_queue"]["queued"] == 0
    assert key in render(compact_report(active))

    # Even a delayed evaluator must retire the original event without a false clear.
    later = NOW + 4 * 24 * 60 * MINUTE
    assert report(path, later)["seat_incidents"][0]["fingerprint"] == key
    alerts.evaluate_alerts(path, later, Settings())
    assert len(sent) == 1
    assert not report(path, later)["seat_incidents"]
    with engine.connect() as db:
        assert db.execute(text(
            "SELECT state,json_extract(evidence,'$.resolution') FROM alert_state"
        )).one() == ("resolved", "historical_missing_snapshot")
        assert db.execute(text("SELECT count(*) FROM seat_observations")).scalar() == 1


def test_short_window_replays_earlier_failure_for_recent_recovery(engine, tmp_path):
    from cinema_agg.server.pilot_health import compact_report

    plan(engine, NOW)
    observation(engine, NOW, "network_error")
    observation(engine, NOW + 5 * MINUTE, "success")
    path = tmp_path / "seats.sqlite3"
    data = report(path, NOW + 63 * MINUTE, hours=1)
    assert data["incident_counts"] == {"recovered": 1}
    assert data["seat_incidents"][0]["first_failure_ms"] == NOW
    assert not compact_report(data)["seat_incidents"]
    assert data["seat_incidents"][0]["recovery"]
    assert "seat_incident_open" not in data["issues"]
    assert not report(path, NOW + 66 * MINUTE, hours=1)["seat_incidents"]


def test_notified_failure_recovers_and_failed_recovery_delivery_retries(
    engine, tmp_path, monkeypatch
):
    plan(engine, NOW)
    observation(engine, NOW, "network_error")
    # Simulate an exhausted same-window retry; pending retries do not page yet.
    with engine.begin() as db:
        db.execute(text("UPDATE seat_jobs SET state='done',retry_at_ms=NULL WHERE retry_at_ms IS NOT NULL"))
    path = tmp_path / "seats.sqlite3"
    original = alerts.report
    monkeypatch.setattr(
        alerts, "report", lambda *a, **k: {**original(*a, **k), "issues": []}
    )
    results = iter([(True, None), (False, "timeout"), (True, None)])
    messages = []

    def send(message, settings):
        messages.append(message)
        return next(results)

    monkeypatch.setattr(alerts, "send_telegram", send)
    alerts.evaluate_alerts(path, NOW + MINUTE, Settings())
    assert messages[-1].startswith("PARTIAL COLLECTION")
    observation(engine, NOW + 5 * MINUTE, "success")
    alerts.evaluate_alerts(path, NOW + 6 * MINUTE, Settings())
    assert messages[-1].startswith("RECOVERED")
    with engine.connect() as db:
        assert (
            db.execute(text("SELECT state FROM alert_state")).scalar()
            == "pending_resolved"
        )
    alerts.evaluate_alerts(path, NOW + 7 * MINUTE, Settings())
    assert len(messages) == 2
    alerts.evaluate_alerts(path, NOW + 21 * MINUTE, Settings())
    assert len(messages) == 3
    with engine.connect() as db:
        assert db.execute(text("SELECT state FROM alert_state")).scalar() == "resolved"


def test_alert_includes_saved_failure_evidence(engine):
    import json
    from cinema_agg.server.seat_incidents import incidents, incident_message

    plan(engine, NOW)
    job = observation(engine, NOW, "invalid_data")
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE seat_observations SET http_status=200, diagnostics_json=:e WHERE job_id=:j"
            ),
            {
                "j": job["id"],
                "e": json.dumps(
                    {
                        "phase": "seat_map",
                        "reason": "Seat counts disagree",
                        "path": "/MSI/OrderTickets.aspx",
                        "available_controls": 482,
                        "response_text": "secret-long-body",
                    }
                ),
            },
        )
    with engine.connect() as db:
        message = incident_message(incidents(db, NOW + MINUTE)[0])
    assert "Published seat counts do not agree" in message
    assert "Check step: seat_map" in message
    assert "HTTP: 200" in message
    assert "482" in message
    assert "secret-long-body" not in message


def test_old_failure_alert_explains_missing_evidence(engine):
    from cinema_agg.server.seat_incidents import incidents, incident_message

    plan(engine, NOW)
    observation(engine, NOW, "invalid_data")
    with engine.connect() as db:
        message = incident_message(incidents(db, NOW + MINUTE)[0])
    assert "older attempt has no detailed response evidence" in message


def test_availability_notice_is_separate_from_technical_failure(engine, tmp_path):
    from cinema_agg.server.seat_incidents import incidents, incident_message

    plan(engine, NOW)
    observation(engine, NOW, "sales_unavailable")
    data = report(tmp_path / "seats.sqlite3", NOW + MINUTE)
    assert not data["evidence"]["failed_attempts"]
    assert len(data["evidence"]["availability_attempts"]) == 1
    with engine.connect() as db:
        message = incident_message(incidents(db, NOW + MINUTE)[0])
    assert message.startswith("SEAT AVAILABILITY UNAVAILABLE")
    assert "Latest scheduled check: T-5 minutes" in message
    assert "not proof of a collector outage" in message

@pytest.mark.parametrize('provider,outcome,status,details,expected', [
    ('bilety24_luna', 'invalid_data', 200, {'response_text': 'Sprzedaż biletów na to wydarzenie została zakończona.'}, 'sales_unavailable'),
    ('bilety24_elektronik', 'invalid_data', 500, {'response_text': 'Sprzedaż biletów na to wydarzenie została zakończona.'}, 'invalid_data'),
    ('multikino', 'upstream_error', 400, {'phase': 'seat_map', 'provider_message': '<p><strong>Reason:</strong> seats sold out</p>'}, 'sales_unavailable'),
    ('multikino', 'upstream_error', 400, {'phase': 'screening', 'provider_message': '<p><strong>Reason:</strong> seats sold out</p>'}, 'upstream_error'),
    ('multikino', 'network_error', 400, {'phase': 'seat_map', 'provider_message': '<p><strong>Reason:</strong> seats sold out</p>'}, 'network_error'),
])
def test_saved_explicit_availability_preserves_raw_failures(provider, outcome, status, details, expected):
    import json
    from cinema_agg.server.seat_incidents import classify_saved_availability
    original = dict(provider=provider, outcome=outcome, http_status=status, diagnostics_json=json.dumps(details))
    corrected = classify_saved_availability(original)
    assert corrected['outcome'] == expected
    assert original['outcome'] == outcome
    assert json.loads(original['diagnostics_json']) == details
    if expected != outcome:
        assert json.loads(corrected['diagnostics_json'])['original_outcome'] == outcome

@pytest.mark.parametrize('provider,outcome,status,details', [
    ('bilety24_luna', 'invalid_data', 200, {'response_text': 'sprzedaż biletów na to wydarzenie została zakończona'}),
    ('bilety24_luna', 'invalid_data', 200, {'response_text': 'Sprzedaż biletów na to wydarzenie została\n zakończona'}),
    ('multikino', 'upstream_error', 400, {'phase': 'seat_map', 'provider_message': '<p><strong>Reason:</strong> seats\n sold out</p>'}),
])
def test_unusual_legacy_availability_evidence_remains_technical(provider, outcome, status, details):
    import json
    from cinema_agg.server.seat_incidents import classify_saved_availability
    row = dict(provider=provider,outcome=outcome,http_status=status,diagnostics_json=json.dumps(details))
    assert classify_saved_availability(row)['outcome'] == outcome
