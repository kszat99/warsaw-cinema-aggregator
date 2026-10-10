# Production movie enrichment

The hourly `cinema-film-enrichment.timer` invokes a separate low-priority worker.
It reads the latest stored schedule, selects up to 40 title groups needing
publication, and closes the read transaction before any upstream request. The
14-day upcoming horizon is eligible; no schedules or seats are fetched by this job.
Provider movie pages come first, compatible other cinema evidence second, TMDB
last. Existing seven-day page/detail caches, one-hour discovery cache and failure
backoff apply. Publication is reconsidered daily or after a new schedule snapshot;
that does not mean every cached movie is downloaded daily.

The main SQLite database now includes `films`, `film_aliases`, `film_sources`,
`screening_films` and `film_enrichment_runs` (migration `0012_film_metadata`).
Existing database backups include these tables. Film IDs are durable records;
exact-title aliases are explicitly provisional until corroborated. Verified TMDB
identity can join aliases to one film; conflicting verified identities are kept
separate. Historical snapshot links are preserved rather than rewritten wholesale.
This is not a claim that all provisional title groups represent distinct films.

Each snapshot/ordinal link retains metadata and provenance for that publication.
Provider runtime and release dates are not transferred to another cinema's
screening; TMDB runtime remains explicitly base-film runtime. The original
screening duration is unchanged. Descriptions are excluded entirely.

Source/film writes and batches of at most 50 screening links use short transactions.
The hourly systemd unit uses flock to prevent overlapping runs, a 30-minute time
limit, 384MiB memory limit and 25% CPU quota. Partial publication survives a crash;
unpublished screening rows are selected again. Runs record safe error types, not
raw exception strings or credentials. Interrupted runs are recognized on restart.
The cache is disposable; canonical source evidence is stored in the main DB.

The key belongs in `/etc/warsaw-cinema/enrichment.conf` (root-only 0600):
`TMDB_API_KEY=...`. Never paste its value into logs, Git or the documentation.

Inspect:

```sh
sudo systemctl status cinema-film-enrichment.timer cinema-film-enrichment.service
sudo journalctl -u cinema-film-enrichment -n 30 --no-pager
sudo cinema-pilot-status
sudo sqlite3 -header -column /var/lib/cinema-pilot/cinema.sqlite3 \
  "SELECT status,screening_count,film_count,warnings_count,error_type FROM film_enrichment_runs ORDER BY started_at_ms DESC LIMIT 5;"
```

Health/status and existing Telegram failure/recovery delivery cover failed, stuck
(35 minutes), stale (six hours) or missing-key enrichment after its first run.
Ambiguous identities and individual provider warnings are coverage evidence, not
automatic collector-outage alerts. Inspect their safe details in
`film_enrichment_runs.warnings_json`. A complete run means processing finished,
not that all films have all fields. Seat worker health is reported independently.

Next: expose stored accepted fields and availability through the API, then update
the mobile-friendly frontend. No public API contract or website behavior changes
in this storage/worker step.

## October 7 deployment verification

Both live runs completed successfully. Initial cold batch:3302screening links,
39film groups,7warnings. Cached correction:3298links,39groups,12warnings. Production
contains71source pages,41film records (including provisional identities),
24verified TMDB records and3306snapshot-scoped links. Warnings classify one City
catalogue403, two rejected provider pages and nine uncertain TMDB identities.
These totals are an initial batch, not complete14-day metadata coverage.

Rollback package and pre-migration database are retained in timestamped locations;
the seat worker resumed after11seconds. Corrected provider-runtime scoping and
failure/recovery health logic were atomically applied without another worker stop.
The timer is enabled; next batches are automatic. No public website deployment
or API metadata response change occurred.

Final validation:369tests passed; lint, server typing and source secret scan passed.
A new managed backup includes3306metadata links and passes full integrity and
foreign-key checks. Installed Python sources match the final deployment wheel.
A direct live sqlite CLI check encountered transient locking with its default zero
busy timeout; validation was completed on the consistent managed backup rather
than holding a lengthy validation read transaction against live seat collection.

## October 10 — shared immutable metadata versions

Migration0013_shared_film_payloads replaces screening_films.payload with
screening_films.payload_id referencing film_payloads(id,payload). Join those tables
to read a historical publication. SHA256 identifies canonical JSON content;
identical values share storage, different versions remain preserved. Producer
publication uses the same canonical encoding and writes short batches as before.
The migration preserves film IDs, snapshot/ordinal links and enrichment timestamps.
No retention purge or provider fetching occurs during conversion. Existing backups
include the payload table, and cloud restore verification checks its row count.
