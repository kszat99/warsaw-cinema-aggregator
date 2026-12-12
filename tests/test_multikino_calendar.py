import asyncio
from datetime import date, datetime, timedelta

import httpx
import pytest

from cinema_agg.adapters.multikino import MultikinoAdapter
from cinema_agg.server.collector import make_fetch
from test_collector import row


def test_overnight_screenings_keep_calendar_date_and_reuse_previous_feed(monkeypatch):
    calls = []
    delays = []
    target = date(2026, 12, 15)

    async def source(self, day, client):
        calls.append(day)
        noon = row(cinema="0040", day=str(day), title="Noon")
        noon.starts_at = datetime.fromisoformat(f"{day}T12:00:00+01:00")
        midnight = row(cinema="0040", day=str(day), title="Premiere")
        midnight.starts_at = datetime.fromisoformat(f"{day + timedelta(days=1)}T00:05:00+01:00")
        return [noon, midnight]

    async def wait(seconds):
        delays.append(seconds)

    monkeypatch.setattr(MultikinoAdapter, "fetch_screenings", source)
    monkeypatch.setattr("cinema_agg.server.collector.asyncio.sleep", wait)

    async def run():
        async with httpx.AsyncClient() as client:
            fetch = make_fetch(client)
            first = await fetch("0040", target)
            second = await fetch("0040", target + timedelta(days=1))
            return first, second

    first, second = asyncio.run(run())
    assert [r.starts_at.hour for r in first] == [0, 12]
    assert [r.starts_at.date() for r in first] == [target, target]
    assert [r.starts_at.date() for r in second] == [target + timedelta(days=1)] * 2
    assert calls == [target - timedelta(days=1), target, target + timedelta(days=1)]
    assert delays == [45]


@pytest.mark.parametrize("wrong_cinema,extra_days,hour", [
    ("0013", 0, 12),
    ("0040", 2, 0),
    ("0040", 1, 10),
])
def test_unexpected_multikino_scope_is_rejected(monkeypatch, wrong_cinema, extra_days, hour):
    async def source(self, day, client):
        item = row(cinema=wrong_cinema)
        item.starts_at = datetime.combine(day + timedelta(days=extra_days), datetime.min.time()).replace(hour=hour)
        return [item]

    monkeypatch.setattr(MultikinoAdapter, "fetch_screenings", source)

    async def run():
        async with httpx.AsyncClient() as client:
            return await make_fetch(client)("0040", date(2026, 12, 15))

    with pytest.raises(ValueError, match="unexpected cinema/day"):
        asyncio.run(run())
