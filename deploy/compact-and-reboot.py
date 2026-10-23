#!/usr/bin/env python3
"""Planned root maintenance: verified backup, offline compaction, then reboot."""

import json
import os
import shutil
import sqlite3
import subprocess
import time
from contextlib import closing
from pathlib import Path

DATABASE = Path('/var/lib/cinema-pilot/cinema.sqlite3')
UNITS = ('cinema-pilot-refresh', 'cinema-horizon', 'cinema-film-enrichment',
         'cinema-pilot-alerts', 'cinema-pilot-heartbeat', 'cinema-pilot-backup',
         'cinema-offsite-backup', 'cinema-snapshot-retention')


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def state(unit):
    return command('systemctl', 'show', unit, '-p', 'ActiveState', '--value')


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Root is required')
    timers = [u + '.timer' for u in UNITS if state(u + '.timer') == 'active']
    stopped = rebooting = False
    try:
        command('systemctl', 'stop', *timers)
        if any(state(u + '.service') in {'active', 'activating', 'deactivating', 'reloading'} for u in UNITS):
            raise RuntimeError('An operation is running; maintenance postponed')
        with closing(sqlite3.connect(DATABASE.as_uri() + '?mode=ro', uri=True)) as db:
            now = int(time.time() * 1000)
            running = db.execute("SELECT count(*) FROM seat_jobs WHERE state='running'").fetchone()[0]
            due = db.execute("SELECT min(coalesce(retry_at_ms,due_at_ms)) FROM seat_jobs WHERE state='pending' AND deadline_ms>=?", (now,)).fetchone()[0]
            if running or (due is not None and due - now < 180000):
                raise RuntimeError('No three-minute quiet window; maintenance postponed')
        for unit in ['cinema-api.service', 'cinema-seat-pilot.service']:
            if command('systemctl', 'is-enabled', unit) != 'enabled':
                raise RuntimeError('Application boot startup not enabled')
        command('systemctl', 'stop', 'cinema-seat-pilot.service', 'cinema-api.service')
        stopped = True
        backup = DATABASE.parent / 'backups' / ('backup-pre-compaction-' + time.strftime('%Y%m%dT%H%M%S', time.gmtime()) + '.sqlite3')
        with backup.open('xb'):
            pass
        backup.chmod(0o600)
        shutil.chown(backup, user='cinema-pilot', group='cinema-pilot')
        with closing(sqlite3.connect(DATABASE)) as live:
            tables = [r[0] for r in live.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
            def counts():
                return {t: live.execute('SELECT count(*) FROM "' + t.replace('"', '""') + '"').fetchone()[0] for t in tables}
            before = counts()
            with closing(sqlite3.connect(backup)) as saved:
                live.backup(saved)
                if saved.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                    raise RuntimeError('Pre-maintenance backup failed integrity')
            size = DATABASE.stat().st_size
            live.execute('VACUUM')
            if live.execute('PRAGMA integrity_check').fetchall() != [('ok',)] or live.execute('PRAGMA foreign_key_check').fetchall() or counts() != before:
                raise RuntimeError('Compaction validation failed; inspect backup before resuming')
        Path('/etc/needrestart/conf.d/99-cinema-maintenance.conf').unlink(missing_ok=True)
        print(json.dumps({'event': 'offline_compaction_verified_rebooting', 'before_bytes': size, 'after_bytes': DATABASE.stat().st_size, 'backup': str(backup), 'counts': before}), flush=True)
        command('systemctl', 'reboot')
        rebooting = True
    finally:
        if not rebooting:
            if stopped:
                command('systemctl', 'start', 'cinema-api.service', 'cinema-seat-pilot.service')
            if timers:
                command('systemctl', 'start', *timers)


if __name__ == '__main__':
    main()
