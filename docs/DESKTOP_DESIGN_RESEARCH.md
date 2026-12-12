# Warsaw Cinema Aggregator desktop design audit

10 November 2026 · Design research and recommendations

## Summary

**Use a film-first programme as the main desktop screen.** A visitor should be
able to choose a date and cinema, compare screenings of the same film, understand
what we know about seats, and reach the cinema's booking page. Give discovery a
compact area near the top and keep the date controls and first screening in view.

The public site already covers title search, date selection, cinema filtering,
film cards and booking links. The server already delivers richer film grouping,
schedule verification, seat observations, discovery lists and ratings. The
biggest near-term gain comes from putting those capabilities in the browsing
flow and handling their missing, stale and partial states clearly.

Use [Repertuary.pl](https://warszawa.repertuary.pl/cinema_program/by_movie) for
the programme and parallel discovery placement, [Repertuar Kinowy](https://repertuarkinowy.pl/warszawa/)
for visible filter state, [V&A](https://www.vam.ac.uk/whatson/) for the separation
between discovery and calendar, and [Biletomat's performance detail](https://biletomat.pl/wydarzenia/dreams-13575?eventId=344566)
for screening-level wording. These are layout references. The Warsaw
aggregator's seat information comes from periodic observations, so it needs
its own language and timestamps.

## What we have and what to design

The public UI below is the GitHub Pages site. The server column describes the
deployed API and the implementation in the workspace. Read-only smoke checks
returned HTTP 200 for movies, dates, cinemas, discovery and sample ratings. The
venue catalogue reported 23 programme venues, with seat tracking enabled for
20. Coverage and booking capabilities still vary by screening. [Public site](https://kszat99.github.io/warsaw-cinema-aggregator/)

| Capability | Public site today | Server or product state | Desktop decision |
|---|---|---|---|
| Title search | Live substring search over titles in the loaded schedule, plus all-dates checkbox. | API searches raw, normalized and linked original titles. Accent-tolerant matching and wider aliases need explicit verification or work. | **Core.** Make search and scope visible. Offer selected day or the published horizon. Test Polish diacritics and original titles. |
| Dates and calendar | Scrollable date tiles built from dates present in the static data. Defaults to the earliest date in that snapshot. | The dates API exposes up to 14 Warsaw calendar days and per-venue evidence, including confirmed closure and retained data. | **Core.** Select today by default in Warsaw time. Show a compact date strip and a picker for later days. Explain dates with incomplete listings. |
| Cinema selection | Searchable multi-select dropdown. Empty selection means all cinemas. | Cinema catalogue and multi-cinema programme queries are available. | **Core.** Show the current cinema selection, result count and a clear reset. Define All and Clear explicitly. Use a sidebar on wide desktop if needed. |
| Film and venue grouping | Groups by normalized title. In single-day mode each film has a horizontal showtime strip, and each time repeats the venue. All-dates mode adds day headings. | Movies API groups stored film identities and preserves separate Ukrainian display versions. A film can have more than one legitimate version group. | **Core.** Within a film and date, show each venue once and wrap its showtimes. Include long titles, several venues and special versions in the design sample. |
| Audio, subtitles, format and room | Language and provider tags are already visible on showtime chips. | Screening fields are available, but specificity varies by provider. Movies API currently lacks language and format query filters. | **Core display, later filter.** Keep supported tags on the exact screening. Add server-wide filters only once they work across all results and pages. |
| Showtime order and alternate views | Films are alphabetical and times are chronological within each strip. | Movies API currently orders groups by earliest matching start and has no public sort or time-of-day parameter. | **Core.** Choose a visible default for the new programme. Add selectable A–Z or evening/time-first views only with pagination-safe semantics. |
| Booking | A time usually links directly to the provider. General links and missing destinations are visually similar. | The screening response distinguishes direct, repertoire, details and unknown booking links. | **Core.** Keep the direct route prominent. Label cinema programme or film page links accurately. An absent link should have a readable state. |
| Seat availability and freshness | The public static page displays showtimes and last sync, without screening-level availability. | Seat counts, booking-only observations, confirmed states, check times and freshness are already represented. | **Core.** Put a short status beside its exact time. Show the observation timestamp in the selected screening detail. See state table below. |
| Schedule reliability | A site-wide sync time and generic no-results or loading-error copy. | The calendar knows verified scopes, retained listings and confirmed zero-screening dates. | **Core.** Distinguish a filter with zero matches, an unconfirmed programme, an explicitly closed cinema and a failed update. Offer the appropriate next action. |
| Film details | Poster, display title and runtime when present. | API can expose original title, year, director, cast, genres, source-scoped runtime, poster and source information where available. | **First release.** Keep the row short. Open a shareable film detail or in-place panel without losing the date, filters or scroll position. |
| Ratings and distribution | Outside the current public UI. | TMDB and Letterboxd averages and vote counts are stored. Letterboxd has an official embed link and the chart is rendered by Letterboxd. | **First release detail.** Label provider, scale and count. Load the chart when requested and provide a provider link if the embed fails. |
| Popular and new in listings | Outside the current public UI. | Discovery has separate published lists. Popular uses final eligible observed unavailable seats from seven completed Warsaw days and exposes partial measurement. Arrivals use first-seen listings and require upcoming screenings. | **First release discovery.** Two compact shelves near the top, independent of programme filters. Explain the ranking window and keep `Nowe w repertuarze` distinct from `Premiery`. |
| Upcoming and special programmes | Ordinary provider listings can contain festival or anniversary titles. A dedicated discovery area is absent. | Upcoming list uses a 90-day release window, Polish dates where available and a labelled international fallback. Reliable re-release classification remains a separate issue. | **First release discovery.** Put `Zapowiedzi` in the header and give it its own section or view. Show the date's scope and distinguish already bookable screenings. |
| Share and return to browsing | The old UI reads incoming `q` and `all` parameters. It does not serialize the whole filter state. | Programme date, venue and exact film selectors exist. Movie pagination pins a snapshot and grouping revision. | **Core.** Preserve a shareable date, title and venue selection. Back should restore the same browsing context after details or booking. |
| Film alerts and saved cinemas | Existing confirmed email flow starts in Google Forms. | Native subscription matching, confirmation and delivery are planned. | **Keep current flow initially.** Place `Powiadom mnie` in film details and suitable empty results. Optional local favourite cinemas can follow. |
| Maps, prices, social features and checkout | Main flow hands off to the cinema. | No consistent public price, travel or purchase inventory contract for a cross-cinema comparison. | **Defer.** A simple venue address/map link can help later. Treat price comparison, accounts, seat maps, social planning and on-site checkout as separate products. |

Source evidence for the comparison is in [the public HTML](../index.html),
[client filtering and rendering](../app.js), [the stylesheet](../styles.css),
[API routes](../src/cinema_agg/server/app.py), [public availability contracts](../src/cinema_agg/server/public_contracts.py),
[discovery documentation](discovery-api.md), [ratings documentation](film-ratings.md)
and [the product brief](WEBSITE_DESIGN_BRIEF.md).

## Desktop layout and graphic direction

At the roughly 1280 × 720 desktop view inspected, our first film title was near
the bottom of the initial screen. Above it were an oversized filter container,
a wide search field, the email alert panel, tall date tiles and the cinema
dropdown. The dark navy surfaces and purple-to-cyan accents give the page a
recognizable identity. Reducing the height of the controls and the weight of
the repeated cards would make it easier to use before adding more content.

Repertuary.pl uses a light canvas, one plum accent and a separate popularity
column. Its list and discovery can be read in parallel. Repertuar Kinowy has a
strong dark, newspaper-style identity with a large serif masthead and
image-backed cards. Its filter bar stays compact, although the masthead uses
much of the first screen. TodayTix uses dark purple, bright pink and large
promotional art, with date filtering lower on the page. KinoRadar's dark film
detail makes the nearest screening conspicuous with a bright time block, while
the full schedule follows the large detail panel. These are different choices
about where to spend screen space. [Repertuary.pl](https://warszawa.repertuary.pl/cinema_program/by_movie) · [Repertuar Kinowy](https://repertuarkinowy.pl/warszawa/) · [TodayTix](https://www.todaytix.com/?location=london) · [KinoRadar film detail](https://kinoradar.pl/pl/warszawa/film/witajcie-w-hope/?date=2026-11-09)

### Suggested first desktop sketch

Treat this as a placement hypothesis. All showtimes and seat counts in the
sketch are illustrative.

```text
┌────────────────────────────────────────────────────────────────────────┐
│ Repertuar kin · Warszawa     [Szukaj filmu…]       Repertuar  Zapowiedzi │
├────────────────────────────────────┬───────────────────────────────────┤
│ Popularne · 7 dni            ‹  › │ Nowe w repertuarze           ‹  › │
│ [1]  [2]  [3]  [4]  [5]           │ [1]  [2]  [3]  [4]  [5]            │
├────────────────────────────────────┴───────────────────────────────────┤
│ Repertuar   [Dziś] [Jutro] [Śr.] [Czw.] [Wybierz datę]    38 filmów     │
├──────────────────┬─────────────────────────────────────────────────────┤
│ Kina             │ [mały plakat]  Lalka · 165 min     Szczegóły filmu  │
│ [Szukaj kina…]   │ Cinema City Arkadia                               │
│ Wszystkie        │ [17:40 · 24 wolne]    [20:30 · Brak danych]        │
│ □ Kinoteka       │ Kinoteka                                           │
│ □ Arkadia        │ [18:15 · Sprzedaż online niedostępna]              │
│ Wyczyść          │                                                    │
└──────────────────┴─────────────────────────────────────────────────────┘
```

- **Width and height.** Sketch at 1440 px wide, then repeat at roughly 1280 ×
  720. Try two side-by-side shelves rather than stacking two tall rows. Five
  posters per shelf are a wide-screen target. On a shorter or narrower desktop
  view, show fewer or smaller cards. Keep a keyboard-accessible next/previous
  control and an easy jump to `Repertuar`.
- **Type and colour.** Use a readable sans-serif for listings, a bold title and
  tabular numerals for times. Keep a restrained accent for selected controls and
  booking links. Give the shelves full poster artwork and the programme small
  posters, including a stable missing-poster placeholder. Use quiet dividers
  and stable row positions instead of a glowing box around every surface.
- **Screening action.** Make a time with a direct booking destination a link.
  Add a distinct, keyboard-accessible way to open its status details if the
  short label needs context. In the first sketch, compare that with a time
  button opening an inline panel containing `Kup bilet`. Choose whichever
  makes the destination and the extra step clearer. Keep poster/title clicks
  reserved for film details.
- **Navigation and scan order.** Use a small header, then discovery, then the
  programme controls. Let users move straight to the programme. Show times
  aligned within each cinema row, with room or version beside a time when it
  matters. When a film has many cinemas, test a deliberate `Pokaż pozostałe
  kina` affordance with an accurate count and an expanded state.
- **Mobile comes after desktop.** Keep the same film → cinema → time hierarchy.
  Collapse the cinema sidebar into a filter button with a selection summary,
  reduce the visible posters and let times wrap. Check keyboard access on
  desktop and reflow at phone widths. Use text alongside status colours.
  [W3C reflow guidance](https://www.w3.org/WAI/WCAG22/Understanding/reflow.html) · [W3C colour guidance](https://www.w3.org/WAI/WCAG22/Understanding/use-of-color.html)

### Availability copy to try in the sketch

| Evidence | Example Polish UI | Booking action |
|---|---|---|
| Recent positive count | `24 wolne miejsca` with `Sprawdzono o 17:12` in details | Direct ticket link when available |
| Last measured count is zero | `0 wolnych miejsc przy ostatnim sprawdzeniu` | Keep a valid provider link so the visitor can check again |
| Provider explicitly confirms sellout | `Wyprzedane według kina` | Offer another time and retain a route to the cinema where useful |
| Provider reports online sales unavailable or ended | `Sprzedaż online niedostępna` or `Sprzedaż online zakończona`, according to evidence | Show a valid venue link or other screenings |
| Booking page available with no numeric count | `Brak danych o miejscach` | `Sprawdź bilety w kinie` |
| Previous count retained after a failed update | `Ostatnio 24 wolne · sprawdzono o 17:12` with an older-data note | Keep the usable booking link |
| Time has already passed | `Seans się rozpoczął` as a separate time label | Keep supported booking status distinct |
| No results or incomplete schedule | `Brak seansów dla wybranych filtrów`, `Kino nieczynne`, or `Repertuar niepotwierdzony` for their respective cases | Clear a filter, pick another date, or check the cinema |

## Delivery sequence

1. **Sketch the desktop states.** Draw the full homepage with the two shelves
   and two films in the programme. Draw the same page with one showtime and one
   film detail open in separate variants. Use a busy film such as *Lalka* and
   a programme with one screening or no numeric seat count.
2. **Review it yourself at desktop size.** Find a film tomorrow at one of two
   cinemas, compare two times, open booking, and return with the same filters.
   Repeat with a missing poster, an unverified date and a Ukrainian version.
   Record where the booking path or meaning of a status takes a second look.
3. **Build the working programme on a preview.** Wire the existing movie,
   calendar and venue reads. Keep a usable list during refresh and implement
   accessible loading, empty and retry states. Verify grouping, link type,
   Warsaw dates and stable pagination before adding controls that need new API
   parameters. Plan the public HTTPS path before cutover.
4. **Add discovery and film details.** Render the existing lists and ratings
   with their own availability and freshness states. Keep the current alert
   entry point until the native email flow is ready.
5. **Adapt the approved desktop layout for phones.** Check at 320–390 px,
   long titles, keyboard focus, zoom and tap targets. Treat alternate time-first
   views, filters beyond cinema/date, favourites and maps as later decisions
   informed by actual use.

## Scope of this audit

The 40 pages below were reviewed through their public listing or calendar
content and exposed controls. Selected examples and the public Warsaw site
were also opened in a desktop browser. The Warsaw title search was exercised
with *Lalka*. The browser view of Resident Advisor encountered device
verification, and Every Cinema London showed an empty loading grid at the
moment of inspection. Their notes reflect the available page evidence. Some
sources were cached and several schedules are labelled past editions. Findings
describe visible design and advertised functions. They do not establish
checkout behavior, actual inventory feeds or accessibility conformance.

## The 40 reference pages

### Cinema and showtimes

| # | Display and functions observed | Lesson for Warsaw | Source |
|---|---|---|---|
| 1 | Dark full-width data grid with grouping chips, column filters, and grouped, pivot and flat view controls. Separate links for screening history, venue publishing and health. The browser displayed the grid shell while data was loading. | The film → venue grouping transfers. A spreadsheet-width grid works better as a secondary view for power users. | [Every Cinema London](https://everycinema.london/) |
| 2 | Light background and plum navigation. Large day tiles above film cards. A right-hand ranked list sits beside the programme. Includes film/cinema/time navigation, watchlist and provider links. | Best reference for one film with multiple venues. Keep its parallel placement of discovery, then shorten the amount of synopsis and cast shown before the times. | [Repertuary.pl Warsaw](https://warszawa.repertuary.pl/cinema_program/by_movie) |
| 3 | An update feed groups activity by calendar date and refresh time. Separate counts for new films, additional showings and venues updated. Expand controls and RSS are visible. | Borrow the distinction between a newly discovered title and more times for an existing title. A feed can explain change without taking over the daily programme. | [Clusterflick New Listings](https://clusterflick.com/updates/) |
| 4 | Dark detail page with a large poster and title, magenta next-showing callout, share action, date strip and cinema-grouped booking links. Shows language/format beside times and warns about incompletely published dates. | Closest model for film details and schedule uncertainty. Use the strong time hierarchy in the detail view and a smaller treatment in results. | [KinoRadar film example](https://kinoradar.pl/pl/warszawa/film/witajcie-w-hope/?date=2026-11-09) |
| 5 | Oversized editorial serif masthead over a compact filter line. Shows cinema count, sorting, layout switch, more filters and clear controls. Image-backed cards show time, venue and booking action. | Borrow the selection summary, result count and clear action. Test whether a shorter masthead makes the next action visible sooner. | [Repertuar Kinowy Warsaw](https://repertuarkinowy.pl/warszawa/) |
| 6 | A day selector, venue selector and update age precede chronological cards with poster, start time, metadata, venue and booking. The same title can repeat many times. | A useful optional time-first view. The update age and visible missing-poster treatment also work in the main programme. | [SéancesCiné Paris](https://www.seancescine.fr/) |
| 7 | Navigation for new releases, classics, retrospectives and events. Search, filter and display selectors accompany a table with original title, year and multiple rating columns. | Give repertory and new releases distinct meanings. Move the detailed rating comparison to a detail view so the programme remains readable. | [Paris Ciné Info](https://www.paris-cine.info/) |
| 8 | Poster-led top ten sits above the now-playing catalogue. Film entries offer showtimes and watchlist actions, with a separate navigation route for coming releases. | Use a consistent poster card and a clear route into showtimes. Keep the full catalogue reachable regardless of what is featured. | [Flicks Auckland](https://www.flicks.co.nz/now-playing/auckland/) |

### Theatre, opera and performing arts

| # | Display and functions observed | Lesson for Warsaw | Source |
|---|---|---|---|
| 9 | Light, image-led three-column theatre catalogue with top search and applied-filter chips. Cards combine title, date, venue, rating and price or status. The sample production differentiates available, last seats and ended sales by time. | Put status on the performance it describes. Show the time of our observation because the label is based on a periodic check. | [Biletomat Warsaw theatre](https://biletomat.pl/wydarzenia/w/warszawa/teatry) · [Dreams performances](https://biletomat.pl/wydarzenia/dreams-13575?eventId=344566) |
| 10 | Dark purple and pink, oversized marketing headline, icon-led categories and large poster promotions. The catalogue's date and category filters sit farther down. A sample detail page has a date/price calendar and exact performance links. | Borrow the clarity of discovery cards and the specific performance action. Our shorter header and poster area should keep date selection easier to reach. | [TodayTix London](https://www.todaytix.com/?location=london) · [Example booking detail](https://www.todaytix.com/london/shows/302-the-lion-king) |
| 11 | Date and event-type controls precede photo-supported production groups with several dates, cast and venue. Information and ticket actions are distinct where offered. | Put each identity in a single group and distinguish the film details action from buying a ticket. Keep cast out of the scan path. | [Bachtrack London opera](https://bachtrack.com/search-opera/city%3Dlondon) |
| 12 | Date picker and checkbox groups for programme type and venue. Compact chronological entries identify house and time. Separate A–Z route. | Strong reference for explicit filter groups. A chronological programme and a title-first programme answer different questions. | [Oper in Berlin](https://www.oper-in-berlin.de/en/repertoire/) |
| 13 | Photo-led, date-ordered cards show genre, time, theatre and room. Sold-out performances can remain in the listing. The public extract exposes the filter entry point. | Keep the venue and room next to the exact start. If a performance remains visible after sales end, its action should say where it goes. | [Berlin Bühnen](https://www.berlin-buehnen.de/en/schedule/) |
| 14 | Date, quantity and price search above image-led results. Start time, runtime and seat ratings refine the results. The sample performance table labels good or low availability for particular dates and times. | Copy the placement and hierarchy of the availability label. Seat-specific ratings, prices and seat views depend on commerce data outside our scope. | [SeatPlan London](https://seatplan.com/london/) · [Hamilton performances](https://seatplan.com/london/hamilton-tickets/) |
| 15 | Themed discovery collections with scores, review counts, run dates and separate information and booking links. Timing has less prominence in the catalogue. | Put the score and number of votes together in the film detail. A curated row needs only enough context to help someone choose a title. | [Show-Score London](https://www.show-score.com/uk/london) |
| 16 | Week-focused show search with openings, closings, playing today and matinee shortcuts. Day/time blocks indicate dark days. Ticket links sit at show level. | An optional week view can be useful if we label unknown days and confirmed closures distinctly. Typical weekly times are different from verified dated listings. | [BroadwayWorld This Week](https://www.broadwayworld.com/broadway-this-week.php) |
| 17 | Photo and title lead into venue, language, dates, reviews and a dated booking calendar. Eligible performances carry surtitles information. | Keep language accessibility on the individual screening, including when a single film has mixed versions. | [Theatre in Paris production example](https://www.theatreinparis.com/en/show/les-enfants-du-paradis-at-le-ranelagh) |
| 18 | Date shortcuts and list/map views lead into a compact table grouped by time of day. Separate actions go to tickets, show information or the venue. | Good model for concise ticket destinations and an optional evening-first mode. | [SHOWTIME London](https://www.its-show-time.co.uk/) |

### City events, concerts and nightlife

| # | Display and functions observed | Lesson for Warsaw | Source |
|---|---|---|---|
| 19 | City scope with date, distance, genre and type controls. Popular picks are distinct from the date-based list. A sampled sold-out detail offered a ticket notification. Official page evidence was readable, while the visual browser encountered device verification. | Keep the discovery list separate from filtered results. Place an availability note beside the CTA and use a different label for popularity. | [Resident Advisor London](https://ra.co/events/uk/london) · [Sample event](https://ra.co/events/2574862) |
| 20 | What, When and Where structure, date presets and custom range, followed by category, audience, price and location refinements. Cards emphasize date or date range and venue. | Make the first decision easy. Search, date and cinema are the three controls worth making prominent in our first pass. | [Agenda Grand Paris](https://agenda.parisjetaime.com/) |
| 21 | District, date, category and price controls, counts and selected filters. Results lead with date/time, then title and venue. The main URL timed out on a direct check. Official indexed and paginated results supplied evidence. | Borrow visible filters and clear controls, with short labels where categories would otherwise compete. | [CAM Warsaw](https://cam.warszawa.pl/wydarzenia-w-warszawie/) · [Programme page 2](https://cam.warszawa.pl/wydarzenia-w-warszawie/strona/2/) |
| 22 | The weekend URL opens with a visible preset and offers search, event type, map and additional filters. Result cards can show free admission and venue. | A shareable date preset makes a useful entry link. Save the map for a later venue-oriented view. | [SimplyGo Warsaw weekend](https://simplygo.pl/wydarzenia/warszawa/weekend) |
| 23 | Separate text and date search controls, with district/category checkboxes and language, free and online filters. | Useful example of multi-select controls. Put specialized filters behind an extra control so cinema and date stay easy to find. | [waw4free Search](https://waw4free.pl/szukaj) |
| 24 | Promoted events precede date, category and venue filters. Results pair date/time and venue with a ticket action, including limited availability or postponed text where present. | Put the availability label near the action and give a changed schedule a clear explanation. Keep promotional content compact. | [Ticketmaster Warsaw](https://www.ticketmaster.pl/discover/warsaw?date=thismonth) |
| 25 | Search, venue and category filters lead to listings with dates and explicit cancellations, sold out and changed event notices. Free passes have a different action from paid tickets. | Strong Polish reference for exact state and action language. Keep the status outside the title so a listing retains its identity when something changes. | [KBF Bilety Kraków](https://kbfbilety.krakow.pl/wydarzenia/filtruj) |
| 26 | Date-grouped artist and venue rows, with Tonight, Weekend, Month and a custom date range. Details expand beyond the dense catalogue. | Use time presets if they solve a concrete task. Keep a start time and booking path on the screening row itself. | [Songkick London](https://www.songkick.com/metro-areas/24426-uk-london) |
| 27 | Image-led activity cards show rating, date range, price and discovery labels. The sample detail moves from date to time and ticket type. | Suitable for discovery shelves. A film programme needs actual times sooner than an activity overview does. | [Fever London weekend](https://feverup.com/en/london/when/this-weekend) · [Sample detail](https://feverup.com/m/135310) |
| 28 | What, Where and When at the top, followed by Tonight, weekly picks and weekend sections. Cards identify time, venue and seller or price when available. | Make the outgoing seller or cinema clear and define presets in Warsaw time. The presence of a ticket link alone says little about current stock. | [TicketWright London](https://ticketwright.com/) |

### Festivals, museums and multi-day schedules

| # | Display and functions observed | Lesson for Warsaw | Source |
|---|---|---|---|
| 29 | Bold monochrome header with an accent for the membership action. Current and Upcoming exhibitions come before a separate filterable list with day/week/month, date, venue and audience choices. Sold out and booking-soon labels are visible in the public content. | Give discovery and the schedule separate roles. Make the jump to the practical list easy, especially when the poster shelves grow. | [V&A What’s On](https://www.vam.ac.uk/whatson/) |
| 30 | Past edition. Branded festival entry leads to a dated schedule with time, category, artist, venue and city. It distinguishes online sellout from standby availability at the door. | Specify the sales channel and preserve a next action when available. Festival branding can live mainly in the relevant detail area. | [Unsound Warsaw–Kraków schedule](https://www.unsound.pl/pl/2026/warszawa-krakow/schedule) |
| 31 | Archive with Stages, Artists and Poster views. The stage view uses stage, day and start/end times in text-heavy rows and marks TBA. | Useful model for alternate views over the same data. A stage-first structure costs time when the first question is “what starts next?” | [Glastonbury 2025](https://www.glastonburyfestivals.co.uk/line-up/line-up-2025/?view=stages) |
| 32 | Compact chronological rows grouped by date, showing time or range, location, category and audience. Sold-out status appears inline. | A plain-text time-first view can work well when images would make a busy schedule harder to scan. | [MoMA Events](https://www.moma.org/calendar/) |
| 33 | Imagery, category, title and short summary support Events and Seasons browsing. Cards have save and more-information actions, with many details one level down. | Use this pattern for festival collections or special programmes. Keep routine times and booking on the main programme. | [Barbican What’s On](https://www.barbican.org.uk/whats-on) |
| 34 | Archive with quick links for days, rooms, tracks, full table and printable schedules. Compact tables organize title, speaker, date, time and room. | Organize alternate schedules around a different user need, such as what is on tonight across all venues. | [FOSDEM 2026](https://archive.fosdem.org/2026/schedule/) |
| 35 | Past edition. A full-height illustrated conference header precedes a day-switchable room/time grid and category legend. | The grid makes clashes visible. Treat it as a secondary desktop mode and keep the default screen more compact than the conference header. | [PyCon US 2026](https://us.pycon.org/2026/schedule/) |
| 36 | Exhibition discovery groups ending-soon items. Search exposes current/upcoming and date-related sorting. Example listings show venue, area and duration, with day-specific closures where known. Some search results are client-rendered. | A confirmed closure and a date still awaiting listings deserve different messages. Make both understandable alongside the calendar. | [Tokyo Art Beat](https://www.tokyoartbeat.com/en) · [Exhibition search](https://www.tokyoartbeat.com/en/events/search) |

### Adjacent products

| # | Display and functions observed | Lesson for Warsaw | Source |
|---|---|---|---|
| 37 | Featured leader, then a compact table with ranking, movement and platform options. The page explains its time windows and what activity contributes. | Explain the popularity metric, observation window and coverage. Keep the detailed table on a separate view if it grows. | [JustWatch Poland charts](https://www.justwatch.com/pl/streaming-charts) |
| 38 | Date, time and party size controls sit before filtered results. Cards show ratings and neighbourhood, with a next-available action when needed. | When a showing is unavailable, offer another known showtime. Reservation inventory and popularity counts on OpenTable have different evidence from our checks. | [OpenTable New York](https://www.opentable.com/open/new-york) |
| 39 | Date and price filters lead into rows with date, time, venue, starting price and a ticket link. Unsettled games visibly say date/time TBD. | An unknown value can remain legible in the list. Dates or availability that are still unknown should use explicit wording. | [SeatGeek Atlanta NBA](https://seatgeek.com/nba-tickets/atlanta) |
| 40 | Origin and destination lead into aligned travel options with endpoint, duration and price range, then deeper timetable and operator information. | Align the same facts across cinema rows so visitors can compare them. Add route or price comparisons only if the underlying data becomes reliable. | [Rome2Rio Warsaw–Kraków](https://www.rome2rio.com/pl/s/Warszawa/Krak%C3%B3w) |
