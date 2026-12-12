#!/usr/bin/env python3
"""Root-only reviewed wheel update; never terminate an in-progress oneshot."""

import argparse
import json
import os
import shutil
import sqlite3
import subprocess
import time
import urllib.request
from contextlib import closing
from pathlib import Path

DATABASE = Path("/var/lib/cinema-pilot/cinema.sqlite3")
PYTHON = "/opt/cinema-pilot/.venv/bin/python"
UNITS = (
    "cinema-pilot-refresh",
    "cinema-horizon",
    "cinema-horizon-retry",
    "cinema-film-enrichment",
    "cinema-film-ratings",
    "cinema-ticket-prices",
    "cinema-discovery",
    "cinema-pilot-alerts",
    "cinema-pilot-heartbeat",
    "cinema-pilot-backup",
    "cinema-offsite-backup",
    "cinema-snapshot-retention",
)
BUSY_STATES = {"activating", "active", "deactivating", "reloading"}
TABLES = (
    "imports",
    "screenings",
    "seat_jobs",
    "seat_observations",
    "screening_films",
    "film_payloads",
)


def counts(path):
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        return {
            table: db.execute("SELECT count(*) FROM " + table).fetchone()[0]
            for table in TABLES
        }


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True)


def state(unit):
    return command(
        "systemctl", "show", unit, "--property=ActiveState", "--value"
    ).stdout.strip()


def wait_idle(units, timeout=60):
    deadline = time.monotonic() + timeout
    while any(state(unit) in BUSY_STATES for unit in units):
        if time.monotonic() >= deadline:
            raise RuntimeError("An operation is still running; deployment postponed")
        time.sleep(0.5)


def window_safe():
    now = int(time.time() * 1000)
    with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        running = db.execute(
            "SELECT count(*) FROM seat_jobs WHERE state='running'"
        ).fetchone()[0]
        due = db.execute(
            "SELECT min(coalesce(retry_at_ms,due_at_ms)) FROM seat_jobs WHERE state='pending' AND deadline_ms>=?",
            (now,),
        ).fetchone()[0]
        return running == 0 and (due is None or due - now > 60_000)


def ready():
    deadline = time.monotonic() + 20
    while True:
        try:
            with urllib.request.urlopen(
                "http://127.0.0.1:8000/health/ready", timeout=2
            ) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        if time.monotonic() >= deadline:
            raise RuntimeError("API did not become ready")
        time.sleep(0.25)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path, required=True)
    parser.add_argument("--rollback-wheel", type=Path, required=True)
    args = parser.parse_args()
    if os.geteuid() != 0:
        raise RuntimeError("Run as root")
    incoming, previous = args.wheel.resolve(), args.rollback_wheel.resolve()
    if not all(p.is_file() and p.suffix == ".whl" for p in (incoming, previous)):
        raise RuntimeError("Both reviewed wheels are required")
    timers = [u + ".timer" for u in UNITS if state(u + ".timer") == "active"]
    stopped = False
    backup = None
    backup_ready = False
    started = time.monotonic()
    try:
        if timers:
            command("systemctl", "stop", *timers)
        # A oneshot executing ExecStart is activating, not active. Wait, don't stop.
        wait_idle([u + ".service" for u in UNITS])
        if not window_safe():
            raise RuntimeError(
                "No 60-second quiet seat-check window; deployment postponed"
            )
        command("systemctl", "stop", "cinema-seat-pilot.service", "cinema-api.service")
        stopped = True
        backup = (
            DATABASE.parent
            / "backups"
            / (
                "backup-pre-update-"
                + time.strftime("%Y%m%dT%H%M%S", time.gmtime())
                + ".sqlite3"
            )
        )
        with closing(sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(backup)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise RuntimeError("Rollback backup integrity failed")
        backup_ready = True
        backup.chmod(0o600)
        shutil.chown(backup, user="cinema-pilot", group="cinema-pilot")
        command(
            PYTHON,
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--force-reinstall",
            str(incoming),
        )
        command(
            "runuser",
            "-u",
            "cinema-pilot",
            "--",
            PYTHON,
            "-m",
            "cinema_agg.server.data",
            "--database",
            str(DATABASE),
            "migrate",
        )
        if counts(DATABASE) != counts(backup):
            raise RuntimeError("Migration changed historical table counts")
        command("systemctl", "start", "cinema-api.service")
        ready()
        command("systemctl", "start", "cinema-seat-pilot.service")
    except BaseException:
        if stopped:
            command(
                "systemctl", "stop", "cinema-seat-pilot.service", "cinema-api.service"
            )
            if backup_ready:
                # If workers restarted and may have written new observations, keep
                # the new database for investigation instead of silently erasing them.
                with closing(
                    sqlite3.connect(DATABASE.as_uri() + "?mode=ro", uri=True)
                ) as live:
                    with closing(
                        sqlite3.connect(backup.as_uri() + "?mode=ro", uri=True)
                    ) as prior:
                        count = "SELECT count(*) FROM seat_observations"
                        if (
                            live.execute(count).fetchone()
                            != prior.execute(count).fetchone()
                        ):
                            raise RuntimeError(
                                "New observations exist; retain DB and inspect before rollback"
                            )
                command(
                    PYTHON,
                    "-m",
                    "pip",
                    "install",
                    "--no-deps",
                    "--force-reinstall",
                    str(previous),
                )
                shutil.copyfile(backup, DATABASE)
                shutil.chown(DATABASE, user="cinema-pilot", group="cinema-pilot")
            command(
                "systemctl", "start", "cinema-api.service", "cinema-seat-pilot.service"
            )
        raise
    finally:
        if timers:
            command("systemctl", "start", *timers)
    # Real evaluation, not a fabricated heartbeat success. With timers restored,
    # systemd coalesces any concurrent start for the same service.
    command("systemctl", "start", "cinema-pilot-alerts.service")
    command("systemctl", "start", "cinema-pilot-heartbeat.service")
    print(
        json.dumps(
            {
                "event": "update_verified",
                "seconds": round(time.monotonic() - started, 2),
                "rollback_backup": str(backup),
            }
        )
    )


if __name__ == "__main__":
    main()
