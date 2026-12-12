# Operations and discovery API review — November 5, 2026

Follow-up: the two identified defects were subsequently repaired; see
[release and verification](repairs-2026-11-05.md). The assessment below records the
pre-repair observations and is retained as investigation evidence.

Read-only production review around 12:08–12:17 Europe/Warsaw. Main health report
covers the preceding 48 hours; saved under
`outputs/operations-review/2026-11-05-health.json`. No collection settings, source
records, alerts, deployments or notification behaviour were changed by this review.

## Overall finding

No general collection or notification outage detected. Discovery and rating
services are enabled and publishing, despite the previous roadmap entry still
describing deployment as pending. Two specific repairs should precede displaying
the new data publicly: Amondo unnumbered events and conflicting Lalka identities.
Native public email subscriptions remain planned; existing Google workflow is
unchanged. Owner Telegram monitoring is functioning.

## Collection and alerts

- 14,559 / 14,594 finished numeric-seat windows successful: 99.8% coverage.
  Zero missed and zero overdue unfinished checks. 104 booking-only windows are
  reported separately. Partial numeric coverage is concentrated in Amondo,
  Elektronik and several Młociny checks; it is not a chain-wide outage.
- Latest short-horizon refresh completed all 46 cinema/date scopes. Latest
  extended refresh completed all 276 scopes: 220 accepted, 56 empty/unconfirmed,
  no current scope issues. Empty/unconfirmed does not establish no screenings.
- Earlier horizon alert followed one Cinema City Bemowo November 12 fetch error
  (`ValueError`); a later complete refresh cleared it. Backup-budget alert also
  cleared. Eight recorded Telegram delivery transitions in the checked journal
  period all succeeded; current queue and failed deliveries are both zero.
- 571 heartbeat attempts acknowledged; maximum recorded gap 5.17 minutes.
  192 completed evaluator runs succeeded; maximum evaluation start gap 15.48 min.
  This is local evidence of acknowledged external pings, not an independent export
  of the Healthchecks notification history.
- No failed systemd units; no database-lock failures, database-is-locked messages,
  Python tracebacks or kill/OOM markers found in the checked main-service logs.
  Reboot-required marker absent.
- 27 recent screening incident groups: 13 recovered, five schedule changes, four
  expected cutoffs, five without later success. Of the latter, four are past events
  and only one is an upcoming actionable screening. Later provider availability
  responses must not be counted as successful numeric seat observations.

## Specific current and historical issues

### Amondo: unnumbered festival event

`UFF: Filmy Krótkometrażowe, Blok 3`, November 5 at 17:30 CET, show ID 34019,
resolved event ID 360461. Three failed attempts are recorded with HTTP404 at
`/api-ui/seats-plan/360461`.

Stored diagnostics already report one unnumbered offer and zero numbered offers.
Fresh read-only checks: `salesInfo` HTTP200, `AVAILABLE_NOW`, not sold out or
finished, one `UNNUMBERED` ticket category with `remainingQuantity: 32`; seat-plan
request HTTP404. Root cause is the adapter assuming a numbered seat map for an
unnumbered event. Route it through booking/quantity availability and avoid calling
the nonexistent map. 32 is remaining ticket quantity, not occupied seats or hall
capacity. Do not fabricate sold-out/occupancy observations or erase failed attempts.

### Lalka: conflicting film metadata affects discovery

Popular list includes provisional current-release Lalka (15,131 unavailable seats)
and a separate TMDB81315 Lalka entry (2,272). TMDB81315 is linked to verified
Iluzjon metadata for the 1968 Wojciech Jerzy Has film. However, retained commercial
screening links also use that identity with metadata naming modern director
Maciej Kawalski and modern cast Marcin Dorociński/Kamila Urzędowska. The modern
payload contains a TMDB-derived 1968 release date despite conflicting provider
facts. This is a genuine identity/enrichment conflict, not safe evidence that the
two popularity entries represent independent films with correctly attributed totals.

Repair identity validation and historical attribution conservatively. Preserve the
real 1968 Iluzjon film and all seat observations. Do not solve it by combining every
same-title film or deleting the provisional identity. The API currently excludes
74 other known booking events lacking safe attribution; that limitation is exposed
as partial coverage, not a collector failure.

### Past availability outcomes

- Amondo Bez końca, November3 21:00: listing absent; no later successful count.
  Historical uncertainty remains, without inventing full occupancy.
- Młociny Kino na obcasach: Przepis na święta, November4 19:00: seven unsuccessful
  windows, provider explicitly reports seats sold out. This is availability
  evidence rather than a Multikino transport outage.
- Elektronik Czas, który nie nadszedł (November4 18:15) and Syrenka Picassa (20:30):
  tickets unavailable at/after start. One further historical identity-validation
  error concerns Pieśni lasu (Mała Sala). Review separately from provider outages;
  unavailable text alone does not prove whether closure or sellout caused it.
- Cinema City PRESENTATION_NOT_FOUND events were classified as schedule changes;
  transient 500/network failures in Cinema City, Luna and Wisła have later success.

## New APIs

Live responses verified for discovery, exact-film movie browsing, readiness and a
sample rating endpoint. All returned HTTP200.

| Data | Current state |
|---|---|
| Popular | 10 items, generated12:01CET; seven completed days October29–November4; partial coverage exposed |
| Arrivals | 10 items, generated12:01CET; first discovery in our listings, including older films |
| Upcoming | 10 items, generated02:13CET; Polish-date preference, international fallback supported |
| TMDB ratings | 96/96 active verified films collected |
| Letterboxd ratings | 82/96 collected; 14 `not_published`, no stale/configuration failures |

Popular leaders observed: Lalka15,131 (subject to identity repair), Zobaczysz
wszystko10,755, Clayface8,629. Upcoming includes Wildwood, Buddy and Avengers:
Doomsday. Already-released-abroad titles are intentionally eligible under the
agreed future-Polish-release rule. Arrivals must retain the label new in our
listings, not new Polish releases.

Discovery read measured71.5ms; ratings8.0ms; readiness5.4ms. Exact-film programme
read measured approximately2.1–2.4seconds on cache miss and43.6ms on immediate
cache hit. These are individual localhost samples, not load-test percentiles or
end-user network timings. The browsing query includes full matching programme
data; its time must not be attributed to the much smaller discovery response.

Letterboxd histogram remains an official external embed descriptor. Local bucket
collection and frontend embedding have not been implemented by these APIs.

## Storage

Database383.48MiB, unchanged in allocated file size from November3 baseline.
Disk free25.62GiB /37.70GiB. Local backup/archive accounting3.89GiB, below its4GiB
warning budget. Verified offsite upload/restore completed November5 at04:17CET;
reported B2 storage including versions approximately736.75MiB.

The256MiB database warning remains open as an early warning; offsite snapshot
limit is512MiB. No current disk-full or backup-stop condition. Stable allocated
size does not imply row counts stopped growing; normal retention remains active.

## Recommended next work

1. Handle Amondo unnumbered ticket offers as availability/quantity observations.
2. Repair conflicting modern/classic Lalka identity attribution and recompute
   affected discovery snapshots, preserving original seat history and evidence.
3. Continue the native email matching/subscriber/outbox/provider stage already
   agreed. Responsive wireframes can use the working API contract; final display
   of popularity data should wait for the identity correction.
