# Discovery lists and film notifications

November 3, 2026. Product decisions recorded; system/API design below is proposed.
Nothing in this document enables a new collector, endpoint or email sender.
The existing deployed ratings backend and collection jobs remain independent.

## Product rules

### Best performing

Rank films by the sum of observed unavailable seats across completed screenings
in the previous seven complete Europe/Warsaw calendar days, excluding today.
This is not paid ticket sales. Unavailable includes holds and blocked seats.

Use one final valid eligible observation per screening under that venue's
collection policy, not a sum of repeated observations. Never synthesize full
occupancy from missing maps, greyed buttons or sales-unavailable responses.
Failed later attempts do not erase valid earlier observations. Missing snapshots
mean missing evidence, not zero unavailable seats.

Accept partial coverage. Include measured and known eligible screening counts,
window boundaries and snapshot time. Films without any valid numeric evidence
cannot enter a numerical ranking. Do not introduce an arbitrary coverage threshold
or normalise rankings by hall size at this stage. Detailed statistics are deferred.

### New in our listings

Use the first time a film was discovered in our screening data within the last
seven days, independently of its national release date. Label it as new in our
listings, not a verified new release. A screening published today for two weeks
ahead can establish first discovery today; its start time is a separate fact.

Keep discovery provenance durably. Re-publication, metadata changes, aliases and
snapshot cleanup must not reset an already known film's first discovery date.
Backfill from trustworthy retained evidence where available; unknown history must
not be invented or silently replaced with migration time. Bootstrap limitations
must be explicit. Movie identity reconciliation should preserve the earliest known
date rather than create a fresh arrival from a renamed title.

Include films with still-upcoming listings so homepage entries remain actionable.
Confirmed re-releases/classics should not automatically become new films here.
Show a returning-to-cinemas badge only with reliable re-release evidence; an old
production year or a new listing alone does not establish re-release status.
Separate returning-film placement remains a later design decision.

### Upcoming

Rolling 90-day window, up to 10 films, ordered by TMDB global popularity.
Eligibility targets future Polish theatrical release, including films already
released elsewhere. The earlier global-unreleased-only filter is superseded.
Global popularity is not Polish audience demand or a watchlist-count ranking.

Retain country-specific theatrical release events, source and verification time.
Prefer Polish general theatrical date for display; use an explicitly labelled
international theatrical date if Polish information is absent. Missing-country
fallbacks do not imply Polish distribution. Limited dates/previews remain separate
facts and should not silently override the general release date. Films lacking a
Polish date may serve as international-fallback follow suggestions when their
international date is upcoming; distinguish their unconfirmed Polish availability.
Re-evaluate date eligibility after changes; a user's subscription survives removal
from the rotating shortlist. Advance screenings do not remove an upcoming film.

### Shared presentation

- Up to 10 entries per list, five initially visible on sufficiently wide displays;
  remaining entries through explicit carousel controls and swipe. Adapt visible
  card count on phones. No autoplay or swipe-only navigation.
- Best-performing and new-in-listings near the top; upcoming in another prominent
  location. Page date/cinema filters do not change these lists; label their scope.
- A film can appear in multiple applicable lists. Discovery selection is distinct
  from programme version grouping; preserve language/format choices in screenings.
- Poster opens metadata/ratings and relevant screening/notification actions.
  Desktop dialog and phone sheet/full-screen treatment need prototype evaluation.
  Essential information is not hover-only. Preserve browsing state and direct
  booking from the programme. Full dedicated film pages are not required.
- Polish UI, original title where available, supported release-date labels.
- Do not display the raw TMDB popularity number as a consumer rating.

## Flexible notification matching

Two subscription intents must remain distinct:

1. **Selected film:** store a verified film identity where available. Display-title
   changes, original/translated titles and extra programme labels should not break
   a subscription. Identity is not permission to ignore cinema/format preferences.
2. **Free-text query:** retain raw query and normalised intent. A broad query such
   as Avengers may legitimately match Avengers: Doomsday and other qualifying
   Avengers films; do not silently select just the title with most screenings.

Normalise case, whitespace, punctuation and Polish diacritics (including explicit
handling for characters such as ł). Search verified original/localised aliases;
do not assume that accent removal translates between English and Polish.
Match meaningful complete tokens/phrases rather than arbitrary substrings inside
words. Prefix fragments can be supported conservatively with minimum length and
ambiguity rules; no aggressive fuzzy or edit-distance automatic delivery at launch.
Search suggestions may be more permissive than email delivery. Let users select a
specific film to narrow an ambiguous query without requiring selection for every
broad subscription. Preserve known safe programme annotations separately.

Required examples for the matching contract:

| Input | Candidate | Expected |
|---|---|---|
| Chlopi | Chłopi | Match |
| CHŁOPI | Chłopi | Match |
| Chłopi | Opi | Reject |
| Opi | Chłopi | Reject |
| Avengers | Avengers: Doomsday | Match broad query |
| Avengers Doomsday | Avengers: Doomsday | Match |
| A verified English/original title | Its verified Polish film identity | Match |
| Selected exact Avengers film | Different Avengers sequel | Reject |
| Related word in an actor/description | Unrelated film title | Reject |

The current Apps Script explicitly uses bidirectional `includes()` on normalised
strings and then chooses the matching title with most screenings. This explains
the reported collision risk; it is not a sufficiently safe delivery rule.
Replace it in the native implementation and add regression tests before migration.
The currently hosted Google script cannot be fixed merely by editing its local
source; deployment/migration must be explicit.

## Native email workflow

Email only; no Telegram/browser push or general new-film digest in this release.
One-time and continuing alerts, cinema preferences, any-format/IMAX preferences,
confirmation and unsubscribe/management links without a user account.

Evaluate matches after a successful schedule publication. Enqueue grouped messages
durably; deduplicate screening identities independently of publication IDs.
Cap continuing updates at one per subscription per day. A later actual delivery
failure must remain retryable; marking an email queued is not marking it sent.
Retain cancellation, confirmation and preference semantics during legacy migration.
Provider selection (e.g. Brevo/Resend free plan), sender-domain verification and
credentials remain setup tasks, not configured services. Do not run a new mail
server on the VPS as part of this feature.

Plan address verification, expiring high-entropy management tokens stored as hashes,
rate limits, generic subscription responses, unconfirmed-subscription expiry,
delivery failure/bounce suppression and personal-data retention. Do not expose
subscriber lists, email addresses or tokens through public discovery endpoints or
routine logs. No existing subscribers should receive new mail types by default.

## Proposed technical flow and API responsibilities

Existing cinema collection -> durable facts/identity -> bounded background list
builders -> atomically published list snapshots -> read-only API -> frontend.
Keep external requests and expensive ranking work out of page-load handlers.

Proposed endpoint families, not committed wire schemas:

| Responsibility | Proposed route | Behaviour |
|---|---|---|
| Discovery lists | GET /api/v1/discovery | All three bounded lists, independent of browsing filters |
| Film information | Existing film projections + ratings route | Reuse verified metadata; add durable discovery/release facts where needed |
| Find a film to follow | GET /api/v1/film-suggestions | Cached/local catalogue search; planned bounded upstream fallback, not an unmetered proxy |
| Request subscription | POST /api/v1/subscriptions | Validate preferences; enqueue confirmation; no immediate active subscription |
| Confirm/manage/cancel | Dedicated token-authorised flow | Public unauthenticated browsing must not grant subscriber-management access |

Discovery payload should carry stable film reference/identity status, title,
original title, poster, source-labelled display date, movie/ratings links,
screening availability and source-specific metrics. Each list has its own
generation time, source cutoff/window, status and stale/partial indication.
Do not make the whole response disappear if one list update fails. Keep each
last-good snapshot and expose its age. No fake zero-filled ranking on failure.

Proposed cadence: performance hourly; arrivals after successful schedule/identity
updates; upcoming daily. Additive schema/migrations; short write transactions and
guarded publication. Reuse existing VPS/SQLite/systemd and API caching. Background
failures get scoped monitoring without being misreported as seat-worker outages.

## Implementation order

1. Audit available history/identity and final-observation policies; specify durable
   first-discovery facts and bootstrap limitations. Review existing film references
   for upcoming films that have no screening yet.
2. Implement additive storage and list builders with deterministic ranking,
   explicit coverage, release provenance and last-good publication.
3. Define typed discovery contracts, implement the read-only endpoint, and verify
   representative actual lists before frontend work.
4. Define/test safe flexible matching; select email provider and verify sender.
   Build subscriber/outbox workflow, then rehearse legacy migration without sends.
5. Implement public subscription flows with abuse controls and end-to-end delivery
   verification; migrate intentionally. Keep owner operational alerts separate.
6. Prototype responsive discovery/detail interactions using agreed contracts;
   preserve the existing live website until the replacement is ready.
