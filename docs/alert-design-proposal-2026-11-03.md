# Alert redesign proposal — November 3, 2026

Original assessment/proposal. Subsequent implementation and activation evidence:
[alert clarity and bounded repairs](alerts-2026-11-03.md). Evidence below describes
the read-only investigation before those changes.

## Follow-up evidence

- Amondo `Bez końca`, November3 21:00 CET: scheduled T−24h and T−12h
  observations both `listing_absent`, no seat counts. Successful observations for
  show33734 on earlier dates are different screenings and cannot supply tonight's
  capacity/count. Greyed purchase UI plus an empty repertoire is evidence of
  unavailable booking, not a measured sold-out count.
- `Do utraty tchu`, November2: repeatedly absent from new schedules, retained as
  unconfirmed; stale checks skipped. Likely removed from programme, but reason
  unestablished. Reconcile as listing withdrawn/unconfirmed with retained history,
  not as sold out or a stopped worker.
- Live VPS recheck of existing Luna adapter for November5 succeeded:16 raw rows,
  eight distinct screenings after the collector's existing desktop/mobile
  deduplication. Overnight final scope error was `ConnectError`.
- Live VPS recheck of existing Wisła MSI adapter for November7 succeeded: one
  screening, `Zobaczysz wszystko - napisy`,20:00 CET, event115353. The public
  repertoire independently displayed20:00 during this check. An earlier web-cache
  rendering displayed19:30; do not treat cached search text as live schedule
  evidence. Overnight empty listing does not establish persistent parser failure.
- These read-only rechecks did not publish updates or clear stored incidents.

## Truthful availability model

Preserve measured observations. Never insert artificial zero-available/full-capacity
rows on a failed request. Even a prior count followed by disabled booking could
mean holds, withdrawal, advance sales suspension or a changed event. If provider
explicitly confirms sold out, store that categorical evidence with observation
time and origin; capacity and paid ticket count can remain unknown. Any optional
inference must be a separately labelled derived classification, excluded from
measured occupancy totals by default. Transition time is an interval between
checks, not the exact time of the first failed request.

## Notification contract

Each message answers: what changed, which scope, what is unavailable now, whether
other collection works, what recovery/retry will happen, whether action is needed.

- **ACTION NEEDED:** worker/API unavailable, repeated critical backup failures,
  imminent storage limit or approaching final-window collection loss. No blanket
  fixed delay when a time-critical final snapshot is at risk.
- **PARTIAL COLLECTION:** persistent failure for an exact cinema/date or screening
  after its bounded retries. Include plain-language cause and preserved-data age.
- **BOOKING UNAVAILABLE:** provider availability evidence; do not call it a system
  outage or assert sold out without explicit evidence.
- **RECOVERED:** only after a successful observation of the affected scope. Include
  failure time, recovery time and whether the same snapshot was recovered or an
  earlier snapshot remains missing. If an alert was sent, send its recovery.
- **HISTORY/ADVISORY:** known cutoff, historical missed snapshot, stable capacity
  warning and single quickly recovered transport failures belong in status/history
  or an optional digest. Do not repeatedly page for an unchanged condition.

Default message: headline; cinema/film/date; cause in ordinary language (HTTP code
optional); impact; retry/action; relevant repertoire or booking URL. Aim for5–7
short lines. Keep stack/exception chains, response paths, all attempt timings and
sanitized response bodies in the detailed status command. Do not append the whole
open-issue list to every message; use at most a short current-only count.

Group issues by cinema/date for schedule collection and exact event/start for seat
collection. Show new, persisting, recovered and historical states separately.
Do not send both whole-service stale and partial alarms for the same recent,
completed listing-uncertain batch. Retain actual uncertainty and genuine failures.

## Repair order before enabling the new presentation

1. Fix service evaluation to use last completed batch while a new batch runs;
   separate listing uncertainty from technical failure in health predicates.
2. Add a bounded per-scope recheck queue for failed/uncertain horizon dates, with
   provider pacing, expiry and no overlapping full refresh. Existing collector
   already retries transport errors once after5seconds; do not remove it or loop
   until success. Recheck success must publish verification and close the scoped
   incident, not merely change its display.
3. Reconcile removed listings and booking-unavailable classifications without
   changing raw seat counts or claiming paid occupancy.
4. Introduce the short message format and severity/notification policy with
   meaningful tests for alert/retry/recovery and unchanged-state deduplication.
