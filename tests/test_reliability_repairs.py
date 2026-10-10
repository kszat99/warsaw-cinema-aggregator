import importlib.util
import json
import sqlite3
import sys
from pathlib import Path

import httpx
import pytest
from sqlalchemy import text

from cinema_agg.adapters.kinoteka import external_ticketing
from cinema_agg.server import alerts
from cinema_agg.server.pilot_health import report, render
from cinema_agg.server.seat_incidents import incidents
from cinema_agg.server.seat_pilot import claim, finish, plan, probe
from cinema_agg.server.settings import Settings
from test_seat_pilot import engine, NOW, CINEMA, EVENT  # noqa: F401


def test_external_ticketing_requires_explicit_statement():
    assert external_ticketing('Sprzedaż biletów wyłącznie w\xa0kasach festiwalowych oraz na stronie Organizatora -> https://wff.pl/')
    assert not external_ticketing('Warszawski Międzynarodowy Festiwal Filmowy')
    assert not external_ticketing('Kup bilet. Brak miejsc.')
    assert not external_ticketing('Sprzedaż biletów także na stronie Organizatora')


def test_external_ticketing_retires_jobs_and_incident_without_fake_recovery(engine, tmp_path, monkeypatch):
    plan(engine, NOW)
    job = claim(engine, NOW)
    assert job
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200,json={'seatsLeft':0,'totalOccupied':0}))) as client:
        result = probe(client, job)
    assert result['outcome'] == 'invalid_data'
    assert result['diagnostics']['available_reported'] == 0
    assert 'no usable capacity' in result['diagnostics']['reason']
    finish(engine, job, result, NOW+1000)
    with engine.begin() as db:
        db.execute(text('UPDATE screenings SET tags=:tags'), {'tags':json.dumps(['Bilety u organizatora'])})
    assert plan(engine, NOW+2000) == 0
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM seat_jobs WHERE state='pending'")).scalar_one() == 0
        saved = incidents(db, NOW+3000)
        assert saved[0]['tracking_excluded'] is True
        assert saved[0]['recovery'] is None
        assert db.execute(text('SELECT count(*) FROM seat_observations')).scalar_one() == 1
    data = {'issues':[], 'evidence':{}, 'seat_incidents':saved}
    monkeypatch.setattr(alerts,'report',lambda *a,**k:data)
    sent=[]
    monkeypatch.setattr(alerts,'send_telegram',lambda *a:(sent.append(a) or True,None))
    alerts.evaluate_alerts(tmp_path/'seats.sqlite3', NOW+3000, Settings())
    assert not sent
    with engine.connect() as db:
        record=db.execute(text('SELECT state,evidence FROM alert_state')).mappings().one()
        assert record['state']=='resolved'
        assert json.loads(record['evidence'])['resolution']=='external_ticketing'


def test_queue_is_informational_until_delivery_fails(engine, tmp_path):
    with engine.begin() as db:
        db.execute(text("INSERT INTO alert_state (fingerprint,state,first_seen_ms,last_seen_ms,last_notified_ms,evidence) VALUES ('worker_heartbeat_stale','pending_open',:now,:now,0,'{}')"),{'now':NOW})
    data=report(tmp_path/'seats.sqlite3',NOW+1000)
    assert 'notification_delivery_pending' not in data['issues']
    assert data['notification_queue']['queued']==1
    assert data['notification_queue']['failed_deliveries']==0
    assert 'queued for bounded delivery; no send failure' in render(dict(data,generated_at='2026-09-29T16:40:01Z'))
    with engine.begin() as db:
        db.execute(text('UPDATE alert_state SET evidence=:evidence'),{'evidence':json.dumps({'delivery':{'error':'timeout','attempted_at_ms':NOW}})})
    assert 'notification_delivery_pending' in report(tmp_path/'seats.sqlite3',NOW+1000)['issues']


def test_incident_queries_use_covering_index(engine):
    with engine.connect() as db:
        plan_rows=db.execute(text('EXPLAIN QUERY PLAN SELECT DISTINCT booking_url FROM screenings WHERE cinema_id=:cinema AND starts_at_ms=:start'),{'cinema':'kinoteka','start':NOW}).all()
    assert any('ix_screenings_incident' in str(row) for row in plan_rows)
    assert all('SCAN screenings' not in str(row) for row in plan_rows)


def test_verified_exclusion_retires_missed_coverage_without_erasing_job(engine, tmp_path):
    plan(engine, NOW)
    with engine.begin() as db:
        db.execute(text("UPDATE seat_jobs SET state='missed' WHERE due_at_ms<=:now"), {'now': NOW})
    assert report(tmp_path/'seats.sqlite3', NOW+180000)['seats']['missed'] == 1
    with engine.begin() as db:
        db.execute(text("INSERT INTO seat_tracking_exclusions (cinema_id,provider_cinema,cinema_event,starts_at_ms,reason,verified_at_ms) SELECT cinema_id,provider_cinema,cinema_event,starts_at_ms,'external_ticketing',:now FROM seat_jobs WHERE state='missed'"), {'now': NOW})
    result = report(tmp_path/'seats.sqlite3', NOW+180000)
    assert result['seats']['missed'] == 0
    assert 'missed_jobs_in_window' not in result['issues']
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM seat_jobs WHERE state='missed'")).scalar_one() == 1


def test_queue_age_uses_enqueue_time_not_old_incident_start(engine, tmp_path):
    with engine.begin() as db:
        db.execute(text("INSERT INTO alert_state (fingerprint,state,first_seen_ms,last_seen_ms,last_notified_ms,evidence) VALUES ('seat:old','pending_resolved',1,:now,1,:evidence)"),{'now':NOW,'evidence':json.dumps({'queued_at_ms':NOW})})
    data=report(tmp_path/'seats.sqlite3',NOW+1000)
    assert 'notification_backlog_stale' not in data['issues']
    assert data['notification_queue']['oldest_age_minutes']<1


def update_module():
    path=Path(__file__).resolve().parents[1]/'deploy'/'update-seat-pilot.py'
    spec=importlib.util.spec_from_file_location('managed_update',path)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_deploy_waits_for_activating_oneshot(monkeypatch):
    module=update_module()
    values=iter(['activating','deactivating','inactive'])
    monkeypatch.setattr(module,'state',lambda unit:next(values))
    waits=[]
    monkeypatch.setattr(module.time,'sleep',lambda seconds:waits.append(seconds))
    module.wait_idle(['cinema-pilot-alerts.service'])
    assert waits==[.5,.5]


def test_deploy_postpones_without_terminating_busy_oneshot(monkeypatch):
    module=update_module()
    monkeypatch.setattr(module,'state',lambda unit:'activating')
    ticks=iter([0,0,2])
    monkeypatch.setattr(module.time,'monotonic',lambda:next(ticks))
    monkeypatch.setattr(module.time,'sleep',lambda seconds:None)
    with pytest.raises(RuntimeError,match='postponed'):
        module.wait_idle(['cinema-pilot-alerts.service'],timeout=1)


def test_deploy_readiness_failure_restores_database_package_and_timers(engine, tmp_path, monkeypatch):
    module = update_module()
    path = tmp_path/'seats.sqlite3'
    (tmp_path/'backups').mkdir()
    incoming, previous = tmp_path/'new.whl', tmp_path/'old.whl'
    incoming.write_bytes(b'new')
    previous.write_bytes(b'old')
    with sqlite3.connect(path) as db:
        original = db.execute('SELECT title_raw FROM screenings LIMIT 1').fetchone()[0]
    monkeypatch.setattr(module, 'DATABASE', path)
    monkeypatch.setattr(module.os, 'geteuid', lambda:0, raising=False)
    monkeypatch.setattr(module.shutil, 'chown', lambda *a,**k:None)
    monkeypatch.setattr(module, 'state', lambda unit:'active' if unit.endswith('.timer') else 'inactive')
    monkeypatch.setattr(module, 'window_safe', lambda:True)
    calls=[]
    def command(*args):
        calls.append(args)
        if args[-1] == 'migrate':
            with sqlite3.connect(path) as db:
                db.execute("UPDATE screenings SET title_raw='changed during failed update'")
    monkeypatch.setattr(module, 'command', command)
    def unavailable():
        raise RuntimeError('API did not become ready')
    monkeypatch.setattr(module, 'ready', unavailable)
    monkeypatch.setattr(sys, 'argv', ['update','--wheel',str(incoming),'--rollback-wheel',str(previous)])
    with pytest.raises(RuntimeError, match='did not become ready'):
        module.main()
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT title_raw FROM screenings LIMIT 1').fetchone()[0] == original
    installs=[args for args in calls if 'pip' in args]
    assert [args[-1] for args in installs] == [str(incoming),str(previous)]
    assert calls[-1] == ('systemctl','start',*(u+'.timer' for u in module.UNITS))
    assert not any(args[:2] == ('systemctl','stop') and any(unit.endswith('.service') and unit not in {'cinema-seat-pilot.service','cinema-api.service'} for unit in args[2:]) for args in calls)
