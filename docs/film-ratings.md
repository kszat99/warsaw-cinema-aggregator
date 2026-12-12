# Film ratings collection

## December 2 — stored Polish descriptions

Schema0022 adds a latest-value `film_descriptions` record per verified TMDB identity
with Filmweb ID, Polish text, author when supplied, source URL and checked time.
The Filmweb entry in `/api/v1/films/{tmdb_id}/ratings` includes an attributed
`description` object or null. It remains a read-only database endpoint.

Unique matching previews already contain `plot.synopsis`; the worker now retains
that text only for the accepted candidate. Known Filmweb matches without a checked
description receive one preview backfill in the existing minute-paced queue. Empty
synopses are recorded as checked, preventing repeated extra requests. Normal later
rating updates still use the rating-only endpoint. No nightly description-specific
request stream is added. A description-only update preserves the rating's score,
vote count, histogram and checked timestamp. Errors retain the previous values and
use the existing provider cooldown/backoff. Descriptions are plain text, bounded to
4000 characters and escaped by the prototype. Original-language titles remain as
film metadata; the description language is explicitly `pl`.

The prototype renders the Polish synopsis in film details with a Filmweb link.
This supplements the previously retired cinema plot fields; their old stripping
policy remains, so screening-specific Q&A/marketing text does not become a global
film synopsis.

## December 2 — Filmweb integration

Filmweb joins the same durable worker/provider budget as Letterboxd: new active
films receive an initial lookup, subsequent refreshes are spread across 00:00–06:00
Warsaw time, values older than 48 hours may catch up during the day, and inactive
films stop refreshing. Each poll performs at most one Filmweb request, with a
persisted minimum 60-second gap. HTTP 403/429 pauses the provider for at least 24
hours (longer Retry-After wins); transient errors use the existing backoff/circuit
breaker. Failed updates preserve scores, counts, histogram and their original time.

Initial matching uses separately paced search and preview requests. Search uses the
original title, with one Polish/display-title fallback. Only exact normalized title
candidates qualify; up to four are checked individually. A unique candidate must
match title, production year and at least one named director. Where our production
year is absent, exact original title plus a named director and a unique verified
candidate are required; matching on the Polish/display title alone is insufficient.
Production inspection found original title/director for 122/124 active films but
production year for only 56. This fallback does not weaken known-year comparisons.
Ambiguous/missing
metadata produces `identity_unverified`, retried after seven days and shown as
`unmatched` in health, rather than a provider outage. Candidate evidence and search
progress survive restarts. A verified numeric Filmweb ID is reused for later rating
requests. This first version does not depend on Wikidata availability.

Schema 0021 preserves existing ratings/provider budgets, adds Filmweb provider
state, matching evidence and histogram JSON. The ratings API includes a `filmweb`
entry with scale 10 and `histogram.kind=buckets`, ten ordered counts, first_rating=1
and rating_step=1. Omitted histogram fields are zero only when all buckets still sum to the returned
vote total; explicit nulls, invalid values and mismatches fail validation. Pending/unmatched
histograms are `not_available`; averages with zero votes remain null. Letterboxd
continues using its official external embed; TMDB does not expose a histogram.

The desktop prototype labels Filmweb separately and renders its numeric histogram.
It still uses a manually refreshed API snapshot; it is not the deployed public site.

Filmweb endpoints are unofficial and subject to change. Its terms restrict bot
requests and reuse. Low volume is a load-control measure, not provider permission.
The owner explicitly requested this integration after discussion of that caveat.
No login, challenge bypass, proxy rotation or paid service is added.

Typical initial collection needs three requests per matched film (search, preview,
rating), so a 124-film backlog needs at least 6.2 hours at the minute budget and
longer with timer overhead, fallback searches or extra candidates. Initial lookups
can continue during the day; they are not all expected to finish immediately.

November 25 repair: preserve a film's rating eligibility until its last known
upcoming start when new publications temporarily lack metadata links. Updates
older than 48 hours can catch up during the day under the same minute spacing
and provider cooldowns. Normal refreshes continue during the nightly window.

Implemented November 3, 2026. This is optional enrichment, independent of seat and
schedule collection. The existing website does not display these fields yet.

## What is stored and served

- TMDB: published average (out of 10), vote count and check timestamp.
- Filmweb: published average (out of 10), vote count and ten numeric histogram
  buckets, with a verified Filmweb ID and persisted matching evidence.
- Letterboxd: published weighted average (out of 5), rating count, optional review
  count, verified film URL and check timestamp.
- Only the latest successful values are retained. There is no rating-over-time
  dataset. Failed refreshes retain the last good values and their original timestamp.
- Missing/unpublished ratings remain null; they are not zero-star ratings.

`GET /api/v1/films/{tmdb_id}/ratings` reads SQLite only. Programme film objects
include a `ratings_url` when they have a verified TMDB identity. A page visit never
triggers an upstream request. The endpoint reports source scales, freshness and
the latest update outcome separately.

TMDB's movie details response does not expose a distribution histogram. Its
histogram capability is `not_exposed`. Letterboxd's capability is `external_embed`,
with its official histogram iframe URL. The server does **not** download or store
Letterboxd histogram buckets: its chart endpoints returned 403 in VPS tests. The
official embed rendered together with the Filmweb chart in the desktop prototype.
Final deployed frontend sizing/CSP still need verification during its rollout.
Preserve Letterboxd branding and load it on demand.

Official references: [Letterboxd embeds](https://letterboxd.com/about/embed-our-ratings/)
and [TMDB movie details](https://developer.themoviedb.org/reference/movie-details).

## Scheduling and request limits

The planner deduplicates verified TMDB identities across currently upcoming
screenings within 14 days. It reuses enrichment only from the exact same screening
revision, not a similar title. Complete cinema metadata no longer prevents a
verified TMDB identity lookup. Ambiguous identities remain uncollected.

New eligible films receive an initial lookup during the day. Subsequently, active
films refresh across **00:00–06:00 Europe/Warsaw**, with deterministic per-film
slots. Films without upcoming screenings stop refreshing; their stored values stay.
Programme publication and metadata changes trigger replanning on a later poll.

`cinema-film-ratings.timer` polls approximately every 61 seconds after completion.
Each poll makes at most one request to each source. A durable provider budget
enforces at least 60 seconds between requests, including URL resolution and after
restarts. Initial Letterboxd collection normally needs two separately paced
requests: resolve the TMDB ID, then read the verified film's JSON-LD. The resolver
does not guess slugs from titles. Daily refresh normally needs one request per film.

At this pace, 74 initial films take roughly 75–90 minutes for TMDB and 2.5–3 hours
for Letterboxd, depending on request duration and failures. The nightly window has
an upper bound below 360 requests per source; this is a capacity bound, not a
guarantee of coverage. Backlogs remain pending and freshness monitoring exposes
delays. Increase neither concurrency nor request frequency to defeat blocking.

403/429 responses pause the affected provider for at least 24 hours, respecting
longer Retry-After values. Repeated transient provider failures open a shorter
circuit breaker. Per-film failures back off, 404s wait seven days, and unpublished
ratings are checked on a later night. Redirect loops are bounded. No challenge
bypass or automatic retry storm is used.

## Operations

The oneshot runs as `cinema-pilot`, with resource limits and existing root-managed
TMDB configuration. No new external paid service is required. Network requests
happen outside SQLite write transactions. Schema revision `0018_film_ratings`
adds the latest-value queue and persisted provider/worker state.

`sudo cinema-pilot-health` includes the worker heartbeat and per-source collected,
active and stale counts once `/var/lib/cinema-pilot/ratings-enabled` exists.
Heartbeat older than 15 minutes, provider cooldowns/configuration failures, and
eligible values still missing/stale after 48 hours require attention. These are
ratings enrichment issues, not proof of a cinema collection outage.

Inspect recent polls:

```sh
sudo journalctl -u cinema-film-ratings.service -n 15 --no-pager
```

Inspect stored values (timestamps are UTC epoch milliseconds):

```sh
sudo -u cinema-pilot sqlite3 -header -column /var/lib/cinema-pilot/cinema.sqlite3 \
  'SELECT tmdb_id,source,score,votes,outcome,checked_at_ms FROM film_ratings ORDER BY checked_at_ms DESC LIMIT 20;'
```

Disable the timer to pause collection; remove the enablement marker only when
deliberately deconfiguring the feature. Do not erase errors or overwrite timestamps
to make monitoring green.

## Verification

- 547-test full suite passed; the final queue-priority regression also passed in
  the 16-test ratings suite. Strict typing, configured lint and source secret scan passed.
- Consistent production-copy migration preserved all six protected history-table
  counts; integrity check passed. Planning found 74 active verified films in 0.202s.
- Isolated VPS requests returned TMDB 7.94/10 (4,259 votes) and Letterboxd 4.2/5
  (531,259 ratings) for TMDB 81. These are observation-time examples, not fixtures
  asserted to remain current. No production seat data was changed by the rehearsal.
- Deployed November 3 at 13:46 CET using the guarded updater, in 10.81 seconds.
  All six protected history-table counts matched the consistent rollback backup.
  API and seat worker restarted successfully, and the refresh was allowed to finish
  before deployment. The fresh programme registered 73 active verified identities
  (the earlier rehearsal had 74). The first production poll returned TMDB success
  and a verified Letterboxd URL; timer enabled with durable spacing enforced.
- The timer's next eligible poll succeeded at 13:47:49 CET. Live API returned TMDB
  7.94/10 (4,259 votes) and Letterboxd 4.2/5 (531,260 ratings; 97,807 reviews) for
  TMDB 81. API, seat worker and ratings timer were active. Ratings health was `ok`;
  overall health retained separate database/local-backup budget warnings and the
  known Amondo availability incident. The deployment adds a rollback backup;
  no unrelated backup/history pruning was performed in this change.


### December 3 description deployment verification

Production schema0022 is active.96 nonempty descriptions were stored after the
normal worker's first overnight run; the read-only ratings API and Polish local
prototype both displayed the attributed Forrest Gump summary with existing score
and histogram unchanged. All628 tests,79-file strict typing, configured lint and
JavaScript syntax checks passed. Filmweb currently has a provider cooldown after
invalid rating payloads; this is separate from successful description persistence.
Existing values remain readable; further source reads respect the persisted pause.


## December 3 — sparse histogram incident and recovery

Filmweb normally omits zero-valued histogram fields. Our original parser required
all ten keys, so valid responses for low-vote films became `invalid_data`.
Production diagnostic for Filmweb10119622 (Jabłko Adama) returned26 votes and nine
bucket fields summing to26; the absent countVote1 was zero. This was our validation
bug, not evidence of an access ban. Repeated rejections incremented the shared
provider circuit to9 failures and a6-hour pause, delaying other films as well.

The parser now treats absent bucket keys as zero, still requiring integer,
nonnegative counts and exact total agreement. Explicit null/boolean/string/negative
values remain invalid. A film-specific histogram error retains its per-film retry
and prior values, but does not open the provider-wide circuit. Network/HTTP/access
failures keep their circuit and Retry-After rules. Structured `rating_poll_failure`
logs include source,TMDB ID,booking-independent film URL,scope,HTTP status and
histogram error code/counts; they never log raw provider HTML or credentials.

The repaired parser accepted the captured production response locally. After the
guarded deployment, only the diagnosed validation circuit was cleared using an
exact-state check; last_request_ms and all film leases/retries remained unchanged.
The normal worker immediately saved Opowieści z Bucks Harbor,Filmweb10116805:
7.47368/10,38 votes,with sparse zero buckets. Provider failures/cooldown returned0.
Initial lookups/descriptions run all day; ordinary fresh-rating refreshes remain
spread across00:00–06:00 Warsaw,with daytime catch-up after48h. There is no need to
re-fetch every rating throughout the day to prove the timer is running.

Validation after this repair:630 tests passed,including the captured sparse payload,
missing-nonzero-vote mismatch,malformed buckets,per-film failure isolation,prior
rating preservation and retained global transport backoff. Strict typing and lint
passed. A subsequent unattended timer poll also succeeded after the manual first
service start,demonstrating automatic queue progression under the minute budget.


## December 9 overdue refresh handling

Successfully identified ratings older than48hours take queue priority ahead of
new-film matching work once their retry time is due. Per-source pacing, leases,
backoff and site cooldowns still apply; failed updates preserve the last valid
score/votes/distribution. Transport failures now log safe categories such as
read_timeout/connect_timeout, without raw request exceptions or secret URLs.
Health includes overdue source/film links, latest outcome and next eligible retry;
rating alerts explain these instead of only stating that enrichment needs attention.
