# October 12 collection repairs

Initial review at 13:21 CEST: collector and API healthy, 99.5% scheduled coverage,
zero missed or overdue checks in 24 hours, all 436 heartbeat attempts acknowledged.
Two service warnings: one failed future-date scope and local backups above the
initial 2 GiB guard. Two upcoming Reduta screenings had booking-time mismatches.

## Changes

- Multikino now distinguishes a changed time from a wrong event/venue. A matched
  event/venue with a different aware timestamp requests schedule verification and
  records expected and provider times without fetching seats for the wrong revision.
  Only previously flagged upcoming sessions receive extra booking-detail reads,
  at most 10 per scope with pacing; those authoritative booking times override a
  stale film-list time after venue/event/date validation. Both targeted and regular
  server refreshes use this rule. Legacy local/GitHub fetching is unchanged.
- Reduta's October 12 Zapomniana wyspa was corrected 14:50â†’14:45 and Digger
  17:20â†’17:15 in an accepted targeted publication. Reconciliation retires pending
  old revisions and preserves failed observations; new checks use the corrected
  times. Past missing snapshots are not filled or called recovered.
- Schedule-health freshness selects the full 46-scope refresh once full runs exist.
  A successful single-cinema repair cannot hide stale all-cinema collection.
- Schedule fetches retry one transient transport/HTTP 5xx failure after 5 seconds.
  They never retry 403/429 or validation failures; failed scopes retain prior data.
  `python -m cinema_agg.server.horizon --retry-failed-scopes` rechecks only failed
  transport/date scopes, with ordinary publication validation and refresh locking.
  Elektronik October 24 was repaired; horizon status is complete.
- Helios now verifies the physical seat layout against occupancy IDs. The affected
  hall has 207 physical places, including three permanently blocked places; the
  provider's maxOccupancy 204 describes saleable capacity. An initial wheelchair
  inference of 206 was superseded by verified geometry at 15:33:02 CEST.
  Layouts are cached for six hours per room to limit requests; unknown seats,
  mismatched room IDs and inconsistent counters remain errors. Unavailable places
  include blocks/holds and are not confirmed purchased tickets.
- Kultura's repeated late checks returned SessionExpired.aspx, not explicit sales
  closure. Routine collection endsTâˆ’5. Historical late failures are retired only
  for that exact response/reason with a valid timely pre-start check. Before-start,
  transport and other page failures remain actionable; no sold-out/closed inference.
- Local rollback snapshots have opt-in lossless gzip archival. Nightly verified
  backups now archive older rollback copies, preserving the newest 3 originals.
  Full uncompressed SHA-256 must match before replacing any original with its
  archive. Compressed archives are included in health storage totals. The 4 GiB
  budget accommodates 11 managed copies, 3 recent rollback copies and archives at the
 256 MiB DB warning guard; it is not a deletion threshold. Root-created managed
  backups inherit database ownership and 0600 permissions for service access.

## Supplemental upstream errors

During verification Helios returned HTTP 400 with the explicit message:
"KrÃ³tkie prace utrzymaniowe. WrÃ³Ä‡ niedÅ‚ugo, dziÄ™kujemy za zrozumienie".
Recognized maintenance now has a human-readable cause and one retry if the job's
remaining window permits it. Other 400 responses remain nonretryable. WisÅ‚a's503
uses the same bounded server-error retry even when classified as http_error.
Neither change bypasses provider access blocks.

## Recovery and validation

435 full-suite tests passed including the supplemental fixes; focused regressions cover
time reconciliation, exact event validation, no seat-map requests in schedule
repair, gzip roundtrip, horizon-only retry, late-session policy and full-refresh
freshness. Strict backend types/lint and isolated wheel installation passed.
Database-copy Reduta publication passed before live deployment. Schema remains 0015.

At 14:05:56 CEST all 85 installed Python assets matched the release. Live API readiness,
SQLite quick_check and foreign_key_check passed; worker heartbeat below 1 second,
zero missed/overdue windows and zero notification backlog/delivery failures.
Both original service warnings were cleared. Nightly backup with archival ran
successfully as cinema-pilot; 17 archives plus 3 original rollback copies retained.
Two archival passes saved 860266874 bytes, and local backup storage was 1.89 GiB.
Offsite upload/download and repository verification also completed successfully.

The supplemental release deployed at 14:46:12 CEST after the regular 14:10 refresh
finished naturally. The updater took 12.36 seconds including real alert/heartbeat
verification. That refresh had one temporary Elektronik October 13 protocol error;
an accepted targeted publication repaired its 3 screenings. Health now recognizes
`complete_after_repair` only with a newer published acceptance of the exact failed
cinema/date. The original fetch_error remains stored and the full-cohort age is
not reset to the targeted repair time. The failed systemd flag was cleared only
after this verification.

Final live verification: all 85 Python assets match the wheel; API readiness,
quick_check and foreign_key_check passed; all 7 timers active and no failed units.
Zero service issues, notification backlog/delivery errors, missed or overdue
checks; scheduled coverage 99.5%. Backup storage 1.99 GiB, including 18 archives
and 3 original rollbacks; free disk approximately 29.9 GiB. Updated offsite upload
and restore succeeded, remote storage 174813985 bytes (~167 MiB), no warning.

Reduta's corrected Zapomniana wyspa checks succeeded at T−30, T−15, T−5, T0, T+5;
222 available / 4 unavailable / 226 capacity. Corrected Digger T−180: 221/5/226.
The final layout release deployed at 15:33:02 CEST. A verified diagnostic of the
old affected event returned 51 available / 156 unavailable / 207 physical capacity;
tomorrow's Lalka returned 202 / 5 / 207. The audit corrected 19 successful
observations collected during today's intermediate release, retaining original
values and correction evidence in diagnostics. Failed snapshots were not filled.
Older Helios history still requires a capacity-basis audit before trend analytics.

At 15:50 CEST: zero service issues, zero missed/overdue checks, 99.5% coverage,
SQLite integrity OK and no foreign-key violations. One earlier Helios maintenance
incident awaits its next scheduled check; a diagnostic success is not substituted
for that scheduled observation. Local backups total approximately 2.04 GiB,
including 19 compressed rollback archives and three original rollback copies.
Database 229 MiB; free disk 30.08 GiB. Offsite upload/restore verified at 15:49,
remote bucket total 186 MiB. Lint, types and source secret scan passed.

## Restoring an archived rollback

Use gzip to decompress the selected `.sqlite3.gz` into a separate scratch file;
retain the archive. Validate SQLite integrity, schema and the matching previous
wheel before following the normal rollback procedure. Never decompress directly
onto the running database. The newest 3 rollback originals remain immediately usable.

Next: monitor changed-time scheduling, verified physical-layout cases and busy batches;
define historical publication-snapshot retention before the DB reaches its
256 MiB warning. Preserve seat observations needed for analytics. Resume 14-day
publication evidence/API work after collection stabilizes.
