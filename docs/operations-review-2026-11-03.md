# Read-only operations review — November 3, 2026

Checked approximately 10:49–10:55 CET. No application changes, service restarts,
alert acknowledgements, data repairs or extra cloud backup cycles performed.
Evidence: local `outputs/operations-review/2026-11-03-health.json`, live read-only
SQLite queries, systemd/journal history since November 1 and one Amondo repertoire
request. Health report covers the preceding60hours; heartbeat/evaluator history
was separately checked from November1 00:00 CET.

## Overall health

- API `/health/ready`: HTTP200. No failed systemd units, eight active timers.
-60-hour numeric coverage:15,297/15,325 finished windows,99.8%; zero missed or
  overdue jobs. Booking-only observations are separate; this is not evidence of
 100% coverage of every cinema schedule.
- All700 heartbeat attempts acknowledged; largest gap310.098seconds. All236
  finished alert evaluations successful; largest interval934.716seconds.
- Notification queue empty with no failed deliveries in the report. Delivery
  journal includes successful incident/recovery and service-state transitions.
- November2/3 offsite backups uploaded and restored successfully. Latest verified
  restore November3 04:18:47 CET. No kernel OOM/I/O error matches in reviewed period.
- Approximately3,068MiB memory available,26.57GiB disk free, no reboot-required flag
  returned. No package/vulnerability audit was performed.

## Issues needing focused follow-up

1. **Amondo source reconciliation.** November2 21:00 CET `Do utraty tchu` retained
   source evidence from October30; five successive refreshes returned an
   unconfirmed empty date. Ten historical checks were safely skipped as stale
   source, rather than failing due to worker overload. November3 21:00 `Bez końca`
   has two listing-absent observations and eight later pending jobs. One independent
   read of Biletomat repertoire for organiser1772/show33734 again returned HTTP200
   with `[]`. Missing listings do not establish cancellation, cutoff or sold out.
2. **Service alert classification still inconsistent.** Completion derives
   `completed_with_listing_uncertainty`, but `pilot_health.report` still adds
   `latest_refresh_failed_or_partial` for known empty scopes. While a new batch is
   running, listing-only exemption is lost and stale age falls back to the last
   fully complete run. Journal shows repeated open/clear transitions despite
   regular completed batches. Fix evaluation using last completed batch evidence
   plus explicit in-progress status; preserve scope uncertainty rather than
   falsely resolving the missing schedule.
3. **Two future-date scopes.** November3 nightly horizon received276responses,
   accepted210 and retained prior data for Wisła November7 (one previously known
   screening, empty response) and Luna November5 (eight prior rows, ConnectError).
   Other64 empty responses had no prior rows and are not proven cancellations.
   November2 horizon completed without scope issues. Today/tomorrow latest refresh
   finished November3 07:45 CET, complete. Prefer bounded scope retry rather than
   a full14-day rerun; confirm current listings before changing retained data.
4. **Historical exceptions, not a current chain outage.** Atlantic `Klara i Słońce`
   November2 15:45 had a T−5 read timeout without a later recovery; T−15 succeeded
   with257/259 available. Review final-window retry eligibility. Elektronik
   `Syrenka Picassa` November1 20:15 reported “Sprzedaż nie jest aktywna” at/after
   start, following a successful T−5 snapshot395/395. This stayed unresolved rather
   than expected-cutoff classified; investigate classification without inventing
   recovery. Most other HTTP500/503/timeouts recovered through retries or later
   checks, with failed snapshots retained.

## Storage

Physical DB383.48MiB, unchanged from November1 deployment and both recent backups.
SQLite reports18,557 free4096-byte pages (~72.49MiB reusable inside the file).
Hourly retention complete, eligible backlog zero. Local backup tree3521.60MiB
including rollback archives, below4GiB budget; B2 stored736.59MiB.256MiB DB early
warning remains valid;512MiB offsite guard not reached. Do not extrapolate a
growth rate from this flat physical-size sample or delete historical analytics.

## Recommended order

Reconcile Amondo missing/stale listings and repair service-alert classification;
check the two horizon scopes with bounded retries; review the two historical
final-window exceptions. These are focused follow-ups, not evidence that the
whole collector is down. Design discussion can continue; avoid a frontend launch
that presents these uncertain sources as current/verified.
