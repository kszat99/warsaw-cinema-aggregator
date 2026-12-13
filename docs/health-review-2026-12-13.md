# Phase B health review, December 13, 2026

Times are Warsaw local time. No deployments, live writes, new cinema requests
or test notifications were performed. See the [operator guide](seat-pilot.md)
for the candidate report format.

## What happened

- Wisła returned an unconfirmed empty programme on December 12 at 19:12 with
  one upcoming listing. The 20:00 WPFG Everest screening had a successful
  observation at 19:58. Only one of the 31 evening same-day responses examined
  since November 12 was unconfirmed empty. Keep the warning policy. The alert
  cleared at 02:00 on December 13. Two subsequent refreshes accepted 17 listings
  for December 13. They do not retroactively verify December 12.
- The stale Muranów quote was for the December 13 13:30 author event for
  *Najlepsza owsianka na świecie*. The booking time check failed seven times.
  At 09:24 the last verified quote was from December 8 and the next retry was
  scheduled for 12:13. Other screenings of the same film have separate prices.
  Keep the quote withheld. The candidate reports individual stale rows without
  changing the existing three-quote freshness threshold.
- On December 11 from 05:45 to 09:15 the alert table recorded 34 Multikino
  timeout episodes and two upstream errors. All 47 logged notification sends
  in that interval succeeded. The four-delivery limit per evaluation and burst
  of opens and recoveries explain queue pressure. Review repeated bursts before
  increasing the send budget.
- Retention failed on commit after 5.06 s at 07:51. The ratings job hit an
  explicit SQLite lock error at 08:36. The health reader held its transaction
  for 7.46 s and 7.07 s respectively during those intervals. Retention succeeded
  at 08:51. Price claims waited up to 3.04 s in the sampled morning logs.
  The earlier ratings warning had already cleared by 08:05. The logs support
  contention as a contributor, without proving a common cause for all warnings.

## Measurements

The deployed report read 1,133 incidents and produced 3,495,903 bytes of indented
JSON during the December 12 evening check. No unrecovered upcoming screening
was found. Morning evaluator logs on December 13 showed 8.05–8.95 s primary reads.

On the same December 13 02:30 UTC server backup, two read-only executions of
the old incident query took 3.658 and 3.395 s for 10,914 observation rows.
The new candidate query took 0.023 and 0.017 s for 586 rows. It selects failures
by attempted time, includes the scheduled offset range and outstanding alerts,
and replays complete event identities. The production database query plan showed
indexed event and job lookups. The backup exercise measured just this SQL.

Separate Windows comparison against `4fed847` used a temporary migrated database
with 550,000 scheduled jobs and observations, ten jobs per event and a timeout
every 481st job. A second connection committed a worker status update after the
first report read began. Two runs per version returned 7,978 successes out of
7,995 finished windows.

| Metric | Baseline | Candidate |
|---|---:|---:|
| Report computation | 2.416–2.471 s | 0.588–0.600 s |
| Primary read transaction | 1.616–1.623 s | 0.466–0.487 s |
| Concurrent writer commit | 1.688–1.717 s | 0.517–0.533 s |
| Default indented JSON | 2,450,188–2,450,190 bytes | 12,342 bytes |

These are local measurements with synthetic data. Production timings also
include separate backup checks, supplementary services and competing workloads.
Recheck primary reads, writer waits, queue age and any failed commits through
a busy evening and the overnight maintenance cycle after controlled deployment.
