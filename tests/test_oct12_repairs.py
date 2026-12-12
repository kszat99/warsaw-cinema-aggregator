from cinema_agg.server.schedule_sources import SCHEDULE_CINEMAS
import asyncio
import gzip
import os
import json
import sqlite3
from datetime import datetime

import httpx
import pytest

from cinema_agg.server.backups import archive_old_rollbacks
from cinema_agg.server.collector import fetch_with_retry
from cinema_agg.server.helios_probe import CINEMA, probe as helios
from cinema_agg.server.multikino_probe import probe as multikino
from test_seat_pilot import engine, NOW  # noqa: F401


def test_multikino_changed_time_is_verification_not_wrong_seats():
    def handler(request):
        if request.url.path.endswith('/auth/token'):
            return httpx.Response(200,json={})
        assert not request.url.path.endswith('/seats')
        return httpx.Response(200,json={'result':dict(id=123,venueCode='0052',showTimeWithTimeZone='2026-10-12T14:45:00+02:00')})
    expected=int(datetime.fromisoformat('2026-10-12T14:50:00+02:00').timestamp()*1000)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=multikino(client,'123',expected,cinema='0052')
    assert result['outcome']=='screening_missing'
    assert result['capacity'] is None
    assert result['diagnostics']['expected_start_ms']-result['diagnostics']['provider_start_ms']==300000


def test_helios_verified_layout_balances_capacity_and_is_cached():
    from test_helios_probe import EVENT,SEAT,LOCK,START
    from cinema_agg.server.helios_probe import _layout_cache
    from uuid import UUID
    _layout_cache.clear()
    layout_calls=[]
    def handler(request):
        if request.url.path.endswith('/screen'):
            layout_calls.append(request.url.path)
            ids=[SEAT,LOCK]+[str(UUID(int=i+1)) for i in range(10)]
            return httpx.Response(200,json=[dict(id=EVENT,seats=[dict(id=x,kind='0') for x in ids])])
        if request.url.path.endswith('/occupancy'):
            return httpx.Response(200,json=dict(occupiedSeats=[SEAT],lockGroups=[dict(lockedSeats=[LOCK])],totalOccupied=1,seatsLeft=11,seatsLeftExcludingWheelchair=9))
        return httpx.Response(200,json=dict(id=EVENT,screenId=EVENT,cinemaId=CINEMA,screeningTimeFrom='2026-10-02T21:00:00+02:00',generalAdmission=False,maxOccupancy=10))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=helios(client,EVENT,START)
        assert helios(client,EVENT,START)['capacity']==12
    assert result['outcome']=='success'
    assert (result['available'],result['unavailable'],result['capacity'])==(10,2,12)
    assert result['diagnostics']['layout_capacity_adjustment']==2
    assert len(layout_calls)==1


def test_helios_counters_cannot_invent_capacity_without_layout():
    from test_helios_probe import EVENT,SEAT,START
    def handler(request):
        if request.url.path.endswith('/occupancy'):
            return httpx.Response(200,json=dict(occupiedSeats=[SEAT],lockGroups=[],totalOccupied=1,seatsLeft=11,seatsLeftExcludingWheelchair=9))
        return httpx.Response(200,json=dict(id=EVENT,cinemaId=CINEMA,screeningTimeFrom='2026-10-02T21:00:00+02:00',generalAdmission=False,maxOccupancy=10))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=helios(client,EVENT,START)
    assert result['outcome']=='invalid_data' and result['capacity'] is None


def test_archive_roundtrip_retains_recent_originals_and_managed_files(tmp_path):
    payload=b'rollback data'*1000
    for index in range(5):
        path=tmp_path/f'backup-{index}.sqlite3'
        path.write_bytes(payload+bytes([index]))
        os.utime(path,(index,index))
    managed=tmp_path/'managed-backup-20261012T000000000000.sqlite3'
    managed.write_bytes(payload)
    result=archive_old_rollbacks(tmp_path)
    assert result['archived_rollback_copies']==2
    for index in range(2):
        with gzip.open(tmp_path/f'backup-{index}.sqlite3.gz','rb') as file:
            assert file.read()==payload+bytes([index])
    assert managed.exists()
    assert all((tmp_path/f'backup-{index}.sqlite3').exists() for index in range(2,5))


def test_one_transient_retry_but_no_retry_for_block(monkeypatch):
    async def no_delay(seconds):pass
    monkeypatch.setattr('cinema_agg.server.collector.asyncio.sleep',no_delay)
    calls=[]
    async def fetch(cinema,date):
        calls.append(cinema)
        if len(calls)==1:raise httpx.ConnectError('temporary')
        return []
    assert asyncio.run(fetch_with_retry(fetch,'elektronik',datetime.now().date()))==[]
    assert len(calls)==2
    calls.clear()
    async def blocked(cinema,date):
        calls.append(cinema)
        response=httpx.Response(403,request=httpx.Request('GET','https://example.com'))
        response.raise_for_status()
    import pytest
    with pytest.raises(httpx.HTTPStatusError):
        asyncio.run(fetch_with_retry(blocked,'elektronik',datetime.now().date()))
    assert len(calls)==1


def test_booking_time_rechecked_without_modifying_old_job(tmp_path):
    from datetime import timedelta
    from cinema_agg.server.multikino_times import reconcile_booking_times
    from cinema_agg.server.contracts import LegacyScreening
    from cinema_agg.server.schedule_changes import WARSAW
    from test_collector import setup
    path=setup(tmp_path)
    now=datetime.now(WARSAW)
    old=now+timedelta(days=1)
    new=old-timedelta(minutes=5)
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO seat_jobs (id,provider,cinema_id,provider_cinema,cinema_event,title,starts_at_ms,source_observed_ms,offset_minutes,purpose,due_at_ms,deadline_ms,state) VALUES ('changed','multikino','0052','0052','123','Film',?,?, -60,'scheduled',?,?,'done')",(int(old.timestamp()*1000),int(now.timestamp()*1000),0,0))
        db.execute("INSERT INTO seat_observations (id,job_id,attempted_at_ms,outcome,diagnostics_json) VALUES ('failed','changed',?,'invalid_data',?)",(int(now.timestamp()*1000),json.dumps({'reason':'Screening identity or start time mismatch'})))
    row=LegacyScreening(cinema_id='0052',cinema_name='Reduta',title_raw='Film',title_norm='film',starts_at=old,scraped_at=now,booking_url='https://www.multikino.pl/rezerwacja-biletow/podsumowanie/0052/HO00001234/123')
    calls=[]
    def handler(request):
        calls.append(request.url.path)
        if request.url.path.endswith('/auth/token'):return httpx.Response(200,json={})
        return httpx.Response(200,json={'result':dict(id=123,venueCode='0052',showTimeWithTimeZone=new.isoformat())})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await reconcile_booking_times(client,path,'0052',old.date(),[row])
    asyncio.run(run())
    assert row.starts_at==new
    assert len(calls)==2 and not any('/seats' in p for p in calls)
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT starts_at_ms FROM seat_jobs').fetchone()[0]==int(old.timestamp()*1000)


def test_horizon_repair_requests_only_failed_scope(tmp_path,monkeypatch):
    from datetime import timedelta
    from types import SimpleNamespace
    from cinema_agg.server import horizon
    from test_collector import setup,row
    target=datetime.now(horizon.WARSAW).date()+timedelta(days=2)
    path=setup(tmp_path,[row(cinema='kinoteka',day=str(datetime.now(horizon.WARSAW).date()))])
    issue=dict(cinema_id='elektronik',target_date=str(target),outcome='fetch_error',previous_count=0)
    state=dict(status='partial',phase='complete',started_at_ms=horizon.now_ms(),scope_issues=[issue],scopes=[dict(issue)],accepted_scopes=0)
    horizon.save_status(path,state)
    calls=[]
    async def fetch(cinema,day):
        calls.append((cinema,day))
        return [row(cinema=cinema,day=str(day),title='Recovered')]
    monkeypatch.setattr(horizon,'make_fetch',lambda *a,**k:fetch)
    monkeypatch.setattr(horizon,'importlib',SimpleNamespace(import_module=lambda name:SimpleNamespace(flock=lambda *a:None,LOCK_EX=1,LOCK_NB=2)))
    result=asyncio.run(horizon.retry_failed_scopes(path))
    assert result==dict(repaired_scopes=1,status='complete')
    assert calls==[('elektronik',target)]
    assert horizon.horizon_health(path,horizon.now_ms())['scope_issues']==[]


@pytest.mark.parametrize('offset,path,expected',[(0,'/MSI/SessionExpired.aspx',True),(-1,'/MSI/SessionExpired.aspx',False),(5,'/MSI/Other.aspx',False)])
def test_kultura_policy_requires_late_known_session_page_and_prestart_success(engine, offset,path,expected):
    from sqlalchemy import text
    from cinema_agg.server.seat_incidents import incidents
    start=NOW+600000
    with engine.begin() as db:
        for job_id,minutes,outcome in [('pre',-5,'success'),('late',offset,'data_validation_error')]:
            at=start+minutes*60000
            db.execute(text("INSERT INTO seat_jobs (id,provider,cinema_id,provider_cinema,cinema_event,title,starts_at_ms,source_observed_ms,offset_minutes,purpose,due_at_ms,deadline_ms,state) VALUES (:id,'msi_kultura','kultura','kultura','53000','Film',:start,:now,:offset,'scheduled',:at,:deadline,'done')"),dict(id=job_id,start=start,now=NOW,offset=minutes,at=at,deadline=at+120000))
            db.execute(text("INSERT INTO seat_observations (id,job_id,attempted_at_ms,finished_at_ms,outcome,available,unavailable,capacity,http_status,diagnostics_json) VALUES (:id,:id,:at,:finish,:outcome,:free,:taken,:total,200,:diagnostics)"),dict(id=job_id,at=at,finish=at+100,outcome=outcome,free=40 if job_id=='pre' else None,taken=20 if job_id=='pre' else None,total=60 if job_id=='pre' else None,diagnostics=json.dumps(dict(reason='Seat page unavailable; closure not established',path=path))))
    with engine.connect() as db:
        data=incidents(db,start+600000)
    assert data[-1]['expected_cutoff']==expected


def test_targeted_refresh_does_not_reset_full_schedule_freshness(engine,tmp_path):
    from sqlalchemy import text
    from cinema_agg.server.pilot_health import report
    with engine.begin() as db:
        db.execute(text("INSERT INTO fetch_runs (id,started_at_ms,finished_at_ms,status,planned_scopes) VALUES ('full',:old,:old,'complete',:scopes),('targeted',:now,:now,'complete',1)"),dict(old=NOW-8*3600000,now=NOW,scopes=2*len(SCHEDULE_CINEMAS)))
    data=report(tmp_path/'seats.sqlite3',NOW)
    assert data['refresh']['latest']['id']=='full'
    assert data['refresh']['last_success_at_ms']==NOW-8*3600000
    assert 'schedule_refresh_stale' in data['issues']


def test_helios_400_maintenance_has_human_cause_and_is_retryable():
    from test_helios_probe import EVENT,START
    def handler(request):
        if request.url.path.endswith('/occupancy'):
            return httpx.Response(400,json={'error':{'message':'Krótkie prace utrzymaniowe. Wróć niedługo, dziękujemy za zrozumienie'}})
        return httpx.Response(200,json=dict(id=EVENT,cinemaId=CINEMA,screeningTimeFrom='2026-10-02T21:00:00+02:00',generalAdmission=False,maxOccupancy=10))
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result=helios(client,EVENT,START)
    assert result['outcome']=='upstream_error'
    assert result['diagnostics']['provider_maintenance'] is True
    assert result['diagnostics']['reason']=='Helios reports temporary maintenance'


@pytest.mark.parametrize('status,maintenance,retry',[(503,False,True),(400,True,True),(400,False,False)])
def test_http_error_retry_only_for_server_failure_or_explicit_maintenance(engine,status,maintenance,retry):
    from cinema_agg.server.seat_pilot import plan,claim,finish
    from sqlalchemy import text
    plan(engine,NOW)
    job=claim(engine,NOW)
    finish(engine,job,dict(outcome='http_error',http_status=status,available=None,unavailable=None,capacity=None,cooldown_ms=0,diagnostics={'provider_maintenance':maintenance}),NOW+100)
    with engine.connect() as db:
        state=db.execute(text('SELECT state FROM seat_jobs WHERE id=:id'),{'id':job['id']}).scalar_one()
    assert (state=='pending')==retry


def test_saved_helios_maintenance_keeps_failure_and_explains_cause():
    from cinema_agg.server.seat_incidents import classify_saved_availability
    original=dict(provider='helios',http_status=400,outcome='upstream_error',diagnostics_json=json.dumps({'response_text':json.dumps({'error':{'message':'Krótkie prace utrzymaniowe. Wróć niedługo'}})}))
    classified=classify_saved_availability(original)
    assert classified['outcome']=='upstream_error'
    assert json.loads(classified['diagnostics_json'])['provider_maintenance'] is True
    assert 'provider_maintenance' not in json.loads(original['diagnostics_json'])


def test_partial_full_refresh_clears_only_with_published_exact_scope_repair(engine,tmp_path):
    from sqlalchemy import text
    from cinema_agg.server.pilot_health import report,refresh_explanation
    with engine.begin() as db:
        snapshot=db.execute(text('SELECT id FROM imports LIMIT 1')).scalar_one()
        db.execute(text("INSERT INTO fetch_runs (id,started_at_ms,finished_at_ms,status,planned_scopes,snapshot_id) VALUES ('full',:old,:old,'partial',:scopes,:snapshot),('repair',:now,:now,'complete',1,:snapshot)"),dict(old=NOW-8*3600000,now=NOW,snapshot=snapshot,scopes=2*len(SCHEDULE_CINEMAS)))
        for index in range(2*len(SCHEDULE_CINEMAS)):
            db.execute(text("INSERT INTO fetch_results (run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES ('full',:cinema,'2026-09-30',:outcome,3,3,1,:now)"),dict(cinema=f'c{index}',outcome='fetch_error' if index==45 else 'accepted',now=NOW-8*3600000))
        db.execute(text("INSERT INTO fetch_results (run_id,cinema_id,target_date,outcome,count,previous_count,duration_ms,observed_at_ms) VALUES ('repair','c45','2026-09-30','accepted',3,3,1,:now)"),{'now':NOW})
    data=report(tmp_path/'seats.sqlite3',NOW)
    assert data['refresh']['latest']['status']=='complete_after_repair'
    assert 'latest_refresh_failed_or_partial' not in data['issues']
    assert 'schedule_refresh_stale' in data['issues']
    assert data['refresh']['last_success_at_ms']==NOW-8*3600000
    assert 'Targeted repairs verified: 1' in '\n'.join(refresh_explanation(data))
    with engine.connect() as db:
        assert db.execute(text("SELECT outcome FROM fetch_results WHERE run_id='full' AND cinema_id='c45'")).scalar_one()=='fetch_error'
    with engine.begin() as db:
        db.execute(text("UPDATE fetch_results SET target_date='2026-10-01' WHERE run_id='repair'"))
    wrong_day=report(tmp_path/'seats.sqlite3',NOW)
    assert wrong_day['refresh']['latest']['status']=='partial'
    assert 'latest_refresh_failed_or_partial' in wrong_day['issues']


def test_capacity_calibration_keeps_original_snapshot_values_and_rejects_bad_counters():
    from scripts.audit_helios_capacity import correction
    start='2026-10-12T14:00:00+02:00'
    row=dict(id='observation',cinema_event='event',starts_at_ms=int(datetime.fromisoformat(start).timestamp()*1000),available=45,unavailable=161,capacity=206,diagnostics_json=json.dumps(dict(provider_max_occupancy=204,provider_occupied=160,provider_seats_left=46)))
    details=dict(id='event',cinemaId=CINEMA,screeningTimeFrom=start,screenId='room',maxOccupancy=204,isScreenSwapping=False,generalAdmission=False)
    result=correction(row,details,frozenset(range(207)))
    assert (result['available'],result['capacity'])==(46,207)
    saved=json.loads(result['diagnostics'])
    assert saved['capacity_correction']['original_capacity']==206
    assert row['available']==45
    row['diagnostics_json']=json.dumps(dict(provider_max_occupancy=204,provider_occupied=160,provider_seats_left=99))
    assert correction(row,details,frozenset(range(207))) is None
