"""Small bounded loopback-only API load check; never requests cinema websites."""

import argparse
import json
import statistics
import time
import urllib.error
import urllib.request
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from zoneinfo import ZoneInfo


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = urllib.request.build_opener(NoRedirect)
BASE = "http://127.0.0.1:8000"


def request(path):
    began = time.monotonic()
    try:
        response = OPENER.open(BASE + path, timeout=15)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        raw = response.read()
        return dict(
            status=response.code,
            seconds=round(time.monotonic() - began, 4),
            cache=response.headers.get("X-Cinema-Cache"),
            retry_after=response.headers.get("Retry-After"),
            bytes=len(raw),
        )


def phase(name, paths, concurrency):
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        results = list(pool.map(request, paths))
    times = sorted(r["seconds"] for r in results)
    summary = dict(
        phase=name,
        requests=len(results),
        concurrency=concurrency,
        statuses=dict(Counter(r["status"] for r in results)),
        cache=dict(Counter(r["cache"] for r in results)),
        median_seconds=round(statistics.median(times), 4),
        p95_seconds=times[min(len(times) - 1, int(0.95 * len(times)))],
        max_seconds=max(times),
        capacity_rejections_have_retry_after=all(
            r["retry_after"] == "1" for r in results if r["status"] == 503
        ),
    )
    print(json.dumps(summary), flush=True)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--concurrency", type=int, choices=range(1, 17), default=8)
    parser.add_argument(
        "--date", default=datetime.now(ZoneInfo("Europe/Warsaw")).date().isoformat()
    )
    args = parser.parse_args()
    if not 1024 <= args.port <= 65535:
        parser.error("Choose an unprivileged loopback port")
    global BASE
    BASE = f"http://127.0.0.1:{args.port}"
    from datetime import date

    args.date = date.fromisoformat(args.date).isoformat()
    common = f"/api/v1/movies?date={args.date}&limit=9"
    cold = phase("same-key burst", [common] * args.concurrency, args.concurrency)
    warm = phase("warm repeated reads", [common] * 24, args.concurrency)
    mixed = phase(
        "distinct limits",
        [
            f"/api/v1/movies?date={args.date}&limit={i + 1}"
            for i in range(args.concurrency)
        ],
        args.concurrency,
    )
    readiness = request("/health/ready")
    print(json.dumps(dict(readiness=readiness)), flush=True)
    if (
        readiness["status"] != 200
        or any(
            r["statuses"].get(code, 0)
            for r in [cold, warm, mixed]
            for code in r["statuses"]
            if code not in {200, 503}
        )
        or not all(
            r["capacity_rejections_have_retry_after"] for r in [cold, warm, mixed]
        )
        or cold["statuses"].get(200) != args.concurrency
        or warm["statuses"].get(200) != 24
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
