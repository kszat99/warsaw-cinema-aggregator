# Database retention plan

Reviewed 2026-10-12. This is the proposed implementation contract; no production
rows have been deleted and no automatic retention job has been enabled.

## Measured growth

The live database contains 86 publication snapshots, covering September 29 to
October 12, with 199,920 schedule rows. Each publication repeats much of the same
14-day repertoire. Screening rows, their indexes and snapshot film links occupy
approximately 166 MiB; seat observations occupy approximately 15 MiB before
indexes. Recent days contain about five publications and 18,000–27,000 copied
rows per day. These measurements are not a long-term growth forecast.

## Proposed policy

- Keep all full publication snapshots for seven days, and always keep the latest
  publication regardless of age. Protect publications involved in running refresh,
  enrichment or verification work. Snapshot IDs remain stable while retained.
- Preserve durable screening history before removing any full snapshot. Store
  provider/event/start identity where supported, source identity for other venues,
  observed revisions, first/last seen times, film identity and booking information.
  Include screenings without seat collection. A changed start time must remain
  distinguishable from the old revision; do not merge by title alone.
- Preserve numeric seat observations and their job identity. They are the raw
  material for booking curves and occupancy comparisons. This first retention
  change does not delete them or reduce them to daily aggregates.
- Keep import headers/hashes and refresh/enrichment run evidence initially, even
  after bulky snapshot rows expire. Keep referenced film metadata. This preserves
  audit linkage without copying the entire repertoire forever.
- Keep failed-response diagnostics unchanged in this first step. Establish a
  separate bounded evidence policy later (for example 30 days of response bodies
  with longer-lived error summaries), after measuring their actual contribution.

Seven days is an initial policy, not a claim of constant database size. Durable
screening history and seat observations still grow; review their monthly growth
before introducing older-data archival or aggregates. Do not discard raw seat
history merely to silence a storage warning.

## API and verification dependencies

Expired snapshot rows must not be served as a successful empty repertoire. The
existing pinned-snapshot/detail contract returns 404 when data is absent; expose
retention in API documentation and require clients to restart pagination against
the latest publication. The latest publication must never be selected for pruning.

Durable cinema/date publication evidence must survive pruning independently of
full snapshot rows. Keep it distinct from observations that a film disappeared:
absence does not establish cancellation, sold-out status or ticket-sales cutoff.
History queries must use durable screening records rather than expired snapshot
ordinals. The current incident query also reads old schedule rows, so its history
lookups must be migrated before those rows can be removed safely.

## Safe rollout

1. Measure and report candidates in a read-only dry run.
2. Add durable history and publication evidence, with deterministic identity rules.
3. Backfill on a disposable consistent database copy. Verify historical screenings,
   revisions, film links and all seat jobs/observations survive unchanged.
4. Make API and incident-history readers independent of expired snapshot bodies.
5. Implement a bounded retention command: explicit apply, small write batches,
   lock-aware retries, and protection for running work/latest publication. Keep
   history backfill and deletion atomic per publication so partial work is resumable.
6. Verify a local backup before first live pruning. Use the normal nightly offsite
   run rather than repeated cloud checks. Report deleted rows, protected snapshots,
   reclaimed/reusable pages, elapsed time and failures in health/alerts.
7. Enable a daily maintenance timer after copy-based verification passes.

SQLite reuses freed pages after deletion; its file may not immediately shrink.
Do not run a full VACUUM alongside the collector. If physical shrink is necessary,
use a separately planned maintenance window with disk headroom and verified
backup. Changing auto-vacuum mode is not part of this initial rollout.

## Acceptance criteria

Latest API results unchanged; no orphaned foreign keys; all seat observation/job
counts preserved; no loss of distinct historical screening revisions; full refresh
freshness and incident classification unchanged; expired snapshot requests return
an explicit absence, not an empty successful response; pruning is resumable and
does not cause missed seat-check windows. Document measured before/after size.
