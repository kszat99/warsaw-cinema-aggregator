# Website data and display specification

Updated: 2026-10-10. Design baseline with implementation progress below.

October10: stored film metadata and typed availability projections are implemented
on GET/api/v1/screenings, with exact start-revision keys, Warsaw date/multi-cinema/title
filters and bounded flat pagination. See docs/public-api.md for the actual contract.
Catalog/date/horizon/scope-coverage endpoints, detail lookup and the new frontend
remain pending. The original review tables below record gaps as found October5;
subsequent rollout notes and docs/public-api.md take precedence for implementation status.
Companion to [the roadmap](ROADMAP_SERVER_APP.md), sections 10 and phases 6–7.

## Purpose and boundaries

Preserve the current website's useful information and browsing controls, then add
seat observations without implying real-time ticket sales or guaranteed availability.
The API reads stored data only; opening, filtering or refreshing the website must
never trigger a cinema request. Collection remains independently scheduled.
This document does not change the public page, VPS services, database or schedules.

Reviewed the live [GitHub Pages website](https://kszat99.github.io/warsaw-cinema-aggregator/)
and local `index.html`, `app.js`, legacy builder, server contracts/repository,
collector, seat adapters, jobs and migrations. The live page displayed October 5–18
in its date selector. Requirements below include behavior found in source, even
when not exercised through every live control.

## 1. Existing website: minimum feature parity

| Existing information or behavior | Required data / rule for the new website | Current storage / API support |
| --- | --- | --- |
| Movie heading | Display title plus normalized grouping/search title; preserve event qualifiers and original source title | `title_raw`, `title_norm` in screenings and ScreeningView |
| Poster, including No poster fallback | Nullable validated poster URL; fallback also on image-load failure | `poster_url` exists; legacy builder enriches through TMDB, server collector does not run that enrichment |
| Runtime badge | Nullable positive duration in minutes; omit unknown runtime, never show 0 min | `duration_min` exists; API converts legacy zero to null |
| Showtime and selected date | Timezone-aware start instant; display and calendar boundaries in Europe/Warsaw | UTC-backed `starts_at`; current frontend slices strings and must change before consuming UTC API times |
| Cinema name and tooltip | Catalog ID and display name, including deliberate restrictions such as Sadyba IMAX-only | `cinema_id`, `cinema_name`; configured catalog required independently of returned screenings |
| Original, Subtitles, Dubbing, Voice-over, UA | Preserve language/version code and readable label; unknown codes remain visible, not silently converted | `language` exists; these codes mix translation mode and language, not a complete audio/subtitle-language model |
| 3D, 4DX, IMAX and hall/event tags | Preserve source tags per screening; do not strip hall or special-program qualifiers from titles without another visible home | `tags` exists; no separate reliable hall field today |
| Clickable screening opens booking page | Nullable safe absolute HTTP(S) URL and distinction between direct booking and repertoire/detail links | `booking_url` exists; link kind is not structured today |
| Date chips and scrolling | Available dates derived from published dataset in Warsaw time; report horizon and coverage separately | Existing endpoint lacks date metadata and date filter |
| Title search | Search both normalized and original titles; case-insensitive; preserve `?q=...` deep links | Frontend currently filters entire JSON; API currently lacks search filter |
| Search all dates | Search the available horizon, grouped by movie then date; preserve `?all=1` and `?all=true` | Frontend implemented; API horizon/filters/group completeness still needed |
| Cinema dropdown | Alphabetical venue list, name search, multiple selection, All / none visible control and selection summary | Frontend implemented; API currently accepts only one cinema ID |
| Movie ordering | Alphabetical displayed title; screening times ascending; all-dates view has ascending date groups | Existing API orders individual rows by start/ordinal, not movie groups |
| Last Sync indicator | Separate publication timestamp from actual cinema/date verification and seat observation timestamp | Snapshot generated/imported timestamps plus row `scraped_at` exist; do not call merged snapshot publication a successful refresh of every venue |
| Loading, no matches and load errors | Distinct loading, no matching results, incomplete coverage, unavailable service and retained previous-data states | Legacy states exist; new API client must preserve last usable data on refresh failure |
| Email movie-alert shortcut | Preserve external form and explanation of confirmation, persistent and IMAX-only options | Static HTML content; does not require a new subscriber API or moving private subscriber data |
| Contact and project links | Preserve contact and repository links; update hosting/update-frequency wording at publication | Static page content, not database fields |
| Touch/swipe and navigation arrows | Retain access to every screening; a new mobile layout may replace horizontal strips | UI requirement, not new database data |

**Selection clarification:** legacy empty selected-cinema array means all venues,
so deselecting the last checkbox returns to all rather than an empty result. The new
client should use an explicit all-versus-selected mode; selecting none should show
no matches and an obvious reset action. Preserve the useful bulk selection control
without reproducing this ambiguity. Catalog names must remain available even if a
venue has no rows or its refresh fails.

## 2. Separate screening details, provider evidence and collection health

A screening contains three independent dimensions:

1. Schedule: title, venue, version/tags, start instant, booking URL, and when the
   source schedule was last verified. Upcoming/started follows the clock, not sales.
2. Provider observation: what a validated booking response said at a particular
   time: counts, unnumbered ticket option, explicit sales unavailable, or confirmed
   closure/sold-out evidence where that provider really supplies it.
3. Collection: latest completed attempt outcome, its time, any scheduled check
   still pending/running/missed, and a safe public explanation if the data is unknown.

A failure is not a provider availability observation. A successful later check can
resolve the operational incident but cannot fill in an earlier missing snapshot.

## 3. Proposed per-screening public fields

Names below are the target design, not a promise that today's endpoint returns them.
Retain all current ScreeningView fields; add a typed availability object rather than
replacing title, language or tag fields.

| Field / object | Meaning and source |
| --- | --- |
| `id` | Existing snapshot-scoped row ID; valid only for its pinned snapshot |
| `screening_key` | New opaque stable key for supported provider + venue + event + exact start revision; no seat join by title/time alone |
| `starts_at`, `scraped_at` | Aware UTC timestamps; display using response `timezone: Europe/Warsaw` |
| `schedule_status` | `listed`, `removed`, or `unknown`; removals require accepted reconciliation evidence, not disappearance from a failed/empty response |
| `booking_link_kind` | `direct`, `repertoire`, `details`, or `unknown`; do not promise direct seat selection for every link |
| `availability.capability` | `seat_counts`, `booking_only`, `unknown`, or `unsupported`; event-specific, not assumed from cinema brand alone |
| `availability.booking_status` | `open_observed`, `sales_unavailable`, `closed_confirmed`, `sold_out_confirmed`, or `unknown`; always tied to evidence time |
| `availability.latest_valid` | Latest valid provider observation: observation ID, kind, attempted/finished time, counts when present and evidence code |
| `availability.last_counts` | Latest valid numeric observation for the same screening revision, or null; can precede a later unavailable/failed check |
| `availability.latest_attempt` | Latest completed check's time, public outcome/category and explanation code; do not let a running row erase completed evidence |
| `availability.last_scheduled_attempt` | Same, restricted to routine jobs; distinguishes a manual diagnostic from scheduled collection |
| `availability.collection_state` | `not_scheduled`, `pending`, `running`, `observed`, `failed`, `missed`, or `unsupported`; derived, not a second mutable incident store |
| `availability.next_check_at`, `next_check_deadline_at` | Earliest active scheduled window due/deadline; null when there is none, not a promise a request will execute exactly then |
| `availability.freshness` | Observation age, latest planned window status and reason for outdated information; separate from schedule freshness |
| `temporal_status` | `upcoming` or `started`, evaluated against response `as_of`; do not infer movie ending from runtime because adverts are unknown |

Numeric observation fields: `available`, `unavailable`, `capacity`, with integer
nonnegative counts, capacity > 0 and available + unavailable = capacity. A numeric
zero is known zero; null means unknown. All three are null for booking-only evidence.
Do not put purchase-limit quantities into capacity. Availability capability may be
unknown before an event's first response; Luna and Elektronik require mode-aware
handling. Past counts can remain available for history without being current sales.

Start-revision identity is essential: a moved event keeps the provider event ID but
gets a different screening_key. Preserve old history; never attach old-time counts
to the revised time. Current screening rows do not store normalized provider identity;
job identity helpers exist. Implement/validate that bridge before joining observations.
Unsupported events need a documented row fallback, not an invented provider identity.
`title_norm` is only a presentation grouping key, not a confirmed movie ID.

## 4. Public display rules and examples

| Situation | Main text and behavior |
| --- | --- |
| Valid counts, seats available | “67 of 69 seats available · checked 10 min ago”; booking action remains available |
| Valid map reports zero available | “No seats available at last check”; can mute the card, but no claim that every seat was purchased |
| Unnumbered ticket option | “Tickets offered · seat count unavailable”; no empty occupancy bar or fabricated capacity |
| Explicit sales unavailable | “Online sales unavailable at last check”; do not label sold out or infer exact cutoff unless stronger evidence exists |
| Explicit provider closed / sold out | “Online sales closed” / “Provider reports sold out”, with checked-at time; never inferred from HTTP 404, missing fields or network failure |
| Failed check with older valid counts | “Last known: 67 of 69 available · checked at 10:00. Latest update failed”; preserve timestamp and useful booking link |
| Failed check without prior evidence | “Availability unknown · could not update”; never 0 seats |
| Pending first check | “Not checked yet”; optional next planned update time |
| Missed window | “Scheduled update missed”; retain older evidence, without claiming upstream failure |
| Unsupported event or venue | “Seat availability not tracked”; show ordinary screening and booking information |
| Start time passed | “Started”; visually mute, but do not equate started with closed sales or automatically disable booking |
| Later unavailability after valid counts | Unavailability is the main state; earlier counts labelled “Last count before sales became unavailable”, accessible in details/history |
| Removed or rescheduled listing | “No longer listed” / revised listing where verified; history stays linked to its original revision |

Every availability label describes an observation, not a guarantee at click time.
Unavailable seats can be held, reserved, blocked or sold. No universal public field
called `bought_seats`. If provider-specific sold flags are studied later, expose their
source/limitations separately; they are not a consistent chain-wide sales metric.
Keep booking links reachable with a “Check cinema website” label for unknown/stale/
unavailable states; no collector error disables purchasing. Missing links are
non-link items, not anchors to `#`. Use text/icons as well as color; muted cards remain
readable and keyboard accessible.

### Freshness is tied to observations and planned sampling

Always display observation time/age. Do not apply a blanket one-minute stale rule:
our provider requests are spaced historical samples, not continuous live checks.
For initial display, distinguish `no_observation`, `sampled`, `update_overdue`,
`update_failed`, and `collection_finished`. An overdue update requires a planned
window whose deadline passed without usable evidence. Diagnostic successes may
provide current counts but do not satisfy a missed scheduled coverage window.
An older sample is explicitly “last known”; no label promises it is current.
After the final routine check, its result is a historical final sample, not an
infinitely fresh view. Expose configured final offset per provider separately from
an experimentally established sales cutoff. Schedule freshness uses successful
cinema/date observation time; retained rows retain their old scrape time.

## 5. Page metadata, filters and pagination

Response metadata should include `as_of` (evaluation time), `timezone`, published
snapshot ID/version and publication time. Do not confuse HTTP response time with
cinema verification. Published snapshots may merge scopes of different ages.

Provide cinema catalog and dates/horizon metadata. Per cinema/date coverage should
say verified, retained after failure/quarantine, elapsed-day retained, or not fetched,
with last successful verification time. “No screenings” requires coverage evidence;
no rows by themselves mean neither a confirmed empty day nor a cinema outage.
Latest global refresh status alone cannot prove every cinema/date was checked.

Initial list filters: Warsaw date, optional multiple cinema IDs and title query;
all-dates searches apply across the advertised horizon. Existing `q` and `all` URL
behavior stays available. Filter and paginate in SQL under bounded limits. Current
endpoint only offers limit/offset, one cinema_id and snapshot_id; the new fields and
filters need implementation. Existing cap: 200 rows per response, offset <= 50000.

Movie cards must not silently show partial screenings because only the first API
page loaded. First implementation may fetch all bounded pages for the selected
scope, pinned to one snapshot, before declaring groups complete. Longer-term movie
pagination must paginate groups first, with complete/paginated screening details,
not slice flat rows then pretend each movie group is complete. Dates/cinemas metadata
must not be derived from just one results page.

Pin the schedule snapshot throughout pagination; retry/reset if it disappears.
Seat data can change between responses: return availability `as_of` and don't claim
pagination freezes seat history. Initial requests can retain existing no-store
behavior; any future ETag/short cache must include seat updates and time-derived
states, not just the schedule snapshot hash. Never fetch upstream on API cache misses.
Visible-tab polling (proposed 60s) only reads our server; pause hidden tabs and back
off failures. This does not make a new cinema observation every 60 seconds.

## 6. Known gaps before replacing the live data source

| Gap found in current implementation | Required decision/work |
| --- | --- |
| Catalog has 23 venues; seat pilot enables 20 | Near-term regular schedule scope now includes Muranów, Iluzjon and Ujazdowski (schedule-only); deployed seed completed 3/3 (11/4/1 rows), verified through stored-data API response construction. Next 46-scope full refresh still needs duration/coverage observation. Unsupported seat tracking must not remove venues from the page. Full 14-day ingestion still pending. |
| Live date selector spans 14 days; near-term refresh fetches today/tomorrow | Deployed daily staged ingestion checks +2 through +13 for all venues; first full pass is running. Real Kinoteka staging/publication smoke passed for +2 and +13. Full-pass coverage still needs verification; near-term refresh and seat jobs continue independently. Empty future dates remain unconfirmed. |
| API can carry poster URLs but server collector lacks TMDB enrichment | Add cached background enrichment/fallback reuse, preserving adapter posters and an honest No poster state; no metadata request in public API handlers. |
| UTC API timestamps versus legacy string slicing | Convert dates/times explicitly to Europe/Warsaw, including midnight/DST tests; don't add a fixed +1/+2 hour offset. |
| Live page showed one Helios UUID as a movie heading | Track title-quality validation/fallback as a schedule issue; do not match/enrich an identifier as if it were a confirmed film title. No source change made in this review. |
| Live Iluzjon link appeared under GitHub Pages rather than its own host | Existing server validator normalizes recognized relative Iluzjon paths; verify actual API/HTML links end to end before cutover. |
| Movie metadata can disagree by event/version | Retain runtime per screening; choose an explicit card fallback and preserve special events, bundles, halls and dubbed versions. No release-date inference from first fetch. |
| Snapshot row IDs are not durable event IDs | Add stable supported-provider start-revision keys, indexed bounded seat joins and detail lookup; old history must survive refreshes and rescheduling. |
| Raw health/collection diagnostics exist in SQLite | Public API needs typed safe summaries. Keep HTML, provider response text, session tokens, private host paths, Telegram IDs and operational stack traces out of public responses. |

No trustworthy ticket price, release date, director, rating, verified movie identity,
separate audio/subtitle languages or guaranteed end time is stored today. These are
later metadata features, not required to preserve the current page.

## 7. Historical analytics: retain evidence, defer chart design

For each screening revision retain provider/venue identity, source title, scheduled
start, observation attempted/finished time, available/unavailable/capacity when
measurable, outcome, job purpose, nominal offset and actual timing. Include original
schedule verification and reschedule/removal evidence. Jobs already preserve planned
windows; observations preserve actual request times and results.

Separate routine observations from diagnostics, attempts from successful windows,
and missing samples from zero occupancy. Latest-per-window retries should not count
as extra ticket demand. An occupancy chart is unavailable/capacity at observed times,
not sales; occupancy may decrease as holds expire. Compare events with compatible
measurement modes/capacities. Record final-sample offset and delay so different
cutoffs are not treated as identical measurements.

Release-week analytics require verified film matching and Polish theatrical release
or re-release/program-run metadata. First-seen is a separate acquisition timestamp,
not release date. This is deferred; don't add guessed release fields now.

## 8. Implementation sequence and acceptance examples

1. Implement the stored-data availability projection and identity bridge with typed
   responses, public-safe evidence codes and bounded reads. Test counts/open,
   booking-only, unknown, explicit unavailable, zero available, retry recovery,
   diagnostic versus routine evidence, missed windows, changed starts and malformed
   evidence. No API request makes provider calls or writes to SQLite.
2. Add query/date/catalog/coverage metadata and prove full movie-group pagination,
   including future dates with no fetched scope and retained failed scopes.
3. Verify 23-venue / 14-day ingestion and close the poster-enrichment gap before replacing the live page's
   data source. Measure horizon ingestion impact and keep collector queues paced.
4. Build mobile UI against these states: 360/390px widths, long Polish titles, absent
   posters, many screenings, keyboard navigation and readable non-color status labels.
   Preserve email-alert shortcut and source/booking links. Test response failures,
   Warsaw midnight and restored filter state on polling.
5. Verify website/API deployment and HTTPS separately. Historical charts and visitor
   analytics follow defined metrics/privacy decisions, not implicit data collection.

This document records the proposed default design. Detailed typed enum names, new
indexes and endpoint compatibility are implementation decisions to validate against
fixtures and real stored provider evidence before publication.
