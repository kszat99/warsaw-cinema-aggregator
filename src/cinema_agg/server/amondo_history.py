"""Recover only an exact Amondo identity previously validated by a seat probe."""

import json
import re
from collections.abc import Mapping
from typing import Any

from sqlalchemy import Engine, text


def verified_event_id(engine: Engine, job: Mapping[str, Any]) -> str | None:
    if (
        job.get("provider") != "amondo"
        or job.get("cinema_id") != "amondo"
        or job.get("provider_cinema") != "1772"
    ):
        return None
    # This read finishes before provider requests; no connection crosses network I/O.
    with engine.connect() as db:
        rows = (
            db.execute(
                text(
                    "SELECT o.diagnostics_json FROM seat_jobs j "
                    "JOIN seat_observations o ON o.job_id=j.id "
                    "WHERE j.provider='amondo' AND j.cinema_id='amondo' "
                    "AND j.provider_cinema='1772' AND j.cinema_event=:show "
                    "AND j.starts_at_ms=:start AND o.outcome='success' "
                    "ORDER BY o.attempted_at_ms DESC LIMIT 33"
                ),
                {"show": str(job["cinema_event"]), "start": job["starts_at_ms"]},
            )
            .scalars()
            .all()
        )
    if not rows or len(rows) >= 33:
        return None  # Do not conceal conflicting older evidence beyond the read cap.
    identities = set()
    for raw in rows:
        try:
            details = json.loads(raw or "{}")
        except (TypeError, ValueError):
            return None
        if not isinstance(details, dict) or details.get("phase") != "seat_map":
            return None
        identity = details.get("event_id")
        if not isinstance(identity, str) or not re.fullmatch(r"[0-9]{1,12}", identity):
            return None
        identities.add(identity)
    return identities.pop() if len(identities) == 1 else None
