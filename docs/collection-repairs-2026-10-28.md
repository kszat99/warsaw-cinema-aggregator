# October 28 collection and alert repairs

No schema/retention/frontend change or historical observation rewrite.

## Changes

- Bilety24 exact ended-sales text is explicit availability evidence, not a
  date/identity parser failure. It does not establish sold-out status or counts.
- Multikino exact sold-out reason is accepted only at a seat-map400 after validated
  venue/event/start. Auth, metadata, generic400 and500 errors remain technical.
  Historical report/API interpretation is consistent; raw attempts remain intact.
- Amondo retains up to five returned event/start samples and aggregate place types.
  A short read obtains only unambiguous event IDs from a prior successful exact
  venue/show/start observation. Missing-current-listing fallback status is diagnostic
  only: listing_absent remains, without counts, false recovery or definitive closure
  for a potentially moved revision. Normal probes add no network calls. Historical
  Erupcja layout404 does not establish unnumbered seating.
- Regular refresh retains its lock and publishes good scopes. After a partial run,
  one paced recovery pass retries at most two transient failed cinema/date scopes,
  with30second delay/30second fetch budgets and5second inter-scope spacing.
  Admission before37minutes leaves headroom under40minute service timeout; slow
  synchronous DB/publication work still consumes that margin. Blocks, empty results
  and count-drop quarantines are not blindly retried. Original failed batch/scope
  evidence stays intact; complete_after_repair is a derived result only.
- Schedule errors persist safe HTTP status categories. Alerts distinguish updated
  individual scopes from whole-batch age and identify uncertain future dates.
- Kultura hall suffixes were ALREADY stripped by shared title normalization.
  Production enrichment confirms Witajcie w Hope at Kultura (Rejs and Kultura),
  Kinoteka, Atlantic and Luna share verified TMDB1058424. New hall tags preserve
  room information separately, with original source titles retained.

## Verification

520tests passed; strict mypy63modules/Ruff passed;221source/config files scanned
with zero secret findings. Clean wheel install/import passed. Production-copy
report/API reads left whole-file SHA256 unchanged; integrity/FKs and table counts
preserved (211,486jobs,194,532observations,98,239schedule rows). Four saved incidents
reinterpret explicit availability (two Luna/two Multikino), not fabricated recovery.
Frozen-copy heartbeat/overdue/missing-backup warnings are not live service evidence.

## Remaining uncertainty

Kultura November1 18:00 Witajcie w Hope (Rejs), event53402: repeated empty date
responses, date omitted from calendar and booking session-expiry redirect. No
explicit cancellation/empty-programme statement. Retain unconfirmed scope and
older evidence; generic basket-expiry modal also appears on healthy dates.
Do not infer cancellation, sold-out status or closure. Wisła NHEF unavailable sales,
ambiguous errors and invalid negative Kinoteka counters remain honestly reported.
Database growth warning is separate from these repairs. Elektronik recovered in
the next ordinary full refresh BEFORE deployment; this release did not cause it.

## Deployment

Guarded install October28 14:05:55 CET took11.76seconds, retaining consistent
rollback DB and prior wheel. Schema0017 unchanged;94installed Python assets match
the reviewed wheel. Final14:07 checks: API readiness/date catalog200, worker heartbeat
0.48seconds, no failed units, all eight timers restored, evaluator successful,
heartbeatHTTP200, no queued/failed deliveries, no new missed/overdue checks.
24-hour numeric coverage99.5%. Disposable copy removed. No additional cinema-wide
refetch or cloud backup cycles run just for deployment.

Latest full refresh already completed successfully at13:45CET before installation;
refresh stale/partial warnings are clear. Remaining service warnings are the
specific unconfirmed Kultura future scope and existing DB size early-warning.
These are not evidence of a new host or collector-wide outage.
