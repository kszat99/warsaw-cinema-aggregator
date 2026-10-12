# Stored screening, film and availability API

`GET /api/v1/screenings` reads one published SQLite snapshot, linked film payloads
and exact-revision seat jobs/observations. Requests never fetch cinema/TMDB pages,
plan jobs, write observations or run migrations. The existing endpoint and basic
screening fields remain compatible. No descriptions or purchased-seat claims.

## Queries and pagination

- `limit`: 1–200, default50; `offset`: 0–50000.
- `snapshot_id`: pin the returned64-character snapshot ID across pages. An absent
  pinned snapshot returns404; an unavailable/incompatible database returns503.
- `date=2026-10-11`: calendar date in Europe/Warsaw, including DST boundaries.
- `cinema_id=kinoteka`: existing single-cinema filter.
- Repeated `cinema_ids=luna&cinema_ids=kultura`: up to23 cinema IDs. Combining
  single/multiple filters intersects them. Omission means no cinema restriction.
- `q=Żółć`: literal Unicode case-insensitive substring across source/normalized
  titles and stored original film title. `%` and `_` are ordinary characters.

Response includes `as_of`, `timezone`, snapshot publication/import timestamps,
existing schedule collection summaries, `total`, `next_offset` and flat screening
rows. `total` counts screenings, not films. Load all pages in the selected scope
before presenting a movie group as complete. Seat evidence can change between
pages; snapshot pinning freezes the schedule, not later observations.

## Screening fields

Each row preserves source title, language/tags, booking link, start/schedule-check
timestamps and provider screening runtime. `temporal_status` is upcoming/started,
not a ticket-sales closure. `booking_link_kind` distinguishes identified direct
booking links, repertoire, film-detail and unknown links.

`screening_key` hashes validated provider/venue/event/exact-start identity. It
survives snapshot refreshes, but a changed start produces a new key. Unsupported
or invalid booking identities have null keys. No matching by title/time alone.
Confirmed removal evidence can mark a pinned historical row removed.

`film` is null until that snapshot row has a stored enrichment link. Otherwise it
contains film ID, identity status, enrichment timestamp, display/original title,
director, runtime/scope, cast, genres, production year, TMDB ID, poster, missing
fields and source attribution. Cast/genres/director retain stored strings; they
are not guessed entity IDs. Provider poster wins, then stored enriched poster.
Film runtime never overwrites provider screening runtime: base-film duration can
differ from an extended edition. Source links omit query tokens/fragments;
descriptions, matching diagnostics and raw payloads are excluded.

## Availability semantics

`availability` separates capability, observed booking status and collection state:

- `latest_valid`: newest validated numeric, ticket-only, explicit unavailable,
  closed or sold-out observation, with request/finish times and purpose.
- `last_counts`: newest valid numeric sample even if a later update failed or
  reported unavailable. Zero is known zero; null means no numeric evidence.
- `latest_attempt` and `last_scheduled_attempt`: completed attempts only. Running
  requests cannot erase completed observations. Public outcomes/explanation codes
  are allowlisted; HTML, sessions, response text and exception messages stay private.
- `collection_state`: unsupported/not_scheduled/pending/running/observed/failed/missed.
- `next_check_at` and deadline: next active scheduled window, including retry time;
  these are plans, not promises of exact execution time.
- `freshness`: observation age, latest due routine-window state and reason
  no_observation/sampled/update_overdue/update_failed/collection_finished.

Booking-only events expose no capacity. HTTP errors and absent maps do not prove
sales closure or sold-out status. Explicit boolean provider evidence is required
for sold_out_confirmed/closed_confirmed. Sales unavailable remains distinct.
Unavailable seats may be reserved, held, blocked or sold. A diagnostic success
can provide counts but cannot repair a missed routine coverage window.

## Deployment and verification

Migration0014 adds the exact provider/venue/event/start lookup index only. API
handlers enforce read-only connections and require the current schema. Internal
refresh/horizon readers explicitly omit public projections and import only legacy
schedule fields; large schedule rebuilds do not load seat history.

`deploy/cinema-api.service` binds127.0.0.1:8000 only, runs without root and without
notification credentials, and grants read-only filesystem access to pilot state.
It restarts on process failure, uses256MiB/25%CPU caps and lower CPU priority.
Readiness is `/health/ready`; liveness is `/health/live`. Logs use request IDs.
Public HTTPS/reverse proxy, API availability monitoring and frontend integration
remain subsequent delivery work. Do not bind externally to preview this API.

Use an SSH tunnel to inspect from Windows:

```powershell
ssh -i "$env:USERPROFILE/.ssh/cinema_codex_deploy_ed25519" -L 8000:127.0.0.1:8000 ubuntu@51.68.136.108
```

While that connection is open, the browser can request
`http://127.0.0.1:8000/api/v1/screenings?date=2026-10-11&limit=200`.
Change the date as needed. No browser preview is opened automatically by this work.


### October10 deployment evidence

Releasefc96b28, schema0014, loopback unit enabled. Consistent pre-migration backup:
`/var/lib/cinema-pilot/backups/backup-pre-public-api-20261010T171650.sqlite3`.
Rollback wheel: `/home/ubuntu/api-read-model-release/rollback-20261010T171650/`.
Maintenance4.51seconds; counts unchanged across migration. All82installed Python/
migration assets match the reviewed wheel. Live readiness/data reads returned200;
four concurrent50-row requests succeeded in1.30–1.79seconds. Worker heartbeat0.05s,
no overdue jobs, six subsequent successful observations. New managed local backup
was read successfully through the actual API; independent heartbeat acknowledged200.
Full suite388passed, strict changed-backend lint/types and source-secret scan passed.
No public API listener, frontend change, provider request or collection-policy change.

Rollback requires stopping API/writers and using the matching old package/schema.
Migration0014 has an index-only downgrade; preserve observations collected since
rollout instead of blindly restoring the pre-deployment database. Schedule a reviewed
maintenance window and verify schema/backup/API readiness before resuming services.
# Catalog, date coverage and screening details

`GET /api/v1/cinemas` returns all 23 configured venues, including the three
schedule-only cinemas. `seat_tracking_enabled` means collection is configured;
it does not promise numeric seats for every event (Luna and some Elektronik
events are booking-only). Sadyba is restricted to IMAX. This static endpoint
remains usable when the database is unavailable.

`GET /api/v1/dates?start_date=2026-10-11&days=14` returns counts across the full
selected snapshot, not just a screening page. Optional `cinema_id` selects one
configured venue; optional `snapshot_id` pins the schedule publication. Default
start is today's Warsaw date, even with a pinned snapshot, so pass `start_date`
to keep a historical date range fixed. Days are bounded to 1–14. Warsaw calendar
boundaries handle daylight-saving changes.

Each cinema/date has `stored_screenings`, `verification`,
`published_fetch_outcome` and `attempted_at`:

- `verified`: accepted fetch evidence for this exact scope, either freshly published
  or inherited after an exact row fingerprint match.
- `elapsed_retained`: elapsed day retained rather than freshly fetched.
- `retained`: rows survived a rejected/failed scope in this publication.
- `stored_unverified`: rows exist, but this publication lacks scope evidence.
- `unverified`: neither rows nor successful scope evidence is established.

Zero rows **do not establish an empty repertoire**. These are publication
provenance fields, not the current service-health report. Unpublished attempts
and later failures cannot change a pinned publication's verification. New horizon attempts and publication evidence are durable in SQLite. The status
file remains an operational progress report. Older horizon data without durable
evidence remains `stored_unverified` until a normal refresh verifies it.

Additional scope fields:

- `last_verified_at`: timestamp of the accepted source fetch, when known. It does
  not advance just because unchanged rows were republished.
- `verified_source_snapshot_id`: publication that originally accepted the rows.
  This provenance survives expiry of its full snapshot body.
- `verified_source_kind`: `regular` or `horizon`, when established.
- `verification_inherited`: the verified source differs from the requested snapshot.

Inheritance compares a multiset fingerprint of all stored source fields, including
scrape timestamps, with snapshot ID and row ordinal excluded. Matching titles or
counts alone are insufficient. A retained failed scope keeps the previous verified
source while reporting its new published failure outcome. Empty responses remain
unconfirmed; no generic empty repertoire or sales-closure inference is made.

`GET /api/v1/screenings/{id}` accepts the `snapshot_id:ordinal` ID from a list
row and returns the same envelope with one screening, stored metadata and live
stored availability. Missing rows/snapshots return 404; malformed IDs return 422.
The ID identifies a row in one publication. `screening_key` is the stable event
revision identifier, but is not yet a detail-route lookup key. Historical row
lookup continues to work after another snapshot is imported; observations can
continue to change. None of these endpoints makes cinema requests or DB writes.

## External ticketing policy

Verified provider-exclusive external sales exclude only the exact cinema, venue,
event and start-time revision from collection. Its availability capability and
collection state are `unsupported`, with no next scheduled check. Historical
attempts remain inspectable; this classification does not mean sold out or recovered.


## Snapshot retention

Full publication bodies are retained for seven days, with the latest publication
always protected. Expired snapshot IDs and their row details return 404; they do
not return a successful empty repertoire. Restart pagination using the latest
snapshot when a pinned publication has expired. Import audit headers and durable
source/film history are retained internally, but are not served by the expired
snapshot endpoint. API retention does not remove seat observations.


## Grouped movies

GET /api/v1/movies returns complete movie/version groups, with the same date,
cinema_id, repeated cinema_ids and literal q filters as screenings. limit defaults
to 10 (maximum 50); offset counts movie groups, not screening rows. Each group
contains all matching screenings, with original titles, language/tags, booking
links, status and stored availability. total counts groups; total_screenings counts
matching screenings across all groups. Response includes snapshot, as_of,
collection and grouping_revision. The flat screenings endpoint is unchanged.

For every subsequent page (offset > 0), pass both snapshot_id and grouping_revision
from the first response. Expired snapshots return 404. A changed grouping revision
returns 409: restart pagination. Pinning the schedule alone does not freeze ongoing
film enrichment. Availability and other non-membership metadata can still change.

Each group has an opaque ID, title, film metadata, poster_url, title_variants,
screening_count, version and grouping_reason. Ukrainian markers in stored tags,
language or recognised title suffix/phrases produce a separate ukrainian group;
standard covers other versions, whose individual language labels remain intact.
Ukrainian display titles retain their source wording. Script alone is not evidence
of audio/subtitle language. Shared underlying film metadata is not duplicated on
every screening. Provider-specific runtimes appear on individual screenings,
not transferred to all cinemas or editions in the group.

Identity rules use verified TMDB identity and compatible year/director evidence,
then consistent stored provider title with a director or production year. An
unenriched title attaches only to one compatible anchor across the entire pinned
snapshot. Multiple conflicting anchors prevent that attachment. With insufficient
identity evidence, grouping stays within the venue; provisional title-alias IDs
alone do not establish cross-venue identity. Recognised promotional/version labels
are cleaned with the existing poster rules; meaningful subtitles and unrecognised
parentheses remain. Matching is exact after normalization, never fuzzy.

The grouping index uses all rows of the publication so filters cannot hide
conflicting identities. It supports up to 10,000 source rows and at most 5,000
screenings per returned page. Oversized requests return 422 rather than truncating
a movie group. For a large response, reduce limit or use date/cinema filters. A
publication exceeding the source-index ceiling requires an operator capacity
review. Invalid calendar overflow also returns 422. Requests are read-only and
make no provider or TMDB calls.


## Movie response cache and admission limits

Movie responses use a process-local cache: ten-second lifetime from build start,
64 entries, 16 MiB total serialized bytes, four MiB per entry. Larger responses
are served uncached. Age and X-Cinema-Cache (MISS/HIT/COALESCED/BYPASS) expose
response age and reuse; as_of remains the original response timestamp. Browsers
receive Cache-Control: no-store so this internal policy does not introduce an
uncontrolled browser/proxy cache. Seat freshness can lag by up to this short TTL;
source observations already retain their own timestamps.

Every request first verifies schema, retained publication and enrichment references.
The cache key includes all filters/pagination tokens, publication ID, metadata
reference digest and collection-run state. New publications, expiry and enrichment
changes invalidate the relevant response. The build rechecks the context before
storage; changed contexts and errors are not cached. A cached success cannot mask
a missing/incompatible database. Availability writes do not invalidate every hit:
that is the intended ten-second reuse budget. Shared film payloads are immutable
content-addressed records; maintenance must use new payload IDs when editing them.

Identical concurrent cold requests share one build. At most two cold builds run,
with up to 16 waiting requests and at most ten seconds waiting for admission.
Beyond capacity/deadline, the API returns 503 with Retry-After: 1. Clients should
retry with bounded backoff; this is API admission pressure, not a cinema-provider
seat-fetch failure. Hot responses do not wait for cold build capacity.

GET /health/cache reports counts, resident bytes/entries, builders/waiters and TTL
since process start. It includes no query strings, cache keys or cached content.
Keep this operational route loopback-only when introducing a public proxy.
The flat/date/detail APIs and readiness probes remain uncached.
