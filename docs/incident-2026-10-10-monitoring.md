# October 10 monitoring and collection investigation

Read-only investigation after the API catalog deployment. All times below are
Europe/Warsaw (CEST). No application, timer, notification or network settings
changed during the investigation.

## Ten-minute Healthchecks failure

- 19:12:49.751: alert evaluation completed successfully.
- 19:27:39.989: next evaluation started.
- 19:28:07: API deployment stopped this in-progress evaluation (SIGTERM).
- 19:37:52.292: heartbeat explicitly sent failure because no evaluation had
  completed within 25 minutes; Healthchecks acknowledged HTTP200.
- 19:42:52.532: another failure heartbeat; evaluation completed at19:42:52.714,
  just after the heartbeat read its state.
- 19:47:52.787: successful heartbeat acknowledged; subsequent19:52:55 also
  acknowledged.

The local records explain a10minute failure interval. There was no heartbeat
attempt gap over6minutes among the650latest attempts inspected. Healthchecks
remote incident history was not independently retrieved. During the inferred
alarm interval, seat observations included79successful counts,3booking-only
observations and1sales-unavailable response; this was not a10minute collector
outage.

Deployment used `systemctl is-active --quiet` to guard against running operations.
The alerts service is Type=oneshot: while executing it can be `activating`, which
that guard does not treat as active. The deployment then explicitly stopped it.
The short service pause therefore had a delayed monitoring consequence.

Prevention: quiesce timers, inspect ActiveState/SubState and let in-progress
operations finish before replacing their package. After deployment, run a real
alert evaluation to completion before checking the external heartbeat. Keep
genuine stale/failed evaluator detection; do not fabricate success records.

## Frequent notifications

At approximately19:55,3opening and4recovery messages were queued. The evaluator
sends at most2messages per15minute run (8/hour). All recently inspected delivery
logs succeeded. Some queued messages describe the earlier18:49–18:51IPv4 incident
from the DNS configuration work, already documented separately. Historical
unresolved alert_state rows are not the current upcoming-screening issue count.

Current report:4unresolved upcoming screenings,1service issue (delivery pending):
Kinoteka festival entry tonight; Kinoteka The Social Reckoning and Primetime
tomorrow (earlier DNS failures, no later scheduled success yet); Elektronik Pompa
tomorrow (provider explicitly reports tickets unavailable, not proved sold out).

Prevention: distinguish throttle backlog from delivery failure; prioritize current
service incidents over historical notifications, and consider a bounded digest
for incidents/recoveries sharing one network interruption. Preserve actual
failure/recovery timestamps and do not discard historical observations.

## Genuine Cinema City missed windows

15missed jobs in the24hour report, all Cinema City; no overdue unfinished jobs
when inspected. Four near-start batches today:

| Due time | Completed | Missed | Total |
| --- | ---: | ---: | ---: |
| 10:05 | 21 | 2 | 23 |
| 10:10 | 19 | 4 | 23 |
| 14:35 | 18 | 4 | 22 |
| 14:40 | 20 | 5 | 25 |

Shared Cinema City queue retains a5second post-request idle period and serial
requests. These batches cannot reliably fit their120second start windows. Logs
show increasing queue delay despite mostly sub2second responses; a database_busy
claim deferral also occurred at14:42:21. Health-report read transactions lasted
approximately9–11seconds, so reducing report read-lock duration is also relevant.
Do not interpret these missing snapshots as provider outages.

Prevention: measure request budget and revise pacing/burst dispatch without
unbounded provider concurrency; protect final pre-start windows. Inspect database
contention separately. Overall scheduled window coverage at19:53 was
7387/7447=99.2%; this does not erase the15missed windows.

## Kinoteka festival entry

Event7ff2cd9f-3a62-4f17-8162-96e88b99fc66, listed23:55:
Warszawski Międzynarodowy Festiwal Filmowy. A direct occupancy read returned
HTTP200, seatsLeft0,totalOccupied0,occupiedSeats[]. That establishes no usable
positive capacity, not a sold-out screening. Current checker returns invalid_data
without explanatory diagnostics. Possible non-seated/promotional entry remains
an inference pending screening-detail evidence.

Prevention: capture safe response diagnostics and inspect event type before
classifying as booking-only or excluding from seat planning. Never count0/0 as
successful numeric availability.

## Current infrastructure

API and seat worker active, no failed systemd units at initial inspection.
Latest main refresh complete; last three runs complete. Horizon status complete.
Public DNS resolvers1.1.1.1/9.9.9.9 remain configured onens3, cinema-dns active.
DB173158400bytes (~165.1MiB),31GiB disk free; no current storage warning.
Recommended next work: deployment/evaluator lifecycle, alert backlog clarity,
Cinema City burst capacity and short health reads, Kinoteka event diagnostics.

## Remediation verification

The user subsequently authorized fixes. The managed updater now waits for
activating/active/deactivating/reloading oneshots and postpones if busy; actual
alert evaluation must succeed before its post-deployment heartbeat. Queue
waiting and delivery failures are distinct, with service/upcoming alerts first
and at most four deliveries per evaluation. Cinema City serial spacing is two
seconds; no parallel requests within the chain were introduced.

Production-copy migration retained historical row counts, passed SQLite integrity
and foreign-key checks, and produced an approximately 181 MiB database. All 210
incident episodes matched the previous query's evidence. Health-report wall time
was 1.56 seconds, down from about 10 seconds. This reduces lock exposure but does not
promise zero contention or future peak-batch success.

The Kinoteka festival detail page explicitly states ticket sales exclusively at
festival box offices and on the organiser's website. This supports exact-event
external-ticketing exclusions, not a numeric 0/0 seat observation or a fabricated
recovery. Invalid counts for other events remain errors with explicit diagnostics.
Deployed 20:46:50 CEST after the running refresh finished. Worker maintenance 8 seconds;
updater total 13.59 seconds. All 84 installed Python assets match the wheel. Schema,
quick_check, foreign_key_check and four live API routes passed. Live health report
1.94seconds; zero service issues, queued notifications and failed deliveries.
Worker heartbeat below one second; no overdue unfinished jobs. Fifteen historical
misses remain, alongside three unresolved upcoming screening incidents. Exact
Kinoteka revisions with earlier network failures responded successfully to
read-only diagnostics; these do not replace missing scheduled observations or
fabricate recovery. New managed backup includes 0015 and two festival exclusions.

Offsite upload/restore verification completed 20:49:45 CEST. Whole-file checksum,
integrity/foreign keys, schema, historical counts and repository check passed.
Cloud storage approximately 141 MiB, below warning/budget thresholds.

Initial production collection:28scheduled successes after restart, eight Cinema
City jobs at20:50CEST all done, no newly missed windows. All seven timers active,
worker heartbeat0.4seconds. Future larger batches remain a validation requirement.
