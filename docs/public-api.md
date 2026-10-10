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
