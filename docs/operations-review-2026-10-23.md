# Vacation operations review — October 23, 2026

Read-only VPS inspection ending approximately11:03 Europe/Warsaw (CEST).
No packages, firewall rules, services, schedules, observations or retention
settings changed. Local documentation only. Eight-day history was inspected;
the built-in numeric coverage report is limited to seven days.

## Collection and monitoring

- Seven-day scheduled numeric coverage51,446/51,577 (99.7%); six missed windows,
  zero overdue jobs. Last24hours7,424/7,448 (99.7%), no missed/overdue jobs.
- Eight-day observations58,376 successful numeric attempts plus381 booking-only
  observations; retries mean attempt counts differ from scheduled-window coverage.
  Total historical observations151,618 at inspection, including failed attempts.
- All2,275 recorded external heartbeat attempts acknowledged; no inter-attempt
  gap over seven minutes.763 evaluator starts and763 completions; no gap over
  twenty minutes. No queued/failed notification deliveries at inspection.
- Six missed Cinema City historical windows due October20 at09:00–09:01 CEST
  expired after ten minutes. Logs show shared-chain requests taking10–42seconds,
  read timeouts/retries and queue delay approaching ten minutes. This was slow
  provider/transport throughput, not evidence of a VPS-wide outage or IP block.
-20 unresolved recent screening incidents include historical provider availability
  and technical failures;77 recovered,8 schedule-changed,20 expected-cutoff episodes.
  These counts span eight days and are not20 current outages. Latest health review
  has one unresolved upcoming incident: Luna Lalka, October23 11:45.
- Luna's retained response explicitly says sales for the event have ended; current
  parser reports missing expected date/time. Fix classification conservatively,
  preserving exact booking identity and without inferring sold-out status.
- Kinoteka NAZA October22 returned available=-1,occupied=287. Invalid counts must
  remain rejected; investigate provider semantics, do not clamp silently to zero.
- Four Wisła NHEF screenings reported sales unavailable from T-24h, unlike ordinary
  sales cutoffs. Could be restricted/group sales, but that is unverified. Two
  Amondo listing disappearances and two Złote Tarasy metadata404 incidents remain.
  October14 proposed Multikino404 verification/Amondo exact-event fallback were
  never deployed; they remain follow-up tasks, not completed fixes.

## Refreshes, maintenance and restarts

- Eight-day refresh runs:36complete,5partial,2interrupted. Partial runs included
  unconfirmed empty scopes; only one recorded scope transport failure (Elektronik
  October15 ConnectError). Preserve old data and avoid treating empty as proof.
- Interrupted October21 08:31 andOctober23 08:18 CEST runs coincide with unattended
  library upgrades (liblzma/xz andzlib respectively) restarting application services.
  Refreshes received interruption during record_scope. Later runs completed;
  today's replacement began08:18 andcompleted08:53. These were service restarts,
  not host reboots; current boot uptime exceeds25days.
-192 enrichment runs complete. All eight local/nightly offsite backup runs worked;
  offsite performs restore verification. Horizon complete today276/276 requests,
  232accepted/44empty-unconfirmed. Eight timers enabled; API readiness/date catalog200.
- Investigate controlled restart/defer policy for custom services during automatic
  updates. Retain security updates; do not globally disable unattended upgrades.
  Verify failed refresh recovery without falsifying historical success.

## Storage

- Database404.33MiB versus266.4MiB onOctober14. Snapshot retention complete today:
  removed34,272 rows from six publications.16.2MiB free SQLite pages reusable.
- Largest individual tables/indexes: screenings74.1MiB, seat_jobs36.4MiB,
  screening_films33.8MiB, seat_observations33.1MiB, incident index27.7MiB.
  Failed/other diagnostics total10.7MiB of text: not the dominant growth source.
- Nightly DB copies grew290.2→404.3MiB over seven intervals (~16.3MiB/day).
  If sustained,512MiB offsite snapshot guard could be reached in about a week;
  this is a planning projection, not a deadline forecast.
- Local backup total3.98GiB INCLUDING463.8MiB rollback archives, just below4GiB
  warning. Do not double-count archive_bytes; backup_bytes already includes them.
  Remote stored size556.7MiB; newest offsite verified snapshot404.3MiB.
  Approximately26.3GiB free disk. Neither disk exhaustion nor cloud cap reached.
- Prioritize copy-tested reduction of full publication-body retention and older
  backup compression while preserving raw seat history, durable source revisions,
  rollback/restore ability and explicit API pagination expiry. Do not merely raise
  thresholds or delete analytics history to suppress the warning.

## Host security

- App is Python/FastAPI; no installed PHP runtime/package found (dpkg's
  php-crypt-gpg entry is uninstalled). PHP advisory does not directly apply to this
  app. This inventory is not a comprehensive vulnerability/compromise audit.
  Official context: https://www.enisa.europa.eu/news/joint-statement-on-critical-php-vulnerabilities
- CUPS snap2.4.20-1/revision1266 runs cupsd on0.0.0.0/[::]:631. Its config has
  Port631 and WebInterfaceYes. External IPv4 TCP connection succeeded. UFW inactive
  and nft ruleset empty. This is unnecessary public service exposure, not proof of
  exploitation. Close network printing exposure while preserving required Chromium
  snap dependencies; verify SSH access and both address families.
- Ubuntu24.04.5LTS: running kernel6.8.0-136; installed newer kernels require reboot
  (reboot-required lists through6.8.0-147). Pending package upgrades also exist.
  Plan update/reboot with backup, worker draining and post-boot monitoring checks;
  do not reboot blindly during collection.

## Delivery order

1. Close printing exposure, plan pending host update/reboot safely.
2. Reduce publication/backup growth before512MiB guard; verify restoration.
3. Fix restart-aware refresh recovery; bounded slow-Cinema-City capacity handling.
4. Fix explicit Luna closure classification; add Multikino404 schedule verification
   and Amondo exact verified event fallback. Investigate Kinoteka invalid counts.
5. Resume mobile API frontend, accessibility/loading/freshness, then same-origin
   Nginx HTTPS/public monitor and staged cutover. Current GitHub site remains live.
6. Short acceptance/recovery checks and portfolio documentation. Broader historical
   analytics is follow-up, not a prerequisite for initial public launch.
