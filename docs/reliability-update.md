# Safe seat collector updates

The reviewed updater is `deploy/update-seat-pilot.py`. Stage the incoming wheel
and retain the currently installed release wheel before running it as root.
Pass their absolute paths with `--wheel` and `--rollback-wheel`.

The updater stops active scheduling timers, then waits up to 60 seconds for their
oneshot services to finish. A service executing ExecStart is often `activating`;
testing only whether it is `active` is insufficient. A running refresh, backup,
notification evaluation or enrichment must finish naturally. If still busy, the
updater restores timers and postpones deployment without stopping that service.

It also requires no running seat job and at least 60 seconds before the next
pending seat check. Only then does it stop the seat worker and local API, make
a consistent SQLite backup, install the wheel and migrate. Historical row counts
must match, and API readiness must pass before restarting collection. Existing
provider dependencies are preserved with `pip install --no-deps`.

On failure before collection resumes, restore the reviewed previous wheel and
database together. If new observations exist, retain the live database for
investigation instead of silently discarding them. Timers are restored in all
cases. Following success, run the real alert evaluator and heartbeat; never
fabricate evaluator freshness or send a synthetic healthy heartbeat.

After deployment inspect readiness, worker heartbeat, scheduled-job deadlines,
refresh completion, notification queue/delivery errors and external heartbeat
acknowledgement. A successful smoke test does not establish future batch capacity.

## October 10 reliability policy

- Cinema City requests remain serial across all venues. Post-request spacing is
  now 2 seconds; 403/429 block cooldowns remain. Measure future peak batches.
- Alert evaluations deliver at most 4 messages, prioritizing service openings,
  upcoming screening openings, recoveries, then older screening openings.
  Pending messages without a failed attempt are queue information, not a delivery
  outage. An actual send error remains actionable. Queue age uses enqueue time;
  a queue older than 60 minutes is separately reported as stale backlog. No new
  delivery starts once the evaluation has used 30 seconds; remaining messages
  stay pending. HTTP timeouts are per phase, so four sends are not assumed to
  have an eight-second total limit each. The service's 60-second limit remains
  the outer bound for pathological network stalls.
- Incident reporting loads observations for event revisions with a failure,
  retaining earlier successes needed to establish expected sales cutoffs.
  Covering indexes avoid repeated full historical screening scans.
- A verified provider statement directing ticket sales exclusively elsewhere
  establishes an external-ticketing exclusion for the exact cinema/venue/event/
  start revision. Failed attempts remain stored and can be inspected, but the
  incident is retired with that reason rather than marked recovered. Neither
  0/0 numeric counts nor an arbitrary unavailable page proves this classification.
- Kinoteka adds `Bilety u organizatora` only from that explicit provider statement.
  The public API marks the exact excluded collection unsupported while preserving
  past attempts. Ordinary numeric checks retain descriptive invalid-count evidence.
