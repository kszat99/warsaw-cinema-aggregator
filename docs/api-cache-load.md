# API cache and bounded load verification

Movie API caches only sanitized public response bytes in RAM. No Redis, extra
service, schema migration, provider/TMDB call or cloud request is required.
Ten-second reuse is bounded by 64 entries, 16 MiB total and four MiB per entry.
Schema/publication/enrichment validation precedes every hit; build completion
revalidates the same context. Expired snapshots and grouping conflicts retain
404/409 semantics. No errors or mixed-revision responses are stored.

Tests cover expiry/LRU/size bounds, identical-request coalescing, two builders,
queued distinct keys, bounded admission timeout, cleanup after errors, changed
context bypass, enrichment invalidation, expiry invalidation, missing DB and
read-only requests. Load driver scripts/check_api_load.py is loopback-only,
concurrency capped at 16, and requests limited to three small phases. It makes
no cinema requests. HTTP requests timeout after 15 seconds; rejected capacity
returns an explicit retry header. Shadow helper servers are shut down afterward.

Shadow production-copy result with concurrency eight:
- Same cold key: 8/8 HTTP200, one MISS and seven COALESCED; median 1.8164s.
- Warm: 24/24 HTTP200/HIT; median 0.2821s, p95 0.5096s.
- Distinct cold keys: 8/8 HTTP200/MISS, queued behind two builders; median 6.2556s,
  slowest 10.202s. Readiness remained HTTP200 (0.0062s).
- Whole database SHA256 unchanged. Initial immediate-rejection admission was
  replaced with a bounded queue before production deployment.

This validates a modest burst, not unlimited public capacity. Initial loads can
still be slow when every visitor chooses a different uncached query. Before
frontend/public rollout, implement bounded retry/loading states and keep date
filters as the normal view. Admission exhaustion must not be displayed as sold-out
or failed cinema collection. Cache counts reset on API restart and are not a
durable analytics database. Availability/identity decisions are not cached outside
the bounded public-response lifetime.

Reproduce a small loopback check using the deployed helper script with
--concurrency 8. Use --port only for a private shadow API. A phase called same-key
burst is only cold if its URL is absent from the current cache; inspect the
MISS/COALESCED/HIT headers instead of assuming a cache reset. Do not reset a
production service simply to manufacture a cold benchmark.


## Live verification

Guarded deployment October 12 at 19:02:43 CEST took 9.53 seconds; schema remains
0017. All 92 installed Python assets match the wheel. No failed systemd units.
Live concurrency-eight result:
- Same cold key: 8/8 HTTP200, one MISS/seven COALESCED; median 2.029s.
- Warm: 24/24 HTTP200/HIT; median 0.3417s, p95 0.5899s.
- Distinct cold queries: 8/8 HTTP200/MISS; median 7.5276s, slowest 11.5466s.
- Readiness HTTP200 in 0.0055s. Cache resident bytes after test 2,494,409;
  no active builders/waiters or capacity rejections.

Missed-job count unchanged and no overdue jobs before/after the burst. Worker
heartbeat age 0.314s before / 0.041s after. No observations were due/committed in
that initial interval, so this is not proof of write throughput during the burst.
A later warm burst with a real seat job in flight returned 64/64 HTTP200/HIT,
slowest 0.770s, no added misses/overdue jobs; that job did not finish within the
short measured interval. Separately, a concurrent-writer integration regression
completed 20 SQLite transactions alongside 32 cached API reads, all HTTP200.
No fake jobs/observations or test writes were inserted into production.

Final health: worker heartbeat under one second, zero notification backlog or
failed delivery, no new service issue. Existing seat incident/history warnings
remain separate. API memory peak approximately 176 MiB, below its 256 MiB guard.
474 tests cover this slice, strict types/lint, source secret scan and clean wheel
installation/import verification. This is evidence for modest bursts on this VPS;
retain bounded retry/loading states and revisit limits under actual public usage.
