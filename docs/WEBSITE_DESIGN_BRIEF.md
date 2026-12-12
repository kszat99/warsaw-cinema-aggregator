# Website design brief — first proposal, November 1, 2026

Status: research and mock-ups for review, not an approved design or production UI.
The November 3 decisions below supersede conflicting earlier proposals. New UI
defaults to Polish; original film titles remain available. Earlier mock-ups retain
their provisional English text. No frontend implementation is implied by this brief.

## Agreed product scope — November 3

See [discovery and notification system design](discovery-and-notifications.md) for
backend rules, planned API responsibilities and implementation order. These are
agreed requirements and proposed implementation contracts, not deployed features.

- Best performing: rank by total observed unavailable seats, using one final
  eligible observation per completed screening across the previous seven full
  Warsaw calendar days; exclude today. Accept partial measurement coverage and
  expose it. Detailed occupancy statistics belong in a separate analytics panel.
- New in our listings: films first discovered in our screening data within the
  last seven days. This is not a verified national release date or the timestamp
  of a future screening.
  Preserve observation/first-screening provenance durably rather than recomputing
  novelty from the retained snapshots alone.
- Returning-film badge only with sufficiently reliable re-release evidence. Do not
  automatically place classics/re-releases in the new-film selection; a separate
  placement can be designed later. Old production year alone is not enough proof.
- Upcoming: next 90 days of Polish theatrical releases, including films already
  released abroad. Missing Polish dates may use an explicitly labelled
  international fallback. Rank using TMDB's global popularity, not a claimed
  Polish anticipation score. Existing advance screenings do not disqualify a film.
- Up to 10 items per discovery list; desktop initial target is five visible with
  the remaining five reachable by carousel controls/swipe. Phone adapts card count
  to available width rather than squeezing five posters onto a narrow screen.
- Popular and new-in-listings sections near the top, independent of browsing
  filters. Upcoming has a separate prominent placement, not necessarily another
  top-of-page carousel or a section buried at the bottom. Exact layout remains open.
- Poster selection opens film information: metadata, available ratings, original
  title, supported date labels, screenings/booking actions and notification option.
  Popup requested in principle; responsive dialog/sheet treatment needs prototype
  testing. Preserve browsing context and direct booking from programme showtimes.
- Native email subscriptions replace the Google Forms workflow; no Telegram or
  browser push in scope. One-time/continuing film alerts, cinema preferences,
  any-format/IMAX preferences, confirmation, management and unsubscribe; no account
  required. Process after successful schedule publication, group messages, and cap
  continuing updates at one per subscription per day. General digest deferred.
- Matching remains flexible: accents, English/original aliases and meaningful
  title fragments accepted. Reject arbitrary substring collisions such as Opi /
  Chłopi; Avengers must still match Avengers: Doomsday. Do not force every free-text
  subscription into one exact film identity. Known selected films use identity;
  free-text queries retain their broader intent and conservative matching rules.
- Default interface language Polish. Original title, release-date provenance and
  existing metadata remain available for later visual design.

## Purpose and primary tasks

Help someone find a film, cinema and suitable time, understand last-known online
availability, then open the provider booking page. Main tasks to test:

1. Find Witajcie w Hope tomorrow at a preferred cinema.
2. Find a film across the next14days, including its original title.
3. Compare versions (including separate Ukrainian screenings) and start times.
4. Understand zero available versus unknown versus started versus sales ended.
5. Follow a film without losing the current browsing context.

## Research and how it affects this design

| Guidance | Application |
|---|---|
| [GOV.UK: user needs](https://www.gov.uk/service-manual/user-research/start-by-learning-user-needs) | Evaluate against tasks, not subjective visual preference alone. Proposed assumptions need testing with friends. |
| [GOV.UK: prototypes](https://www.gov.uk/service-manual/design/making-prototypes) | Explore layouts before integrating the API; prototype data/actions are explicitly illustrative. |
| [NN/g: progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/) | Keep title/runtime and screening choices visible; reveal cast, sources and observation details on demand. |
| [W3C: reflow](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) | No essential sideways scrolling; test320CSS-pixel width and zoom. |
| [W3C: target size](https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html) | WCAG AA minimum24CSS pixels has exceptions; target roughly44px for our principal touch controls. |
| [W3C: colour](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html) | Every muted/availability state gets readable text; colour cannot carry the meaning alone. |

These are guidelines, not proof this particular layout is usable. No user study or
complete accessibility audit has yet been performed.

## Proposed information architecture

Main page: compact identity/navigation → title search → date → filters → results.
Desktop can use a filter sidebar. Phone uses an expandable filter panel with a
visible selection summary. Movie summaries have small complete posters rather than
large crops. Cinema names appear once with wrapping time buttons beneath them.
Selecting a time reveals that screening's availability, checked time and booking
action. Film metadata is a separate disclosure. No charts, large promotional hero,
autoplay motion or operational error dashboard in the primary booking journey.

## Feature placement and delivery

| Feature | Placement | Delivery |
|---|---|---|
| Popular films over the last7completed days | Compact manually controlled poster carousel near the top | Requested discovery feature; validate measured occupancy/coverage and ranking contract before implementation |
| Films first discovered in our listings in the last7days | Second compact poster carousel | Agreed; label as new in our listings, not national releases |
| Upcoming films within90days | Prominent separate placement, exact layout pending | Polish theatrical eligibility; labelled international fallback; advance bookings retained |
| Title/original-title search | Top of results | Launch |
| Selected date and explicit14-day search | Search/date controls | Launch |
| Searchable multi-cinema selection; clear All/none/reset | Sidebar or phone filter panel | Launch |
| Film-first grouped results; UA versions separate | Main results | Launch |
| Cinema, time and version/format labels | Within each film | Launch |
| Last-known seats and checked time | Beside/under showtime; full detail on selection | Launch |
| Started toggle | Main filters; default hides started | Proposed launch; needs server-wide filter semantics |
| Runtime, year, optional genres | Film summary | Launch where verified |
| Original title/director/top cast/source | Expandable film details | Launch where verified; no descriptions |
| Useful loading, retry, stale, partial and empty states | Results area/contextual notice | Launch |
| Shareable filters/back navigation | URL/application state | Launch |
| Notify me about this film | Film information and no-results state | Native confirmed email subscriptions; existing form retained until migration is verified |
| Favourite cinemas | Local preferences, no account needed | Optional small follow-up |
| Time-first/next-screening view | Optional results-view choice | Explore; API-wide sorting/pagination work required |
| Historical occupancy/release trends | Separate future Statistics page | Later; evidence/capacity audit first |
| Visitor analytics | Private owner reporting | Later decision on metrics/privacy/retention |
| Native alert management | Dedicated email link flow | Planned server subscriber/outbox work; retain confirmation/unsubscribe; general digests deferred |

Keep direct booking, all-date browsing, format/version labels, metadata fallbacks,
contact/project links. Remove ambiguous none-means-all behaviour, independent
horizontal showtime strips, huge mobile poster crops and technical builder errors.

## Availability vocabulary and rules

- Available counts: e.g.18/120available, checked5minutes ago. These are observations,
  not a live guarantee; unavailable includes holds/blocked places, not paid sales.
- Zero: No seats available at last check. Do not silently equate it to sold out.
- Provider-confirmed sales ended/unavailable: use the exact supported meaning.
- Started: a clock state; it does not imply sales ended. Offer hide-started filter.
- Failed update: retain older valid counts with age and an update warning. Never
  disable booking or declare sold out merely because our collector failed.
- Booking-only/unsupported: preserve screening and provider link; no invented counts.
- Even unavailable/started entries retain a route to the cinema website because
  circumstances can change. Muted styling must remain readable.

## API and implementation implications

Use existing /api/v1/movies groups rather than grouping titles again in the browser.
Retain UA separation, exact screening identity, source-specific runtimes, checked
timestamps and publication verification. Search/filter/sort must apply to all
matching records before pagination, not only loaded cards. Hide-started, view/sort,
and language/format filters require API contract work before being promised live.
Do not add unsupported controls merely because the mock-up shows an idea.

Keep useful results during refresh; debounce search/cancel superseded reads. Bounded
503 retry,404expired-page restart and409revision restart need explicit behaviour.
Refresh visible selected-date results conservatively; no cinema calls from the UI
and no frequent whole14day downloads. Use Europe/Warsaw formatting through DST.

## Prototype limitations and review

Mock-ups use illustrative counts, metadata and times, no live booking or email
submission. They compare Film-first desktop, Film-first phone, and Time-first.
Colour/typography remain provisional. No external poster imagery is loaded; poster
placeholders intentionally preserve the proposed thumbnail footprint.

Review hierarchy and interaction first: can a friend find a film, change venues,
understand a stale count and open the right version? Test keyboard,320/360/390px,
zoom, long titles, absent posters, zero selection, unknown seats and failed loading.
Then agree the layout, apply a consistent visual system, implement API semantics,
test with real data and stage HTTPS release while the current site stays live.

## November3 discovery and ratings planning

User requests two poster carousels: popular films and recent arrivals. No autoplay;
provide normal links/buttons and a way to see the full list. Keep search/date controls
easy to reach. A card should lead into screenings, not an unrelated booking identity.
These are planned features, not implemented rankings or frontend changes.

Popularity uses one consistently timed measured seat snapshot per screening, with
coverage shown; unavailable seats include holds/blocks. Do not label the metric paid
ticket sales. Verify sufficient comparable evidence before showing weekly change.
For recent arrivals, a verified Polish theatrical release/re-release date is distinct
from production year and first observed screening. Unverified dates must use a
truthful first-seen label. Classics returning to cinemas must not become new films.

Current enrichment remains cinema film pages first, compatible evidence from other
cinemas/stored sources second, verified TMDB fallback last. Current code does not
store/display third-party ratings. Proposed first addition: TMDB score plus vote
count, external film ID, source link and checked time, cached on the server. Identity
verification is required even when provider metadata is already complete (the current
fallback skips films with director/runtime/cast/genres already populated).

Ratings from different communities remain separate, not averaged into one score.
Initial recommendation is TMDB rating, IMDb/Filmweb/Letterboxd links only when their
identities are verified. Additional rating feeds depend on supported access and
permitted public display; no commitment to scrape private/mobile APIs.

Research: [TMDB free non-commercial use and attribution](https://developer.themoviedb.org/docs/faq),
[Letterboxd access restrictions](https://letterboxd.com/api-beta/access/),
[IMDb ratings datasets](https://data.imdb.com/non-commercial-datasets/),
[IMDb software-use conditions](https://origin-help.imdb.com/article/imdb/general-information/can-i-use-imdb-data-in-my-software/G5JTRESSHJBBHTGX).

### Letterboxd sandbox assessment

**Implementation update, November 3:** the separate latest-value collector and
read-only API are implemented; see [operations and activation](film-ratings.md).
Production-copy planning found 74 verified active films. The implemented refresh
window is 00:00–06:00 Warsaw with a minimum 60-second source-wide request interval,
including resolution requests. Initial verified-film lookups can run during the
day. The research notes below describe the earlier proposal; frontend display and
official iframe integration remain pending. Histogram bars are not stored locally.

User specifically wants Letterboxd considered. Read-only review of
`C:/Users/Kacper Szatkowski/Projects/letterboxd_sandbox/scrape_lab.py` found public
film-page scraping, aggregateRating value/count extraction and a metadata-tag
fallback; no official API credentials. Cache contains2,285film files,2,245with
scores and vote counts, dated June11,2026. They are historical seeds, not fresh
ratings for the cinema website.

One ordinary, unauthenticated VPS HTTP request to `/film/breathless/` on November3
returned200 and contained aggregateRating/ratingValue fields. No challenge-solving,
bulk fetch or production integration was performed. One success is not proof of
full film coverage or a supported/public-display licence.

Reuse the small parsing/cache approach, not the whole Streamlit/pandas/cloudscraper
application. Fix two sandbox weaknesses before reuse: artifact hits currently bypass
the TTL, and a newer failed/null result can replace a last-good rating in the merged
artifact. Parse and validate the correct Movie JSON-LD object, score scale, identity
and counts rather than matching any aggregateRating fragment with a regex.

Proposed low-priority collection: verified canonical film identities/URLs, one
worker, approximately one request per minute across a four-hour nightly window,
one refresh per currently relevant film per24hours, plus deduplicated first-seen
lookups. Discovery requests must share the same site-wide budget. Persist attempts
and next eligibility; retain last-good values with their actual observation time.
Respect Retry-After; stop/defer on blocks/challenges rather than retrying aggressively.
If a mapping is ambiguous, leave the rating absent. Existing sandbox slugs come
from Letterboxd profile data, so resolving cinema titles to Letterboxd identities
is additional work, not supplied by its IMDb matcher.

Ratings are optional enrichment: a Letterboxd problem must not interrupt screening
or seat collection or appear as a cinema outage. Current API access restrictions
still apply; HTML technical accessibility is not blanket permission to republish.
Letterboxd integration remains a proposed experiment, not an enabled collector.

### Letterboxd ratings distribution research

November3 follow-up found an official
[ratings embed guide](https://letterboxd.com/about/embed-our-ratings/) and
[FAQ](https://letterboxd.com/faq/). The supported iframe displays a film's ratings
histogram and weighted average and accepts Letterboxd slug, TMDB ID or IMDb ID.
Theme/title/background options exist; required branding must remain intact.
Prefer evaluating this official display route before custom histogram collection.
Load on film-detail expansion rather than attaching hundreds of embeds to posters.
It is third-party content and depends on browser access to Letterboxd.

Technical checks: main `/film/breathless/` HTTP200 with weighted average, rating
count and review count in JSON-LD; discovered `/csi/film/breathless/rating-histogram/`
via the page's data-src, but it returned403. The documented official iframe URL
also returned403 to an ordinary VPS request. No bypass was attempted. This does
not establish browser behaviour. A subsequent in-app browser test of the documented
official embed rendered Breathless(1960), its ten-bar histogram,3.9score and required
Letterboxd branding. This verifies the display surface in one browser; parent-page
embedding, CSP and sizing remain to be tested in our application.

Official API statistics document ten half-star histogram buckets (0.5–5.0), but
access remains restricted. Do not confuse its documented capability with having
working authenticated access or a successful custom histogram fetch.

User explicitly excludes average-rating history from scope. Plan current TMDB and
Letterboxd scores with vote counts, plus Letterboxd's distribution histogram only.
No dedicated rating-over-time dataset/chart is required. Preserve the published
weighted score rather than reconstructing a simple mean from histogram bars.

Volume check: latest programme has246distinct upcoming provider-title labels and
the film table676identity records across history; neither equals a verified active
canonical-film count. Provisional/version/venue display groups can duplicate a
film. The browsing API currently reports755conservative version/venue groups,
which must not be treated as755verified canonical films. Deduplicate resolved film
IDs before scheduling. At one request/minute a
four-hour window permits240requests total; if collecting average and histogram
separately, that budget is shared, not240complete two-request film refreshes.

### Daily programme and film-detail interaction proposal

User preference: main browsing remains a selected day's programme grouped by film,
not a separate movie catalogue that must be entered before finding screenings.
Date selection and film grouping are complementary. Preserve direct booking from
showtime controls. The discovery carousels lead into a film's available screenings.

Proposed default: alphabetic film ordering, with an optional clearly defined
seven-day observed-popularity order. Under each film, keep one row per cinema and
its times chronologically ordered. Cinema order should be stable/alphabetic at
launch; a time-first view is optional rather than mixing cinemas into repeated rows.

Film summary: poster, title/year, runtime/genres, concise director and ratings;
expanded details: original title, director/top cast, full vote counts/source links
and on-demand official Letterboxd histogram. Omit absent fields and keep screening
language/format and version-specific runtime attached to the appropriate screenings.
Do not add plot descriptions merely to populate a details page.

Recommendation for review: expand film information within the existing result,
with a separate 'Other dates' disclosure for upcoming dates/times. Preserve search,
cinema filters, selected day and scroll position. Do not require a full film page
or an intermediate availability dialog before booking. Hover previews may supplement
explicit click/tap controls; essential details and charts must not require hovering.
Only add a dedicated film page if later all-date browsing, shareable film links or
per-film analytics justify it. These interaction choices are proposals, not deployed
frontend changes or a final approved layout.
