# Poster selection and visual review

Cinema adapter images now take priority over TMDB in the development-branch
builder. Film groups share one selected poster across matching screenings. Known
hall/language labels are removed, substantive subtitles retained, and conflicting
supplied production years kept separate. A missing year can join a sole supplied
year for the same title. This is provisional title/year grouping, not a verified
global film identity; visual review remains necessary for same-title films without
years. Images from all participating venues remain visible as alternatives.
Prefer an image supplied by the most distinct venues, with stable URL ordering for
ties; this is source corroboration, not image-content verification.

TMDB fallback accepts a unique exact title match even without a supplied year,
following owner review on October 7. Supplied years still constrain results;
ambiguous matches get a placeholder, never an automatic newest/first choice.
We never assume the screening year is the production year. Runtime/director matching and stable
provider film identities remain future work. Cinema images still need visual
review: an adapter can select an unrelated page image.

Version 2 cache decisions expire after seven days. Old title-only cache entries
are ignored; lookup errors are not cached. Provider images are refreshed with
the screening data. No image binaries are downloaded.

## Review without changing the website

From the repository, using raw adapter/server data BEFORE old TMDB enrichment:

```powershell
uv run python scripts/review_posters.py outputs/poster-review/source-screenings.json
```

For today's future starts only, use `--today-upcoming`. It uses Europe/Warsaw
and a fresh server export is needed to reflect current schedule changes. Each card
lists the included booking links/times; the review is a generated snapshot, not a
live calendar. Verified repertoire aliases currently cover Helios Veriti/Resident
Evil Ukrainian labels, Amondo The Elephant Man (1980) and Breathless (1960).

Open `outputs/poster-review/index.html` in your browser. Each film group
has a card with participating cinemas, decision reason, booking link, and an
expandable list of provider images/source venues. `posters.json` records film groups.
Use the “Only entries without a confident poster” checkbox to isolate missing
images; it combines with the title/cinema search.
Missing groups now show up to five TMDB candidate images with translated/original
titles, release years, descriptions and TMDB IDs/links. Exact-title results are
listed first; each category is newest first. These are suggestions, not accepted
posters, and remain in the missing filter until a selection is verified. Existing
cached missing decisions without candidate metadata are refreshed when a key is
available. Candidates are stored in the local review cache, never the credential.
External images require internet and may be blocked by
the source host. The generated files are local and ignored by Git.

Optional reviewed corrections:

```powershell
uv run python scripts/review_posters.py outputs/poster-review/source-screenings.json --overrides corrections.json
```

Correction file format:

```json
{"wisla|Exact raw title from cinema": "https://example.org/poster.jpg"}
```

Corrections affect that review run only in this initial version. Persistent
database enrichment and administration UI are not yet implemented.

The builder also writes a review on each build. The independent review command
uses its own cache and does not change the website's cached posters, database,
screening times or seat jobs. The current live site/maintenance checkout and VPS
services are unchanged. The VPS collector already stores cinema poster URLs;
no background poster worker has been installed yet.

Film details review (October7):

```powershell
uv run python scripts/review_posters.py outputs/poster-review/source-screenings.json --today-upcoming --film-details
```

Muranów/Iluzjon cards now show production year, original title, director, runtime,
a brief attributed plot excerpt and cinema film-page links. Programme labels stay
on individual screening links; corroborated film titles/years share posters. Film
page posters take precedence over older schedule images. Gallery stills and
programme banners are not treated as posters. TMDB checks both translated and
original titles; conflicting years remain visible candidates requiring review.
Production year is not a Polish release date or the date of a re-release.

Requests are serial with one-second spacing. Discovery is cached for an hour and
film pages for seven days in `film-details-cache.json`; repeated screenings reuse
the same canonical page. `film-detail-warnings.json` records safe fetch/identity
warnings. No automatic film enrichment has been deployed to the VPS yet.

The same flag also fills missing metadata from TMDB even when a cinema already
supplies a poster. Unique exact-title/known-year matches retrieve movie details
and director/cast credits, cached seven days per TMDB ID. Existing cinema posters
are preserved. Ambiguous titles show a metadata reason and remain unresolved.
TMDB's original release year is labelled separately from production year.
Extended-edition/Infinity Vision screenings share underlying-film metadata while
retaining raw edition labels; TMDB runtime is labelled as base-film runtime and
must not be treated as the extended screening duration. `field_sources` records
provenance when cinema and TMDB fields are combined.


### 2026-10-07 — Automatic identity evidence, first implementation

Implemented unattended fallback for unresolved TMDB candidates using cinema original
 title, director and cast. A conflicting or absent year requires a matching director
 and at least two matching actors; matching year plus original title/director also
 qualifies. Exactly one candidate must pass. Unread competing candidates prevent
 acceptance. At most five candidates are inspected serially with request spacing;
 verified evidence is cached seven days with a source-evidence fingerprint.
 Cinema production year and TMDB release year remain separate, with disagreements
 retained explicitly. No newest-candidate fallback or guessed production year.
 Review cards expose cast, genre and year conflicts. Ordinary unresolved metadata
 remains a coverage gap, not an outage. This is local enrichment, not a VPS rollout.

Remaining rollout steps (not yet complete): extend approved cinema-page extraction
 beyond Muranow/Iluzjon; decouple candidate discovery from poster availability;
 migrate durable films/field provenance and screening links; deploy an independent
 bounded enrichment queue with backoff, health metrics and API integration. Keep
 schedule refresh and seat worker independent. Deployment acceptance: ambiguous
 films remain unassigned, field provenance survives persistence, repeated screenings
 share a verified film ID, and metadata failures do not interrupt seat collection.

Movie review filters: no metadata, missing/incomplete, incomplete only, complete,
and source disagreements. Completeness covers director, runtime, genre, cast and
plot excerpt; missing fields are listed on each card. Filters combine with text
search and missing-poster selection, with a visible result counter. Local review
only; no public site or VPS change.

Review completeness now requires director, runtime, genre and cast only. Plot
excerpts remain optional and are displayed when available; missing descriptions
do not trigger incomplete status or additional enrichment on otherwise complete
films. Live TMDB verification returned runtime=0 for 100 dni: Misja Zeus and
Mistyczka; zero is treated as unknown, never displayed as an actual duration.


### 2026-10-07 — Provider-first movie enrichment and durable local store

Review enrichment now obtains cinema film metadata before TMDB. Dedicated readers
cover Muranow, Iluzjon, Kinoteka, Multikino and Cinema City. Discovery uses actual
repertoire movie links and Multikino's published sitemap; it does not follow
booking/auth links. Multikino's structured film ID is checked against the booking
film ID when available. Source fields have priority; compatible other cinema
sources fill agreed gaps, then TMDB fills missing fields. Empty provider strings
must not overwrite valid TMDB fields. Runtime and local premiere dates are not
transferred between different provider pages/cuts. Conflicting originals,
directors and production years prevent cross-source merging; ambiguity remains
unresolved. Release dates are never silently converted into production years.

All fetches are serial with one-second spacing, approved-host redirects only,
15-second timeout and 2MB response ceiling. Catalogues cache one hour, film pages
seven days; failed requests back off15 minutes. Cloudflare403 is recorded, not
bypassed or treated as an absent film. Local City catalogue is currently blocked;
other cinemas supply fallback evidence. Other brands still require dedicated
own-page readers; existing compatible cinema fallback remains available for them.

New local outputs/poster-review/film-metadata.sqlite3 persists canonical source
pages and film-group records, TMDB identity and field provenance. Connections are
explicitly closed; writes occur after network work in short transactions. This
store is separate from the production seat DB, and no VPS migrations, services,
API endpoints or public site were changed. Production integration must reuse
these source records with durable screening/film links and a bounded worker.
Do not present this local store as already deployed on the VPS.

Live review: Tony106min/Matt Johnson and Odyseja172min/Christopher Nolan from
Kinoteka; Resident Evil95min/Zach Cregger, Zaproszenie108min/Olivia Wilde also from
Kinoteka. Multikino provides Rolling Loud96min/Jeremy Garelick, SB19concert129min
and 100 dni: Misja Zeus110min (TMDB had runtime0). Latest changing daily sample:
47groups,42complete,4incomplete,1without metadata (Lalka ale to horror).
Descriptors retain source attribution; plot excerpts optional and bounded24words.

### 2026-10-07 — Accepted metadata scope and future display

Accepted fields: posters, original title, director, runtime, genres and top-billed
actors. Descriptions/plot excerpts are retired entirely from extraction, storage
on new writes and review display; this supersedes earlier optional-description
plans. Production year and source provenance remain identity safeguards.

The current provider-first workflow and 14-day coverage baseline are accepted.
Enrichment is saved locally; it is not yet deployed to the VPS or public website.
Next integration: persist stable film identities and source evidence on the server,
run cached enrichment separately from time-sensitive seat collection, expose the
accepted fields through the database-backed API, and display them in the redesigned
mobile-friendly film cards/details. Preserve source-specific runtime/cut warnings,
missing values and disagreements rather than inventing metadata.
