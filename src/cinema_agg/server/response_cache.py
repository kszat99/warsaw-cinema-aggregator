"""Bounded public JSON cache with single-flight builds and fresh DB validation."""

import hashlib
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable
from dataclasses import dataclass
from threading import Condition

from sqlalchemy import Engine, text

from .database import require_schema
from .repository import SnapshotNotFound


class CacheBusy(Exception):
    """Cold request capacity exhausted; caller may retry without causing a stampede."""


def context(engine: Engine, pinned: str | None) -> tuple[str | None, str]:
    with engine.connect() as db:
        require_schema(db)
        snapshot = db.execute(
            text(
                "SELECT id FROM imports WHERE id NOT IN "
                "(SELECT snapshot_id FROM snapshot_expirations) "
                + ("AND id=:id " if pinned else "")
                + "ORDER BY generated_at_ms DESC LIMIT 1"
            ),
            {"id": pinned},
        ).scalar_one_or_none()
        if pinned and snapshot is None:
            raise SnapshotNotFound
        rows = list(
            db.execute(
                text(
                    "SELECT ordinal,film_id,payload_id,enriched_at_ms "
                    "FROM screening_films "
                    "WHERE snapshot_id=:id ORDER BY ordinal"
                ),
                {"id": snapshot},
            ).tuples()
        )
        run = db.execute(
            text(
                "SELECT id,status,finished_at_ms,snapshot_id FROM fetch_runs "
                + ("WHERE snapshot_id=:id " if pinned else "")
                + "ORDER BY started_at_ms DESC LIMIT 1"
            ),
            {"id": snapshot},
        ).first()
    # Hash after releasing SQLite reads. Metadata edits invalidate grouping/search.
    digest = hashlib.sha256(
        repr((rows, tuple(run) if run else None)).encode()
    ).hexdigest()
    return snapshot, digest


@dataclass(frozen=True)
class Entry:
    body: bytes
    started: float


class ResponseCache:
    def __init__(
        self,
        *,
        ttl: float = 10,
        max_bytes: int = 16 * 1024**2,
        max_entries: int = 64,
        max_entry_bytes: int = 4 * 1024**2,
        clock: Callable[[], float] = time.monotonic,
        wait_seconds: float = 10,
    ) -> None:
        self.ttl, self.max_bytes, self.max_entries, self.max_entry_bytes = (
            ttl,
            max_bytes,
            max_entries,
            max_entry_bytes,
        )
        self.wait_seconds = wait_seconds
        self.waiters = 0
        self.clock = clock
        self.condition = Condition()
        self.entries: OrderedDict[Hashable, Entry] = OrderedDict()
        self.building: set[Hashable] = set()
        self.bytes = 0
        self.counters = dict(
            hits=0, misses=0, coalesced=0, evictions=0, bypassed=0, busy=0
        )

    def stats(self) -> dict[str, int | float]:
        with self.condition:
            return {
                **self.counters,
                "entries": len(self.entries),
                "bytes": self.bytes,
                "builders": len(self.building),
                "waiters": self.waiters,
                "ttl_seconds": self.ttl,
            }

    def _drop(self, key: Hashable) -> None:
        self.bytes -= len(self.entries.pop(key).body)

    def get(
        self, key: Hashable, build: Callable[[], bytes], still_valid: Callable[[], bool]
    ) -> tuple[bytes, str, int]:
        waited = False
        deadline = time.monotonic() + self.wait_seconds
        with self.condition:
            while True:
                now = self.clock()
                for expired in [
                    k for k, v in self.entries.items() if now - v.started >= self.ttl
                ]:
                    self._drop(expired)
                if key in self.entries:
                    entry = self.entries[key]
                    self.entries.move_to_end(key)
                    self.counters["coalesced" if waited else "hits"] += 1
                    return (
                        entry.body,
                        "COALESCED" if waited else "HIT",
                        int(now - entry.started),
                    )
                if waited and time.monotonic() >= deadline:
                    self.counters["busy"] += 1
                    raise CacheBusy
                if key not in self.building and len(self.building) < 2:
                    self.building.add(key)
                    self.counters["misses"] += 1
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0 or self.waiters >= 16:
                    self.counters["busy"] += 1
                    raise CacheBusy
                waited = True
                self.waiters += 1
                try:
                    self.condition.wait(remaining)
                finally:
                    self.waiters -= 1
        started = self.clock()
        try:
            body = build()  # No cache/SQLite lock held while rendering.
            valid = still_valid()
            with self.condition:
                if (
                    not valid
                    or len(body) > min(self.max_entry_bytes, self.max_bytes)
                    or self.clock() - started >= self.ttl
                ):
                    self.counters["bypassed"] += 1
                    return body, "BYPASS", int(self.clock() - started)
                while self.entries and (
                    len(self.entries) >= self.max_entries
                    or self.bytes + len(body) > self.max_bytes
                ):
                    self._drop(next(iter(self.entries)))
                    self.counters["evictions"] += 1
                self.entries[key] = Entry(body, started)
                self.bytes += len(body)
                return body, "MISS", int(self.clock() - started)
        finally:
            with self.condition:
                self.building.remove(key)
                self.condition.notify_all()
