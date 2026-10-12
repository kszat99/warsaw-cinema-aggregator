# Grouped movie API verification

Implementation: GET /api/v1/movies; no schema migration. Pagination units are
complete movie/version groups. Ukrainian groups are separate from standard ones;
original screening language, title and tags are preserved. Film metadata appears
at group level, with source-specific edition runtimes kept on screenings.

Grouping uses established film evidence, with year/director conflict checks.
Unknown titles remain conservative venue groups unless an exact title has one
compatible identity anchor in the full publication. Existing poster cleanup is
reused, with bounded recognised premiere prefixes. A suffix-boundary correction
prevents ordinary titles such as Aqua and Joshua being shortened as a UA marker.
The horror quip title Lalka (ale to horror) is preserved.

Schedule pinning plus grouping_revision protects pagination while enrichment
continues. Subsequent API pages require both tokens; a changed membership gives
409, expired schedule gives 404. Bounds reject oversized complete groups rather
than return partial screenings. Per-request grouping uses complete source rows;
bounded pure-title/director normalization caches do not cache availability or
identity decisions. Identity summaries are computed once per stored film, avoiding
quadratic repeated comparisons.

Production-copy checks: 2,894 source rows became 251 groups (247 standard and four
Ukrainian). Every screening ID appeared exactly once across pages; no group ID
was duplicated. SHA256 of the test database was unchanged. Digger: 255 standard
and 19 Ukrainian screenings, kept separate. Avengers extended-title variants:
44 screenings in one underlying film group. Larger page of 50 groups measured
3.451s cold; subsequent read transactions approximately 0.8–1.1s on the copy.
These are samples, not a public-load capacity guarantee; caching/load tests remain
necessary before enabling a public website with frequent availability reads.

Regressions cover complete groups beyond the old 200-row page boundary, UA
separation, ambiguous homonyms/conflicting years, provider identity without a
production year, co-director ordering, global identity lookup through filters,
read-only API, source-specific runtimes, changed enrichment revision, expiry,
limits, large-page rejection and literal substantive-title preservation.


Live rollout exposed the old API CPUQuota=25%: a cold unfiltered request took
10.695 seconds, including an 8-second read transaction. Before marking the
milestone complete, identity matching was moved outside the SQLite transaction;
a regression proves another connection can commit while matching executes.
The API CPU budget is now 100% (one core on the existing two-core VPS); memory
limit and loopback/security controls remain unchanged. Availability is read in a
separate transaction after matching, with snapshot-expiry revalidation. No cached
identity graph or availability response can silently outlive a changed token.


Final deployment completed October 12 at 18:33:25 CEST in 9.75 seconds using the
normal guarded updater; the earlier deployment was at 18:25:56 CEST. Final live
unfiltered/default-page request 2.347 seconds, selected-date request 1.161 seconds,
pinned second page contained no duplicate groups. All 91 package assets match
the wheel; worker heartbeat/current notification queue remained healthy, with no
new service issue. Existing seat incident/history warnings remain separate.
467 tests passed, strict types/lint and source secret scan passed; clean wheel
installation/import verification passed. Schema remains 0017; no data migration,
cinema calls, cloud verification, or existing site publication was required.

Before public/mobile rollout, test response caching, concurrent requests and
collector delay under actual API load. Source language-marker coverage should
also be checked: standard means other/unmarked versions, not a claim of Polish
audio. Missing upstream markers cannot be recovered by guessing from script.
