# Durable cinema/date publication verification

Deployed October 12, 2026 at 16:38:34 CEST; schema 0017_scope_evidence.
The guarded updater completed in 13.04 seconds and retained a package/database
rollback pair. No manual cinema collection or cloud backup request was triggered.

## Stored evidence

snapshot_scope_evidence records a publication/cinema/Warsaw-date result, row
count, exact multiset SHA256, attempt timestamp and original accepted publication,
source timestamp and source kind. Imports retain their audit headers after body
expiry, so provenance remains valid when an old snapshot endpoint returns 404.

Fingerprints include all stored screening source fields, including scraped_at_ms,
with snapshot ID and row ordinal excluded. They normalize tag JSON and sort the
serialized rows; row ordering cannot change proof, duplicate multiplicity does.
Title or count equality alone never establishes inherited verification.

Preparing fingerprints happens before publication write transactions. Unchanged
scope evidence is inherited only after an exact fingerprint/count match. Regular
refresh results and effective horizon publication decisions are saved atomically
with the schedule. A failed/quarantined scope retains its prior accepted source
while exposing the failure outcome. Horizon count mismatch cannot publish rows.

horizon_scope_attempts retains attempts even when no publication is accepted.
Midnight-rollover protected scopes are recorded without replacing near-term data.
The operational JSON ledger remains for progress/health, but is no longer the
sole record of new future-date attempts. Unpublished attempts cannot rewrite an
older pinned publication's evidence or imply accepted/empty repertoire.

## API contract

GET /api/v1/dates keeps its existing verification labels and adds last_verified_at,
verified_source_snapshot_id, verified_source_kind and verification_inherited.
An inherited accepted scope remains verified; its verification time stays at the
actual source fetch, not the time rows were republished. Retained failures preserve
the previous verified source and report retained instead of fresh success.
Empty responses remain unconfirmed. API handlers make no provider calls or writes.

The explicit backfill command recovers only published regular-run evidence and
fingerprint-matched inheritance from retained bodies. It does not infer old
horizon proof from the mutable JSON ledger. Existing future-date rows remain
stored_unverified until a normal horizon refresh records their evidence. No
14-day wait is required: that refresh covers the browsing horizon in one run.
Backfill hashes outside write transactions, never overwrites new publisher
records, skips expired bodies and is safe to repeat.

## Verification

Production-copy migration/backfill preserved counts of imports, screenings,
compact history, film history, expiry records, seat jobs/observations, refresh
results/runs, shared film payloads and screening film links. All 238 incident
reports and latest screening API page matched the baseline; SQLite integrity and
foreign keys passed. Backfill processed 44 publications in 8.65 seconds and
recovered 2,941 records, with zero accepted-count mismatches.

Live verification: 2,941 evidence rows; all 90 installed Python files match the
wheel. Readiness returned 200; date catalog returned 200 in 0.078 seconds. The
322 configured cinema/date scopes currently comprise 46 verified, 173 stored
without old horizon proof and 103 unverified empty/absent scopes. Worker heartbeat
age 0.018 seconds, zero queued/failed notifications, no new service issues.
Existing seat incident/history warnings remain separate from this deployment.

452 full-suite tests, strict types/lint, source secret scan and clean wheel
installation passed. Retention moved to 00:50 UTC so it does not share the
01:15 UTC horizon start. No full VACUUM or cloud verification was requested.

Regression coverage includes regular/horizon rebases, failed retained scopes,
source-body expiry, changed rows, scrape-time and row-order identity, staged count
mismatch, unpublished attempts, safe backfill and atomic publication rollback.
Next: complete movie grouping across pagination, then website integration.
