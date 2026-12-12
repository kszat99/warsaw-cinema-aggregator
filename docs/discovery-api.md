# Discovery API and background collection

November 3, 2026. Backend implementation; current public frontend is unchanged.
Activation evidence is recorded at the end after deployment.

## Public reads

`GET /api/v1/discovery` returns three independent, maximum-ten-item lists:
`popular`, `arrivals`, `upcoming`. There are no date/cinema filters on this route;
the scope is all tracked cinemas. List ordering is not a suggested page layout.
The frontend may show five posters on a wide screen and an appropriate smaller
number on phones. It need not make another request to reveal the remaining items.

Each list reports generation/attempt times, window boundaries, status, source
publication, and items. States are `not_ready`, `ok`, `stale`, `update_failed`.
Empty `not_ready` is distinct from a successfully generated empty list. A failed
refresh retains its previous items and actual generation time. Public reads do not
perform external requests or compute historical rankings.

Items contain stable identity references, Polish/display and original titles,
posters, available metadata, rating links and film-specific screening links.
Ranked items also contain unavailable-seat totals, measured/known screening counts
and the earliest/latest sample times. `excluded_screenings` exposes known booking
events with missing/conflicting identity attribution; it is not a fabricated
zero-seat measurement. Per-item measurement coverage is conditional on identified
screenings and is not a completeness claim for all Warsaw cinemas.

`GET /api/v1/movies?film_id=<32-character internal film ID>` filters before movie
pagination and preserves existing language/version grouping and cinema/date
filters. Discovery's `screenings_url` uses this exact reference, never a loose
title query. Upcoming films without a local film record have a TMDB ID but no
local screening/rating link yet; missing links are not invented working endpoints.
Existing `/api/v1/films/{tmdb_id}/ratings` supplies stored scores and the official
Letterboxd embed descriptor separately. No histogram buckets are fabricated.

## Local-list publication

`cinema-discovery` reads retained publications and compact screening/film history.
First discovery facts are persisted in `film_discovery` and backed by retained
screening evidence. They describe the earliest evidence available to this system,
not an assertion that a film was never shown before collection began. Metadata
discovery time and screening start time remain separate facts.

The seven-day popularity window ends at today's Warsaw midnight. It is computed
in local calendar days, including DST transitions. One final valid scheduled seat
observation per exact cinema/event/start contributes; observation offset must be
eligible under the current venue policy and attempt must lie within its scheduled
window. Diagnostics, failed attempts, late attempts, booking-only responses and
obsolete post-cutoff offsets do not create numeric occupancy. A later failure does
not erase an earlier valid eligible sample. Repeated observations/publications do
not multiply the count. Conflicting film identities on an event are excluded.

Partial coverage is accepted and exposed. The metric is **observed unavailable
seats**, including holds and blocked seats, not confirmed sales. No hall-size
normalisation or weighted analytics ranking is introduced.

Arrivals are first discovered within seven days and still have upcoming listings.
Upcoming availability uses film links in the current publication. An unchanged
screening inherits its exact prior film link on publication when the prior
metadata agrees. Discovery can use older evidence for first-seen history.
They are explicitly new in our listings, not verified national premieres. No
re-release badge is inferred merely from age, title or missing release data. A
verified re-release classification and separate returning-film placement remain
future work. Some first-seen arrivals can therefore be older films; the API does
not claim that their production/release date is recent.

First-seen facts are backfilled once at migration and updated incrementally during
film enrichment. Normal list rebuilding reads only relevant history and retained
publications, rather than loading the full lifetime archive. Local lists rebuild
at most once per hour unless schedule publication or film metadata revision
changes. Read transactions use small pages; parsing and ranking
happen outside them. First-seen writes are batched and list payloads validated
before short atomic replacements. Source revision is rechecked before publication.

## Upcoming pipeline

Initial discovery runs immediately when a shared TMDB request slot is free.
Later cycles begin from 02:00 Europe/Warsaw daily. Two discovery pages collect
Polish theatrical candidates and international-fallback candidates. Up to 40
deduplicated candidates are sorted by global TMDB popularity; release-event
responses are verified in that order until ten qualify or the bounded pool ends.
This is a bounded recommendation shortlist, not an exhaustive worldwide release
catalogue or a Polish anticipation measurement.

Keep films already released abroad if their Polish general theatrical date is
upcoming. Prefer the earliest recorded Polish general theatrical release date;
otherwise use the earliest recorded international theatrical date and an explicit
international label. The selected date must be after today and within 90 days.
Limited releases and general releases stay distinct in `film_release_events`;
festival premieres, digital and TV dates do not masquerade as theatrical dates.
Polish availability is unconfirmed when only an international fallback is known.
Advance-booking listings do not disqualify a candidate.

`discovery_upcoming` persists stage, candidate pool, position, collected results,
lease, retry count and next eligibility. Only a completed cycle replaces the
public upcoming list; readers never see a half-finished candidate batch. Film
release events are latest observed source data, not guaranteed distributor dates.

Each poll performs at most one TMDB request and shares `rating_provider_state`
with the ratings worker. Minimum 60-second spacing survives restarts. 401/403/429
pause the provider for at least a day, respecting longer Retry-After. Other errors
retry hourly, resetting an unsuccessful stage after three attempts and waiting a
day. Last-good list stays available. Initial collection normally needs at least
12 request slots and may take longer if candidates fail eligibility or ratings
are using slots. No new third-party calls occur on a website visit.

## Operations

Schema `0019_discovery` adds first-seen facts, three bounded list rows, staging
state, latest release-event facts and a worker heartbeat. No dependencies added.
The existing seat data and collection policies are not modified.

`cinema-discovery.timer` polls 61 seconds after the preceding oneshot finishes.
Service runs as `cinema-pilot` with 512 MiB memory and 20% CPU limits, 90-second
timeout, and the existing protected TMDB configuration. No user email is sent.

After `/var/lib/cinema-pilot/discovery-enabled` is installed, normal health reports
include discovery status. Worker heartbeat over 15 minutes, failed list updates,
local list age over two hours, or upcoming list age over 36 hours need attention.
Initial upcoming collection has a grace period; `not_ready` is visible through
the API. Existing owner alert delivery reports this as discovery enrichment, not
a cinema seat outage. To deliberately pause this feature, disable the timer and
remove its enablement marker; do not erase errors to make monitoring green.

```sh
sudo journalctl -u cinema-discovery.service -n 10 --no-pager
```

Email subscription endpoints, safe flexible matching, sender-provider setup and
legacy subscription migration are the next separate implementation stage. The
Google Apps Script's live matching remains unchanged by this release.

## Verification and activation

December 2 recovery policy: SQLite BUSY/LOCKED during local-list calculation or
an upcoming-provider step defers that work to the next normal timer poll. The last
published lists stay available. Other errors still fail visibly. A provider budget
or reservation already committed is retained; this does not immediately replay
requests or bypass pacing. Local cache reuse requires both popular and arrivals
lists to have the current revision and no build error, so a failed publication can
recover within the same hour. Tests exercise actual SQLite reader/exclusive locks,
including contention at COMMIT and recovery after releasing the lock.

- Full suite: 558 tests passed. Subsequent targeted discovery/health/alert checks
  passed after final validation/query changes. Strict backend typing, configured
  lint and source/configuration secret scan passed (250 files, zero findings).
- Production-copy rehearsal preserved protected history-table counts and passed
  SQLite integrity. Initial calculation processed 27,508 distinct screening
  revisions and 669 film identities, producing ten local items per list.
- Final migration rehearsal: 0.388 seconds, 676 first-seen facts backfilled, six
  protected history-table counts unchanged, SQLite integrity `ok`.
- Final production-copy build under the actual 20% CPU quota: 18.489 seconds,
  160.4 MiB peak process memory, longest read transaction 201.3 ms. Processed 8,594
  relevant revisions and 417 relevant film identities instead of the entire
  archive. Ten items per local list; 61 known booking events excluded from numeric
  attribution, including 58 with conflicting historical film identities.
- Production activation verified November5: schema0019, discovery timer enabled,
  worker healthy, all three lists have ten published items. See the
  [operational review](operations-review-2026-11-05.md) for source timestamps, API
  checks and the Lalka identity conflict requiring repair before public display.
