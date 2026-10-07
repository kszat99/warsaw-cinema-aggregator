from sqlalchemy import text
from cinema_agg.server.seat_pilot import claim, finish, plan, MINUTE
from test_seat_pilot import engine, NOW  # noqa: F401
from test_multi_cinema_pilot import add_arkadia


def result(cooldown=0):
    return dict(
        outcome="blocked" if cooldown else "success",
        available=None if cooldown else 1,
        unavailable=None if cooldown else 1,
        capacity=None if cooldown else 2,
        http_status=429 if cooldown else 200,
        cooldown_ms=cooldown,
    )


def prepare(engine):
    add_arkadia(engine)
    plan(engine, NOW)
    with engine.begin() as c:
        c.execute(
            text("UPDATE seat_jobs SET due_at_ms=:now,deadline_ms=:deadline"),
            {"now": NOW, "deadline": NOW + 2 * MINUTE},
        )


def test_groups_can_be_claimed_concurrently_but_same_group_cannot(engine):
    prepare(engine)
    city = claim(engine, NOW, dispatch_group="cinema_city")
    kino = claim(engine, NOW, dispatch_group="kinoteka")
    assert city and kino
    assert city["provider"] == "cinema_city"
    assert kino["provider"] == "kinoteka"
    assert claim(engine, NOW, dispatch_group="cinema_city") is None
    assert claim(engine, NOW, dispatch_group="kinoteka") is None
    finish(engine, city, result(), NOW + 100)
    assert claim(engine, NOW + 5099, dispatch_group="cinema_city") is None
    assert claim(engine, NOW + 5100, dispatch_group="cinema_city") is not None


def test_blocked_group_does_not_block_other_provider(engine):
    prepare(engine)
    city = claim(engine, NOW, dispatch_group="cinema_city")
    finish(engine, city, result(15 * MINUTE), NOW + 100)
    assert claim(engine, NOW + 6000, dispatch_group="cinema_city") is None
    assert claim(engine, NOW + 6000, dispatch_group="kinoteka") is not None


def test_prestart_check_has_priority_over_poststart_same_deadline(engine):
    prepare(engine)
    with engine.begin() as c:
        c.execute(
            text("UPDATE seat_jobs SET state='superseded' WHERE provider='cinema_city'")
        )
    job = claim(engine, NOW, dispatch_group="kinoteka")
    assert job["offset_minutes"] == -5


def test_novekino_group_shares_lease_and_pacing_between_venues(engine):
    plan(engine, NOW)
    with engine.begin() as c:
        for venue in ["wisla", "atlantic"]:
            c.execute(
                text(
                    "INSERT INTO seat_provider_status(provider,cooldown_until_ms,activated_at_ms) VALUES (:p,0,:now) ON CONFLICT(provider) DO NOTHING"
                ),
                {"p": "msi_" + venue, "now": NOW},
            )
            c.execute(
                text(
                    "INSERT INTO seat_jobs(id,provider,cinema_id,provider_cinema,cinema_event,title,starts_at_ms,source_observed_ms,offset_minutes,purpose,due_at_ms,deadline_ms,state) VALUES (:id,:p,:v,:v,'123','Film',:start,:now,-5,'scheduled',:now,:deadline,'pending')"
                ),
                {
                    "id": venue,
                    "p": "msi_" + venue,
                    "v": venue,
                    "start": NOW + 5 * MINUTE,
                    "now": NOW,
                    "deadline": NOW + 2 * MINUTE,
                },
            )
    job = claim(engine, NOW, dispatch_group="novekino")
    assert job
    assert claim(engine, NOW, dispatch_group="novekino") is None
    finish(engine, job, result(), NOW + 100)
    assert claim(engine, NOW + 5099, dispatch_group="novekino") is None
    assert claim(engine, NOW + 5100, dispatch_group="novekino") is not None


def test_empty_group_does_not_crash_or_claim_other_provider(engine):
    plan(engine, NOW)
    assert claim(engine, NOW, dispatch_group="novekino") is None
    assert claim(engine, NOW, dispatch_group="cinema_city") is None
    assert claim(engine, NOW, dispatch_group="kinoteka") is not None


def test_final_city_check_precedes_historical_backlog_with_earlier_deadline(engine):
    prepare(engine)
    with engine.begin() as db:
        original = dict(db.execute(text("SELECT * FROM seat_jobs WHERE provider='cinema_city' LIMIT 1")).mappings().one())
        db.execute(text("UPDATE seat_jobs SET state='superseded'"))
        for identity,offset,deadline in [('history',-60,NOW+60000),('final',10,NOW+120000),('prestart',-5,NOW+120000)]:
            values={**original,'id':identity,'cinema_event':identity,'state':'pending',
                    'offset_minutes':offset,'deadline_ms':deadline,'due_at_ms':NOW}
            columns=list(values)
            db.execute(text('INSERT INTO seat_jobs ('+','.join(columns)+') VALUES ('+
                            ','.join(':'+k for k in columns)+')'),values)
    job=claim(engine,NOW,dispatch_group='cinema_city')
    assert job['id']=='prestart'
    finish(engine,job,result(),NOW+100)
    job=claim(engine,NOW+5100,dispatch_group='cinema_city')
    assert job['id']=='final'


def test_expiring_poststart_check_precedes_newer_prestart_check(engine):
    prepare(engine)
    with engine.begin() as db:
        original = dict(db.execute(text("SELECT * FROM seat_jobs WHERE provider='cinema_city' LIMIT 1")).mappings().one())
        db.execute(text("UPDATE seat_jobs SET state='superseded'"))
        for identity, offset, deadline in [('expiring', 5, NOW+20000), ('newprestart', -5, NOW+120000)]:
            values = {**original, 'id': identity, 'cinema_event': identity, 'state': 'pending', 'offset_minutes': offset, 'deadline_ms': deadline, 'due_at_ms': NOW}
            columns = list(values)
            db.execute(text('INSERT INTO seat_jobs ('+','.join(columns)+') VALUES ('+','.join(':'+k for k in columns)+')'), values)
    assert claim(engine, NOW, dispatch_group='cinema_city')['id'] == 'expiring'


def test_multikino_venues_share_pacing_and_protect_final_window(engine):
    prepare(engine)
    with engine.begin() as db:
        original = dict(db.execute(text("SELECT * FROM seat_jobs LIMIT 1")).mappings().one())
        db.execute(text("UPDATE seat_jobs SET state='superseded'"))
        db.execute(text("INSERT INTO seat_provider_status(provider,cooldown_until_ms,activated_at_ms) VALUES ('multikino',0,:now)"), {'now': NOW})
        for identity, venue, offset, deadline in [('history', '0024', -60, NOW+60000), ('final', '0025', 5, NOW+120000), ('prestart', '0052', -5, NOW+120000)]:
            values = {**original, 'id': identity, 'provider': 'multikino', 'cinema_id': venue, 'provider_cinema': venue, 'cinema_event': identity, 'state': 'pending', 'offset_minutes': offset, 'deadline_ms': deadline, 'due_at_ms': NOW}
            columns = list(values)
            db.execute(text('INSERT INTO seat_jobs ('+','.join(columns)+') VALUES ('+','.join(':'+k for k in columns)+')'), values)
    job = claim(engine, NOW, dispatch_group='multikino')
    assert job['id'] == 'prestart'
    assert claim(engine, NOW, dispatch_group='multikino') is None
    finish(engine, job, result(), NOW+100)
    assert claim(engine, NOW+2099, dispatch_group='multikino') is None
    job = claim(engine, NOW+2100, dispatch_group='multikino')
    assert job['id'] == 'final'


def test_multikino_simultaneous_burst_finishes_within_deadlines(engine):
    prepare(engine)
    with engine.begin() as db:
        original = dict(db.execute(text("SELECT * FROM seat_jobs LIMIT 1")).mappings().one())
        db.execute(text("UPDATE seat_jobs SET state='superseded'"))
        db.execute(text("INSERT INTO seat_provider_status(provider,cooldown_until_ms,activated_at_ms) VALUES ('multikino',0,:now)"), {'now': NOW})
        for i in range(27):
            values = {**original, 'id': f'burst-{i}', 'provider': 'multikino',
                      'cinema_id': '0040', 'provider_cinema': '0040',
                      'cinema_event': str(i), 'state': 'pending',
                      'offset_minutes': -5, 'due_at_ms': NOW,
                      'deadline_ms': NOW+120000}
            columns = list(values)
            db.execute(text('INSERT INTO seat_jobs ('+','.join(columns)+') VALUES ('+','.join(':'+k for k in columns)+')'), values)
    now = NOW
    for _ in range(27):
        job = claim(engine, now, dispatch_group='multikino')
        assert job is not None
        assert claim(engine, now, dispatch_group='multikino') is None
        assert finish(engine, job, result(), now+1000)
        assert claim(engine, now+2999, dispatch_group='multikino') is None
        now += 4000  # request, spacing, conservatively one dispatch tick
    with engine.connect() as db:
        assert db.execute(text("SELECT count(*) FROM seat_jobs WHERE provider='multikino' AND state='done'")).scalar_one() == 27
    assert now < NOW+120000
