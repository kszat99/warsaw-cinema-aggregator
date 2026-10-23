# October 23 maintenance

User-authorized host, storage and refresh repairs. Times are Europe/Warsaw (CEST).
Current public GitHub site unchanged. Production schema remains0017_scope_evidence.

## Exposure and host

- CUPS snap rewrites its listening configuration on startup. A direct configuration
  edit did not persist; the final fix is `snap stop --disable cups.cupsd` and
  `snap stop --disable cups.cups-browsed`. Both remain disabled after reboot.
  Packages/Chromium dependencies retained. No TCP631 listener on either address
  family; external IPv4 connection rejected. Public SSH retained; API loopback-only.
- Applied available Ubuntu updates with existing configuration preserved. cloud-init
  26.2 remains phased10% by Ubuntu; not force-installed. dpkg audit clean.
- Kernel reboot completed around12:16–12:17: running6.8.0-147 instead of6.8.0-136.
  No remaining reboot-required flag. API/worker and all eight timers restored;
  no failed units. Temporary API/worker needrestart override removed.
- Persistent `/etc/needrestart/conf.d/90-cinema-oneshots.conf` exempts only short-lived
  cinema jobs from immediate library-triggered restarts. Their next invocation loads
  patched libraries naturally. Long-lived API/worker remain restartable; automatic
  security updates remain enabled. Perl syntax checked. Future update behaviour
  should be observed; no synthetic interruption was introduced to prove this.

## Storage changes and verification

- Full publication bodies now retain two days instead of seven; latest/running
  publications protected. Seat observations, jobs, film/source history and exact
  cinema/date verification are preserved. Old pinned bodies explicitly expire404.
- Production-copy cleanup removed146,511 duplicated rows from32publications;
  all21,619 distinct source revisions remain across history+retained bodies.
  Latest publication hash unchanged; protected table counts, integrity/FKs passed.
- Same146,511 rows removed live in four bounded30second passes, with short
  transactions and worker opportunities. Final statuscomplete.
- Guarded offline compaction/reboot required no running jobs, no active oneshots
  and at least three minutes until the next pending/retry job. Offline backup
  validated first; all table counts identical before/after VACUUM. DB404.33→238.38MiB.
  API/worker shutdown was inside a quiet window; post-boot collection resumed.
- Managed backup retention remains seven daily/four older weekly copies. Newest
  three retained as ordinary SQLite. Older exact managed names are gzip archived;
  full decompressed SHA256 comparison before each source removal. Compression
  failure preserves originals; manual backups never pruned by managed retention.
- First run compressed seven managed and two older rollback copies, saving about
  1.76GiB. Total local backup footprint2.85GiB including fresh rollback copies.
  Health storage totals include managed archives without double-counting rollbacks.
  Restore gzip archives into isolated scratch databases, validate before use.
- Live pre-update and pre-compaction rollback DBs plus prior wheel retained.
  File growth is not eliminated: analytics observations/source revisions remain
  durable. Continue measuring growth rather than promising a fixed-size database.

## Refresh changes

- Multikino HTTP404 specifically at the event-details step is screening_missing,
  triggering existing paced targeted schedule verification. Auth/seat-map404s
  remain upstream errors. Never infer cancellation, sold-out status or closure
  from404 alone; accepted fresh scope evidence controls reconciliation.
- Updater quiet-window guard now includes retry_at_ms, not just original due time.
- Empty/unconfirmed refreshes remain conservative, retaining prior data; no blanket
  suppression of genuine partial refreshes. Needrestart coordination addresses
  the observed October21/23 refresh interruption path.

## Release evidence

480tests passed, strict types/lint,216file source-secret scan zero findings and
clean wheel installation passed.92installed Python assets match reviewed wheel.
Guarded application update12:13:25 took11.95seconds; rollback backup retained.
No production observations fabricated or failures rewritten as successful checks.

Final12:22 verification:50successful observations since reboot, zero new missed
windows and zero overdue jobs. Worker heartbeat0.86seconds; alert evaluation
success, heartbeatHTTP200, no queued/failed deliveries. Only existing seat incident
and historical seat-error health flags remain; storage/service flags cleared.
New offsite upload and restore completed12:21, checksum/table-count/repository
validation passed: snapshot238.75MiB, remote repository610.8MiB. Fresh local backup
valid; local backups2.85GiB. Disposable production-copy database removed afterwards.

Operational scripts: deploy/compact-and-reboot.py and deploy/update-seat-pilot.py.
Needrestart snippet: deploy/90-cinema-oneshots.conf. Re-enable printing only after
reviewing network exposure; snap startup regenerates cupsd.conf.

## Remaining scope

Luna explicit ended-sales classification, Amondo exact-event fallback, Kinoteka
invalid counters and slower Cinema City burst handling remain separate collector
follow-ups. This maintenance does not claim those incidents fixed or every future
snapshot guaranteed. Next normal full refresh will verify the restart-safe path.
