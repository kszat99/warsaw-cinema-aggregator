import json
import sqlite3

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from cinema_agg.server import alerts
from cinema_agg.server.pilot_health import report, render
from cinema_agg.server.settings import Settings
from test_seat_pilot import NOW, engine  # noqa: F401


@pytest.mark.parametrize("code", [sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED, 517])
def test_health_report_retries_only_lock_errors(monkeypatch, tmp_path, code):
    calls = []
    sleeps = []
    original = sqlite3.OperationalError("test lock")
    original.sqlite_errorcode = code
    error = OperationalError(None, None, original)

    def read(*args, **kwargs):
        calls.append(1)
        if len(calls) < 3:
            raise error
        return {"issues": []}

    monkeypatch.setattr(alerts, "report", read)
    monkeypatch.setattr(alerts, "sleep", sleeps.append)
    assert alerts.health_report(tmp_path / "db", NOW) == {"issues": []}
    assert len(calls) == 3
    assert sleeps == [1, 2]


@pytest.mark.parametrize("code, attempts", [
    (sqlite3.SQLITE_BUSY, 3),
    (sqlite3.SQLITE_CORRUPT, 1),
    (None, 1),
])
def test_health_report_does_not_hide_persistent_or_other_failures(
    monkeypatch, tmp_path, code, attempts,
):
    calls = []
    original = sqlite3.OperationalError("test failure")
    if code is not None:
        original.sqlite_errorcode = code
    error = OperationalError(None, None, original)

    def read(*args, **kwargs):
        calls.append(1)
        raise error

    monkeypatch.setattr(alerts, "report", read)
    monkeypatch.setattr(alerts, "sleep", lambda seconds: None)
    with pytest.raises(OperationalError):
        alerts.health_report(tmp_path / "db", NOW)
    assert len(calls) == attempts


def test_failed_open_retries_then_deduplicates_and_recurs(engine, tmp_path, monkeypatch):
    data = {'issues': ['worker_heartbeat_stale'], 'evidence': {}}
    monkeypatch.setattr(alerts, 'report', lambda *a, **k: data)
    sent = []
    outcomes = iter([(False, 'timeout'), (True, None), (False, 'http_503'),
                     (True, None), (True, None)])
    def send(message, settings):
        # A second writer must be allowed during delivery (no long write lock).
        with engine.begin() as db:
            db.execute(text('UPDATE seat_worker_status SET heartbeat_ms=:now'), {'now': NOW})
        sent.append(message)
        return next(outcomes)
    monkeypatch.setattr(alerts, 'send_telegram', send)
    path = tmp_path / 'seats.sqlite3'
    def state():
        with engine.connect() as db:
            return dict(db.execute(text('SELECT * FROM alert_state')).mappings().one())
    alerts.evaluate_alerts(path, NOW, Settings())
    assert state()['state'] == 'pending_open'
    assert sent[0].startswith('ACTION NEEDED')
    assert 'CURRENT OPEN ISSUES' not in sent[0]
    assert 'service issues: 1' in sent[0]
    assert state()['last_notified_ms'] == 0
    output = render(report(path, NOW))
    assert 'notification_delivery_pending' in output and 'timeout' in output
    alerts.evaluate_alerts(path, NOW+1, Settings())
    assert len(sent) == 1
    alerts.evaluate_alerts(path, NOW+alerts.RETRY_MS, Settings())
    assert state()['state'] == 'open'
    alerts.evaluate_alerts(path, NOW+alerts.RETRY_MS+1, Settings())
    assert len(sent) == 2
    data['issues'] = []
    alerts.evaluate_alerts(path, NOW+2*alerts.RETRY_MS, Settings())
    assert state()['state'] == 'pending_resolved'
    alerts.evaluate_alerts(path, NOW+3*alerts.RETRY_MS, Settings())
    assert state()['state'] == 'resolved'
    data['issues'] = ['worker_heartbeat_stale']
    alerts.evaluate_alerts(path, NOW+4*alerts.RETRY_MS, Settings())
    assert state()['state'] == 'open'
    assert len(sent) == 5


def test_legacy_undelivered_alert_is_repaired(engine, tmp_path, monkeypatch):
    with engine.begin() as db:
        db.execute(text("INSERT INTO alert_state "
            "(fingerprint,state,first_seen_ms,last_seen_ms,last_notified_ms,evidence) "
            "VALUES ('worker_heartbeat_stale','open',:now,:now,0,'{}')"), {'now': NOW})
    monkeypatch.setattr(alerts, 'report', lambda *a, **k: {
        'issues': ['worker_heartbeat_stale', 'notification_delivery_pending'], 'evidence': {}})
    calls = []
    monkeypatch.setattr(alerts, 'send_telegram', lambda *a: (calls.append(a) or True, None))
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW+1000, Settings())
    assert len(calls) == 1
    with engine.connect() as db:
        rows = db.execute(text('SELECT * FROM alert_state')).mappings().all()
    assert len(rows) == 1 and rows[0]['last_notified_ms'] == NOW+1000


def test_telegram_plain_text_and_failure_redaction(monkeypatch):
    settings = Settings(telegram_bot_token='test-token', telegram_chat_id='test-chat')
    def post(url, **kwargs):
        assert 'parse_mode' not in kwargs['json']
        return httpx.Response(200, json={'ok': False})
    monkeypatch.setattr(httpx, 'post', post)
    assert alerts.send_telegram('title_[*]', settings) == (False, 'telegram_rejected')
    def timeout(*a, **k):
        raise httpx.ReadTimeout('secret token must not appear')
    monkeypatch.setattr(httpx, 'post', timeout)
    assert alerts.send_telegram('text', settings) == (False, 'timeout')


def test_message_budget_and_no_markdown():
    message = alerts.format_alert_message('worker_heartbeat_stale', {
        'evidence': {'failed_attempts': [dict(title='x'*10000, outcome='network_error')]*5}})
    assert len(message) < 3500
    assert 'historical errors' in message


def test_service_clear_before_open_delivery_does_not_notify(engine, tmp_path, monkeypatch):
    data = {'issues': ['worker_heartbeat_stale'], 'evidence': {}}
    monkeypatch.setattr(alerts, 'report', lambda *a, **k: data)
    calls = []
    monkeypatch.setattr(alerts, 'send_telegram', lambda *a: (calls.append(a) or False, 'timeout'))
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW, Settings())
    data['issues'] = []
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW+alerts.RETRY_MS, Settings())
    assert len(calls) == 1
    with engine.connect() as db:
        assert db.execute(text('SELECT state FROM alert_state')).scalar_one() == 'resolved'


def test_service_alerts_take_priority_and_delivery_budget_is_bounded(engine, tmp_path, monkeypatch):
    issues = ['worker_heartbeat_stale', 'offsite_backup_attention',
              'alert_evaluator_failed_or_stale', 'disk_space_low', 'database_size_warning']
    monkeypatch.setattr(alerts, 'report', lambda *a, **k: {'issues': issues, 'evidence': {}})
    with engine.begin() as db:
        db.execute(text("INSERT INTO alert_state (fingerprint,state,first_seen_ms,last_seen_ms,last_notified_ms,evidence) VALUES ('seat:old','pending_open',1,1,0,'{}')"))
    sent = []
    monkeypatch.setattr(alerts, 'send_telegram', lambda message, settings: (sent.append(message) or True, None))
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW, Settings())
    assert len(sent) == alerts.MAX_DELIVERIES == 4
    assert all('SEAT CHECK FAILED' not in s for s in sent)
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM alert_state WHERE state='pending_open' AND fingerprint NOT LIKE 'seat:%'")).scalar_one() == 1


def test_slow_delivery_leaves_remaining_messages_queued(engine, tmp_path, monkeypatch):
    issues = ['worker_heartbeat_stale', 'disk_space_low', 'database_size_warning']
    monkeypatch.setattr(alerts, 'report', lambda *a, **k: {'issues': issues, 'evidence': {}})
    clock = [0]
    monkeypatch.setattr(alerts, 'monotonic', lambda: clock[0])
    sent = []
    def send(message, settings):
        sent.append(message)
        clock[0] += alerts.DELIVERY_START_BUDGET_SECONDS
        return True, None
    monkeypatch.setattr(alerts, 'send_telegram', send)
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW, Settings())
    assert len(sent) == 1
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM alert_state WHERE state='pending_open'")).scalar_one() == 2
