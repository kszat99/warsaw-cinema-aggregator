# Database retention plan

## November 25 deployment rollback retention

After a fresh managed backup passes integrity validation, the nightly job keeps
the newest three updater-created rollback copies and one per four older ISO
weeks. Only exact backup-pre-update-YYYYMMDDTHHMMSS.sqlite3[.gz] names qualify.
Invalid timestamps, symbolic links and other manually named backups are excluded.
This retires redundant deployment recovery copies while retaining live seat
history and regular daily/weekly backups.

## November 21 capacity review

The live database is 503 MiB. The largest tables are seat jobs (86 MiB) and seat
observations (86 MiB), with substantial indexes and durable screening/film
history. Only about 5 MiB is on the freelist, so vacuuming would not address
most growth. Raw observation history remains retained.

The offsite snapshot ceiling is now 1024 MiB and database growth warns at
768 MiB. Cloud storage warns at 3 GiB and refuses uploads at 4 GiB, reserving
twice the current database size plus 64 MiB for upload/maintenance as before.
Both current and hidden object versions count toward that budget.
This capacity extension gives time to plan archival before the next warning;
it does not bound lifetime seat-history growth.

The local policy keeps one immediately usable raw managed backup and compresses
older retained copies after an uncompressed SHA256 round trip. Seven daily and
up to four older weekly copies remain retained. After a verified local backup,
all deployment rollback copies become checksum-verified gzip archives.

Implemented and deployed 2026-10-12 at 16:21:53 CEST, schema 0016.
The first live cleanup finished at 16:22:48 CEST. Daily retention is enabled.

## Measured growth

The live database contains 86 publication snapshots, covering September 29 to
October 12, with 199,920 schedule rows. Each publication repeats much of the same
14-day repertoire. Screening rows, their indexes and snapshot film links occupy
approximately 166 MiB; seat observations occupy approximately 15 MiB before
indexes. Recent days contain about five publications and 18,000–27,000 copied
rows per day. These measurements are not a long-term growth forecast.

## Active policy

- Keep all full publication snapshots for two days (revised October23), and always keep the latest
  publication regardless of age. Protect publications involved in running refresh,
  enrichment or verification work. Snapshot IDs remain stable while retained.
- Preserve source revisions in the same transaction that removes their duplicate
  rows. Content hashes include cinema, start, booking URL and all stored source
  fields except scrape timestamp/publication ordinal. These are conservative source
  revision IDs, not globally resolved film or provider-event IDs. First/last seen
  times describe publication appearances, not proof of fresh upstream fetches.
  Film identities and metadata payloads are retained independently.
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

Two days bounds publication-body age, not database size. Durable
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
ordinals. Incident URL lookups now union retained snapshot rows with durable history.
Import headers, hashes, fetch results and enrichment run references remain intact.
Schema 0017 now preserves publication/cinema/date evidence and new horizon
attempts in SQLite. Old horizon JSON is not retroactively treated as proof; see
[publication verification](publication-verification.md).

## Safe rollout

1. Measure and report candidates in a read-only dry run.
2. Add durable history and publication evidence, with deterministic identity rules.
3. Backfill on a disposable consistent database copy. Verify historical screenings,
   revisions, film links and all seat jobs/observations survive unchanged.
4. Make API and incident-history readers independent of expired snapshot bodies.
5. Implement a bounded retention command: explicit apply, small write batches,
   lock-aware retries, and protection for running work/latest publication. Keep
   history preservation and deletion atomic per 200-row batch so partial work is resumable.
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


## Deployment evidence and operation

442 tests passed; strict types, new-module lint, source secret scan and clean wheel
installation passed. The disposable production copy removed 35,002 rows from 42
old publications and preserved 3,204 unique source revisions. All 238 incident
reports, latest API page and counts of seat jobs/observations, imports, fetch runs,
fetch results, enrichment runs, films and payloads matched the baseline. Integrity
and foreign keys passed. Film-link retention and interrupted-batch resume have
separate regression tests; these oldest live publications predate film enrichment.

Live cleanup matched the copy: 35,002 removed rows, 42 expired publications,
3,204 source revisions and 19.85 MiB reusable pages. Latest publication retained
2,894 rows; readiness, screening list and date catalog returned 200; an expired
pinned snapshot returned 404. All 88 installed Python files matched the wheel.
The database file remains about 229.6 MiB; no live VACUUM was performed.

The service runs as cinema-pilot, requires a recent verified local backup, and
uses a 30-second work budget with 200-row transactions and 50 ms pauses. Refresh
and enrichment activity cause deferral; the latest publication is rechecked under
the write lock. Partial progress remains valid and resumes on the next invocation.
No network calls or cloud backup requests occur in cleanup. Deployment's existing
updater now also waits for retention operations and stops/restores their timer.

Daily timer: 00:50 UTC with up to two minutes jitter (02:50 CEST / 01:50 CET).
Moved from 01:15 UTC to avoid simultaneous horizon work.
Inspect `sudo journalctl -u cinema-snapshot-retention -n 20 --no-pager` for detailed
counts. `sudo cinema-pilot-health` shows the last maintenance attempt; failed or
more-than-27-hour-old attempts raise snapshot_retention_attention through the
existing alert evaluator. Empty retention_status means not yet configured/run.
An attempt timestamp represents the start of its bounded maintenance pass.

Manual read-only preview:

```sh
sudo -u cinema-pilot /opt/cinema-pilot/.venv/bin/python -m cinema_agg.server.retention --database /var/lib/cinema-pilot/cinema.sqlite3
```

Retained source revisions and seat observations will still grow. Monitor their
monthly growth separately. Large response-body retention and physical database
compaction are intentionally separate future changes.

## October 23 maintenance policy

Publication bodies now expire after two days; latest and running operations remain
protected. Numeric/booking observations, source revisions, film provenance and
verification evidence remain durable. Older pinned API pages expire explicitly.

Managed local backups still retain seven daily and four older weekly copies. The
newest three remain ordinary SQLite files; older copies are gzip archives, with a
full decompressed SHA256 round-trip required before removing each original. Manual
backup files remain protected. Restore an archive to a separate scratch file with
`gzip -dc archived.sqlite3.gz > restore-test.sqlite3`, then validate integrity and
expected table counts before use. Health storage totals include managed archives.


## December 4 local backup capacity advisory

Local retained-copy size warns above6GiB after a10minute grace from the latest
backup write, allowing a deployment copy to be compressed. At8GiB the warning is
immediate. Low-disk thresholds remain15%/1GiB, independent of this grace.
This changes the advisory, not retention or analytics preservation. Compression
and retention remain enabled; manual copies remain protected. Backup-size alerts
show actual retained-copy size, threshold and free disk rather than implying
that an otherwise verified backup failed.
