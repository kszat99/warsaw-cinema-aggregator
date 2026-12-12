import sqlite3
from types import SimpleNamespace

import httpx
import pytest

from cinema_agg.server import alerts, heartbeat


def test_inflight_ping_uses_last_finished_outcome_until_grace_expires(tmp_path):
    path = tmp_path / "cinema.sqlite3"
    with sqlite3.connect(heartbeat.history_path(path)) as db:
        db.executescript(
            "CREATE TABLE attempts (id INTEGER PRIMARY KEY, attempted_ms INTEGER, outcome TEXT);"
            "INSERT INTO attempts VALUES (1,1000,'acknowledged'),(2,301000,'started');"
        )
        assert heartbeat.latest_heartbeat(path, 301100)["outcome"] == "acknowledged"
        assert heartbeat.latest_heartbeat(path, 331000)["outcome"] == "started"
        db.execute("UPDATE attempts SET outcome='timeout' WHERE id=1")
    assert heartbeat.latest_heartbeat(path, 301100)["outcome"] == "timeout"
from cinema_agg.server.settings import Settings

URL = 'https://hc-ping.com/00000000-0000-0000-0000-000000000001'


@pytest.mark.parametrize('body,status,expected', [
    ('OK', 200, 'acknowledged'), ('OK (not found)', 200, 'rejected'),
    ('OK (rate limited)', 200, 'rejected'), ('', 503, 'rejected')])
def test_acknowledgement_and_private_history(tmp_path, monkeypatch, body, status, expected):
    monkeypatch.setenv('CINEMA_HEARTBEAT_URL', URL)
    def get(url, **kwargs):
        assert kwargs['follow_redirects'] is False
        assert url == URL
        return httpx.Response(status, text=body)
    monkeypatch.setattr(httpx, 'get', get)
    path = tmp_path/'main.sqlite3'
    assert heartbeat.send_heartbeat(path) == (expected == 'acknowledged')
    assert heartbeat.latest_heartbeat(path)['outcome'] == expected
    assert URL.encode() not in heartbeat.history_path(path).read_bytes()
    assert not path.exists()


def test_timeout_redaction_and_retention(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv('CINEMA_HEARTBEAT_URL', URL)
    def get(*a, **k):
        raise httpx.ReadTimeout(URL)
    monkeypatch.setattr(httpx, 'get', get)
    path = tmp_path/'main.sqlite3'
    assert not heartbeat.send_heartbeat(path)
    assert URL not in capsys.readouterr().out
    with sqlite3.connect(heartbeat.history_path(path)) as db:
        db.execute("INSERT INTO attempts(attempted_ms,outcome) VALUES(0,'old')")
    heartbeat.send_heartbeat(path)
    with sqlite3.connect(heartbeat.history_path(path)) as db:
        assert db.execute("SELECT count(*) FROM attempts WHERE outcome='old'").fetchone()[0] == 0


@pytest.mark.parametrize('url', ['http://hc-ping.com/x', 'https://example.com/x', URL+'/fail', URL+'?x=1'])
def test_rejects_unapproved_urls(url):
    with pytest.raises(ValueError):
        heartbeat.validate_url(url)


def test_evaluation_history_survives_failure_without_sending_ping(tmp_path, monkeypatch):
    settings = Settings(database_path=tmp_path/'main.sqlite3')
    monkeypatch.setattr(Settings, 'from_environment', lambda: settings)
    monkeypatch.setattr(alerts.importlib, 'import_module', lambda name:
        SimpleNamespace(LOCK_EX=1, LOCK_NB=2, flock=lambda *a: None))
    events = []
    monkeypatch.setattr(alerts, 'evaluate_alerts', lambda *a: events.append('evaluated'))
    alerts.main()
    assert events == ['evaluated']
    assert heartbeat.evaluator_health(settings.database_path, 0)['status'] == 'success'
    def fail(*a):
        raise RuntimeError('test')
    monkeypatch.setattr(alerts, 'evaluate_alerts', fail)
    events.clear()
    with pytest.raises(SystemExit):
        alerts.main()
    assert events == []
    assert heartbeat.evaluator_health(settings.database_path, 0)['status'] == 'failed'


def test_independent_ping_reports_evaluator_failure_and_recovery(tmp_path, monkeypatch):
    settings = Settings(database_path=tmp_path/'main.sqlite3')
    monkeypatch.setattr(Settings, 'from_environment', lambda: settings)
    monkeypatch.setenv('CINEMA_HEARTBEAT_URL', URL)
    requests = []
    def get(url, **kwargs):
        requests.append(url)
        return httpx.Response(200, text='OK')
    monkeypatch.setattr(httpx, 'get', get)
    heartbeat.main()  # No completed evaluator yet must not claim health.
    assert requests[-1] == URL+'/fail'
    assert heartbeat.latest_heartbeat(settings.database_path)['outcome'] == 'evaluator_failed'
    heartbeat.evaluator_record(settings.database_path, 'failed')
    heartbeat.main()
    assert requests[-1] == URL+'/fail'
    heartbeat.evaluator_record(settings.database_path, 'success')
    heartbeat.main()
    assert requests[-1] == URL
    assert not settings.database_path.exists()  # Does not access collector database.


def test_evaluator_stale_and_started_run_do_not_hide_last_failure(tmp_path):
    path = tmp_path/'main.sqlite3'
    heartbeat.evaluator_record(path, 'failed')
    heartbeat.evaluator_record(path, 'started')
    health = heartbeat.evaluator_health(path, 0)
    assert health['status'] == 'failed'
    assert heartbeat.evaluator_health(path, health['time_ms']+26*60000)['status'] == 'stale'
