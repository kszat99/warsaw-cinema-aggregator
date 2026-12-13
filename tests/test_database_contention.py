import sqlite3
import threading
import time
import json
from sqlalchemy import event, text
from cinema_agg.server.database import database_engine, migrate
from cinema_agg.server.seat_pilot import latest_snapshot_id
from cinema_agg.server import database


def test_reschedule_lookup_uses_pending_event_index(tmp_path):
    path = tmp_path / "db.sqlite3"
    migrate(path)
    with sqlite3.connect(path) as db:
        query = db.execute(
            "EXPLAIN QUERY PLAN UPDATE seat_jobs SET state='superseded' "
            "WHERE cinema_event=? AND provider_cinema=? AND starts_at_ms != ? "
            "AND state='pending' AND provider != 'amondo'",
            ('event', 'cinema', 123),
        ).fetchall()
        assert any('ix_seat_pending_event' in row[3] for row in query)


def test_timing_includes_commit_wait_without_sql_or_path(tmp_path, caplog):
    path = tmp_path / "private-database.sqlite3"
    migrate(path)
    reader = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    reader.execute("BEGIN")
    reader.execute("SELECT heartbeat_ms FROM seat_worker_status").fetchall()
    engine = database_engine(path, readonly=False)

    def release_reader():
        time.sleep(0.35)
        reader.execute("ROLLBACK")

    thread = threading.Thread(target=release_reader)
    thread.start()
    try:
        with engine.begin() as connection:
            connection.execute(text("UPDATE seat_worker_status SET heartbeat_ms=987 WHERE id=1"))
        events = [json.loads(r.message) for r in caplog.records
                  if r.message.startswith('{"event":')]
        finished = next(e for e in events if e['event'] == 'database_transaction_finished')
        assert finished['ending'] == 'commit'
        assert finished['duration_ms'] >= 250
        assert finished['mode'] == 'write'
        assert finished['pid'] > 0
        assert 'private-database' not in caplog.text
        assert 'UPDATE seat_worker_status' not in caplog.text
    finally:
        thread.join()
        reader.close()
        engine.dispose()


def test_exhausted_lock_logs_acquisition_failure(tmp_path, monkeypatch, caplog):
    import pytest
    from sqlalchemy.exc import OperationalError
    path = tmp_path / "db.sqlite3"
    migrate(path)
    monkeypatch.setattr(database, 'BUSY_TIMEOUT_MS', 10)
    blocker = sqlite3.connect(path, isolation_level=None)
    blocker.execute('BEGIN IMMEDIATE')
    engine = database_engine(path, readonly=False)
    try:
        with pytest.raises(OperationalError):
            with engine.begin():
                pass
        events = [json.loads(r.message) for r in caplog.records
                  if r.message.startswith('{"event":')]
        assert any(e['event'] == 'database_lock_failed' and e['mode'] == 'write'
                   for e in events)
    finally:
        blocker.execute('ROLLBACK')
        blocker.close()
        engine.dispose()


def test_connection_setup_retries_exclusive_lock(tmp_path, monkeypatch):
    path = tmp_path / "db.sqlite3"
    migrate(path)
    monkeypatch.setattr(database, 'BUSY_TIMEOUT_MS', 25)
    blocker = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    original_connect = sqlite3.connect
    waits = []

    class LockedJournalConnection(sqlite3.Connection):
        def execute(self, sql, *args, **kwargs):
            if sql == 'PRAGMA journal_mode':
                super().execute('SELECT id FROM seat_worker_status')
            return super().execute(sql, *args, **kwargs)

    def connect_with_lock(*args, **kwargs):
        connection = original_connect(*args, factory=LockedJournalConnection, **kwargs)
        blocker.execute('BEGIN EXCLUSIVE')
        return connection

    logger = database.logging.getLogger(database.__name__)
    original_warning = logger.warning

    def release_on_retry(message, *args, **kwargs):
        # Slow commits also log a warning, with no retry argument.
        if message.startswith("database_connection_lock_wait "):
            waits.append((message, args[0]))
            blocker.execute('ROLLBACK')
        original_warning(message, *args, **kwargs)

    monkeypatch.setattr(database.sqlite3, 'connect', connect_with_lock)
    monkeypatch.setattr(logger, 'warning', release_on_retry)
    engine = database_engine(path, readonly=False)
    try:
        with engine.begin() as connection:
            connection.execute(text('UPDATE seat_worker_status SET heartbeat_ms=456 WHERE id=1'))
        assert len(waits) == 1 and waits[0][1] == 1
        assert 'database_connection_lock_wait' in waits[0][0]
        assert blocker.execute('SELECT heartbeat_ms FROM seat_worker_status').fetchone()[0] == 456
    finally:
        blocker.close()
        engine.dispose()


def test_write_acquisition_retries_after_temporary_lock(tmp_path):
    path = tmp_path / "db.sqlite3"
    migrate(path)
    blocker = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    engine = database_engine(path, readonly=False)

    @event.listens_for(engine, "connect")
    def short_wait(connection, record):
        connection.execute("PRAGMA busy_timeout=25")

    def release():
        time.sleep(0.04)
        blocker.execute("ROLLBACK")

    thread = threading.Thread(target=release)
    thread.start()
    try:
        with engine.begin() as connection:
            connection.execute(
                text("UPDATE seat_worker_status SET heartbeat_ms=123 WHERE id=1")
            )
        assert (
            blocker.execute("SELECT heartbeat_ms FROM seat_worker_status").fetchone()[0]
            == 123
        )
    finally:
        thread.join()
        blocker.close()
        engine.dispose()


def test_snapshot_poll_does_not_acquire_writer_lock(tmp_path):
    path = tmp_path / "db.sqlite3"
    migrate(path)
    blocker = sqlite3.connect(path, isolation_level=None)
    blocker.execute("BEGIN IMMEDIATE")
    engine = database_engine(path, readonly=False)
    try:
        assert latest_snapshot_id(engine) is None
    finally:
        blocker.execute("ROLLBACK")
        blocker.close()
        engine.dispose()
