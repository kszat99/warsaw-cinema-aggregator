"""Audit only this release's provisional counts; retain original numbers on correction."""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import httpx
from sqlalchemy import text

from cinema_agg.server.database import database_engine
from cinema_agg.server.helios_probe import API, CINEMA, physical_layout


def correction(row, details, layout):
    diagnostic = json.loads(row["diagnostics_json"] or "{}")
    if diagnostic.get("layout_verified") or layout is None:
        return None
    if details["id"] != row["cinema_event"] or details["cinemaId"] != CINEMA:
        return None
    start = datetime.fromisoformat(details["screeningTimeFrom"])
    if start.tzinfo is None or int(start.timestamp() * 1000) != row["starts_at_ms"]:
        return None
    if (
        details.get("isScreenSwapping") is True
        or details.get("generalAdmission") is not False
    ):
        return None
    if diagnostic.get("provider_max_occupancy") != details["maxOccupancy"]:
        return None
    cap = len(layout)
    taken = row["unavailable"]
    occupied = diagnostic.get("provider_occupied")
    left = diagnostic.get("provider_seats_left")
    if type(occupied) is not int or type(left) is not int or not 0 <= taken <= cap:
        return None
    if not cap - taken <= left <= cap - occupied:
        return None
    if cap == row["capacity"]:
        return None
    diagnostic.update(
        layout_verified=True,
        layout_screen_id=details["screenId"],
        layout_capacity_adjustment=cap - details["maxOccupancy"],
    )
    diagnostic["capacity_correction"] = dict(
        original_available=row["available"],
        original_unavailable=taken,
        original_capacity=row["capacity"],
        corrected_at_ms=int(time.time() * 1000),
        reason="Physical layout verified; original bookable-capacity inference replaced",
    )
    return dict(
        id=row["id"],
        old_available=row["available"],
        old_capacity=row["capacity"],
        capacity=cap,
        available=cap - taken,
        diagnostics=json.dumps(diagnostic),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--since-ms", type=int, required=True)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    reader = database_engine(args.database, readonly=True)
    with reader.connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                text(
                    "SELECT o.id,o.available,o.unavailable,o.capacity,o.diagnostics_json,j.cinema_event,j.starts_at_ms FROM seat_observations o JOIN seat_jobs j ON j.id=o.job_id WHERE j.provider='helios' AND o.outcome='success' AND o.attempted_at_ms>=:since AND json_extract(o.diagnostics_json,'$.layout_verified') IS NOT 1"
                ),
                {"since": args.since_ms},
            ).mappings()
        ]
    reader.dispose()
    grouped = {}
    for row in rows:
        grouped.setdefault((row["cinema_event"], row["starts_at_ms"]), []).append(row)
    changes = []
    skipped = 0
    with httpx.Client(timeout=20) as client:

        def get(path):
            response = client.get(API + path, follow_redirects=False)
            response.raise_for_status()
            return response.json()

        for index, ((event, start), records) in enumerate(grouped.items()):
            if index:
                time.sleep(5)
            details = get("/screening/" + event)
            layout = physical_layout(get, details, event)
            for row in records:
                change = correction(row, details, layout)
                if change:
                    changes.append(change)
                else:
                    skipped += 1
    updated = 0
    if args.apply:
        engine = database_engine(args.database, readonly=False)
        with engine.begin() as db:
            for change in changes:
                result = db.execute(
                    text(
                        "UPDATE seat_observations SET available=:available,capacity=:capacity,diagnostics_json=:diagnostics WHERE id=:id AND outcome='success' AND available=:old_available AND capacity=:old_capacity"
                    ),
                    change,
                )
                updated += result.rowcount
        engine.dispose()
    print(
        json.dumps(
            dict(
                examined=len(rows),
                proposed_corrections=len(changes),
                updated=updated,
                skipped_or_unchanged=skipped,
                original_values_retained=True,
            )
        )
    )


if __name__ == "__main__":
    main()
