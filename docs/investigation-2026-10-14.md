# October 14 collection and storage investigation

Read-only production investigation; no deployment or historical observation edits.
Times below are Europe/Warsaw (CEST). Provider reads were bounded and sequential;
no seats were selected, held or purchased.

## Młociny: event-specific disappearance

- Vincent, October 13 10:20, session 112576: successful through T-120
  (76/80 available); event metadata HTTP404 from T-60 through T+5.
- Lalka, October 14 10:40, session 112616: successful through T-120
  (104/106 available); HTTP404 from T-60 through T+5.
- Verity, October 14 13:30, session 112550: successful through T-360
  (76/80 available); HTTP404 from T-180 through T+5.
- Each error was at the showing-details endpoint, before seat-map parsing.
  Approved error fields contain responseCode=4 and generic Polish retry prose.
  They do not establish cancellation, closure or sold-out status.
- Fresh reads of these now-past IDs still return404; that cannot independently
  establish why they disappeared before their start. A future Młociny session
  112458 returns200 with matching venue/time and booking open from the same VPS.
  No evidence of a venue-wide IP block. Other four Multikinos had full coverage.
- Code gap: only screening_missing initiates targeted schedule verification.
  Metadata HTTP404 currently becomes upstream_error, so these disappearances
  do not request verification. A future fix should distinguish metadata404 from
  auth/seat-map404 and confirm against fresh accepted schedules, without claiming
  every404 is cancellation or turning an empty result into trusted removal.

## Amondo: likely sold-out listing disappearance, with evidence limits

- Camp Miasma special screening, October13 19:30, show33516/event358959:
  available seats 7/29 at T-24h, 3/29 at T-12h, 1/29 at T-6h.
  Listing absent from T-3h onwards. October14 direct salesInfo for the exact
  previously stored event returns available=false, status=SOLD_OUT,
  soldOut=true, finished=true, cancelled=false. This supports sold-out
  disappearance but is not a contemporaneous proof of when it sold out.
  Never backfill the missing snapshots with zero available seats.
- Twin Peaks, October13 20:15, show33737: absent already at T-24h; no successful
  observation/event ID exists for that exact start. Cause remains unknown.
- Current API show filters return valid future occurrences (Camp Miasma
  October15/17, Twin Peaks October16). The API flow is not globally broken.
- Collector currently rediscovers the event ID every time through repertoire.
  Missing entries return before salesInfo. Consider reusing an exact previously
  verified event ID, with identity validation, to obtain explicit availability
  when an entry disappears. Never substitute another date under the same show ID.
  Record bounded returned start/event summaries for unresolved listing misses.

## Storage: functioning retention, increasing working set

- 259.7MiB during initial health read; 266.4MiB after normal20:45 publication.
  Approximately28GiB free disk; no disk-full issue.512MiB offsite database guard
  is distinct from the256MiB early warning.
- Daily cleanup completed, removing16,189 rows from six publications. At review,
  five more old publications/29,149 rows had crossed the rolling seven-day age
  cutoff since the overnight pass; they are eligible for a subsequent pass.
- Today horizon expanded from about2,594 to6,118 rows, followed by full copies
  for ordinary and three targeted publications. Eight publications through20:45
  represent44,282 source rows. Retained schedule bodies had196,545 rows before
  that final publication. Schedule bodies/indexes and film links dominate;
  seat_observations table approximately18.7MiB, compact source history3.24MiB.
- Seven-day retention bounds body age, not total bytes. SQLite reuses freed pages;
  no live VACUUM, data deletion or threshold change performed. Review shorter
  publication-body retention or deduplicated publication storage separately,
  preserving seat history, source revisions and pinned-page expiry semantics.

## Service context

48-hour numeric coverage99.5%, no missed/overdue jobs.567 recorded heartbeat
acknowledgements with no gap over seven minutes;190 evaluations completed.
No worker/API restarts or failed systemd units. Backups/restore verification and
retention healthy. Regular20:10 refresh completed20:45. Older stale-refresh and
horizon warnings resolved; current storage warning remains actionable planning.
