import asyncio
import sqlite3
from datetime import date

import httpx
import pytest

from cinema_agg.server.collector import collect
from cinema_agg.server.wisla_probe import ORIGIN, parse, request
from test_collector import row, setup


def test_unknown_empty_without_history_does_not_fail_other_updates(tmp_path):
    path = setup(tmp_path)

    async def fetch(cinema, target):
        return [row()] if cinema == "example" else []

    result = asyncio.run(collect(path, ["example", "new"], [date(2026, 9, 29)], fetch, delay_seconds=0))
    assert result["status"] == "complete"
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT outcome FROM fetch_results WHERE cinema_id='new'").fetchone()[0] == "empty_unconfirmed"


@pytest.mark.parametrize("controls,expected", [(4, "success"), (5, "reject")])
def test_small_counter_drift_needs_independent_capacity(controls, expected):
    body = 'Miejsc łącznie: 120 Dostępnych miejsc: 2<input id="SeatCount" value="120">'
    body += ''.join(f'<input type="checkbox" id="seatCheckbox{i}">' for i in range(controls))
    response = httpx.Response(200, text=body, request=httpx.Request("GET", ORIGIN + "/MSI/OrderTickets.aspx"))
    if expected == "reject":
        with pytest.raises(ValueError):
            parse(response)
    else:
        result = parse(response)
        assert result["available"] == 2
        assert result["diagnostics"]["available_controls"] == 4


def test_three_same_host_redirects_work_but_loops_remain_bounded():
    calls = []

    def handler(req):
        calls.append(req)
        step = int(req.url.params.get("step", "0"))
        return httpx.Response(302, headers={"Location": f"/MSI/OrderTickets.aspx?step={step+1}"}) if step < 3 else httpx.Response(200)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        assert request(client, "GET", ORIGIN + "/MSI/Default.aspx").status_code == 200
    assert len(calls) == 4
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(302, headers={"Location": "/MSI/Default.aspx"}))) as client:
        with pytest.raises(ValueError, match="Redirect limit"):
            request(client, "GET", ORIGIN + "/MSI/Default.aspx")
