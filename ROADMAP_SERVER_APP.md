# Warsaw Cinema Aggregator — Server App Roadmap

Updated 2026-12-13 · **Next step — start Phase D desktop redesign using the local review-enabled preview. Staging and provider destination checks remain open.** The VPS collects schedules for 24 venues and runs automatic seat or booking checks for 20. Luna and some Elektronik events expose booking availability only. The [local prototype](prototype/README.md) already reads the VPS API through a loopback-only SSH bridge. The [public site](https://kszat99.github.io/warsaw-cinema-aggregator/) still uses a separate Windows refresh and GitHub Pages deployment.

## Resume here

Follow A–F below for current priorities. Section 11 retains the original engineering acceptance criteria. Earlier dated entries describe what was true at the time. Record measurements, failures and recovery evidence for the L2/support portfolio as work progresses.

### A. Release baseline established

- [x] Inventory the branch, working tree, installed package, deployed units and migration head. Identify the source, tests, prototype and documentation required to rebuild. Separate generated outputs, private captures, credentials and local state. Preserve existing edits.
- [x] Review the changes for secrets, commit in logical groups and verify the development branch is backed up remotely. Keep the public site's separate main checkout intact.
- [x] Reproduce the CI checks. Review the ten loop-variable warnings in film enrichment, resolve the remaining backend lint findings and track dependency deprecations. Run offline tests, strict types, wheel installation and migration checks from a fresh checkout.
- [x] Record the source commit, wheel digest, schema revision and rollback package for each release. Compare the rebuilt package with the installed files and explain any differences before deploying.

[Release evidence and repeatable checks](docs/release-baseline.md) cover the deployed source match, remote branch backup, verified rollback wheel, clean builds and migration tests. The candidate is pending deployment. Production still uses the older certifi and soupsieve versions. Include the locked environment in the deployment and rollback plan because the guarded wheel updater skips dependencies.

### B. Make current health actionable

- [x] Recheck Wisła's December 12 missing listing against subsequent refreshes and prior evening patterns. Keep retained listings unconfirmed until evidence supports a change. Check the stale price and the December 11 cluster of ratings, notification, retention and price warnings against job timings and database waits.
- [x] Share incident classification between health reporting and alert delivery. Separate active failures, uncertain data and historical observations. Test recovery, expected cutoff, schedule change and elapsed unrecovered events. Ageing out must never generate a false recovery.
- [x] Measure health query duration, payload size and lock waits as history grows. Keep the default report compact and retrieve detailed evidence on demand. Extract classification, queries and formatting incrementally with regression tests.

[Phase B evidence](docs/health-review-2026-12-13.md) records the operational findings and measured improvements. Development changes await controlled rollout with the Phase A dependency updates. After rollout compare production read times, writer waits, alert delivery and window counts. Keep Muranów prices hidden on a time mismatch. Review recurrence before changing provider policy.

### C. Debug the existing live preview

- [x] Fix first paint. Prefer today in Warsaw, then the next relevant date. Distinguish loading, expired fallback, unconfirmed listings and genuinely empty results. Test midnight rollover, missing or malformed snapshots and failed refreshes.
- [x] Load the selected day first. Measure server filtering, compressed payloads, caching and on-demand week browsing. Preserve snapshot and grouping consistency across pages. Keep discovery, posters and rating failures independent of programme loading.
- [x] Preserve filters, focus, scroll and open details during refresh. Check rating summaries against detail views and show the affected cinema and date in uncertainty messages.
- [x] Audit representative bookings across providers, including unavailable sales, booking-only events, exact and estimated prices, online fees, free tickets and stale quotes. Document provider capabilities in one place. Track missing posters, Polish descriptions, unmatched identities and duplicate groups for review.
- [x] Add automated browser regressions for these states, search aliases, combinations of filters, long titles, missing artwork and keyboard navigation. Capture representative desktop and phone layouts.

[Phase C review and cinema coverage](docs/preview-review-2026-12-13.md) record ten offline browser checks and two local SSH runs. Saved listings appeared in 0.21–0.42 s, cached live listings in 0.12 s and cold live listings in 6.39–6.87 s. The preview matched stored URLs and times for 678 verified screenings. Development only.

- [ ] Verify external destinations across providers. Measure cold and warm staging with artwork and without a saved copy. Profile slow live reads. Keep this release gate open alongside Phase D.

**Done when** a visitor can find a verified screening and reach the correct booking page even if optional data fails. Record cold and warm timings separately for SSH preview and staging. Initial staging targets are under 2 s to usable listings, under 1 s cached, under 100 ms for local filters and ideally under 500 KB of compressed initial data. Reassess against measured devices and networks.

### C.5. Improve film metadata and give operators a review queue

- [x] Expose production and original release years separately. Prefer production year in the programme summary. Use this same fallback for future general filters. Retain the source of each value and preserve disagreements.
- [x] Fill gaps from compatible verified records. Reuse durable film identities, keep screening runtime and edition local and avoid title-only cross-venue merges.
- [x] Verify ambiguous candidates using independent Polish or original titles, directors, year and cast. Retain ties and incomplete searches for review.
- [x] Keep raw credits and genre text alongside normalized values. Separate collections, marathons, concerts, stage broadcasts and other events from individual films.
- [x] Provide a private review panel with source evidence, candidate comparison, manual TMDB IDs, rejections, corrections, duplicate resolution, event types, decision history and undo.
- [x] Report coverage by group, screening and cinema. Keep independent cinemas visible.

[Local review workflow](prototype/README.md#manual-film-review) · December 13. In the 3,996-screening export, using stored original release years raises usable year coverage from 592 to 3,335 screenings (54 to 129 of 302 groups). The review panel separates 26 event groups from 276 film and short-film groups. Those films cover 3,951 screenings, with directors on 93.2%, genres on 93.5% and usable years on 84.3%. These figures describe the saved week before any manual decisions. The new automatic matcher has only been exercised offline.

- [ ] During controlled rollout, compare matcher outcomes on a fresh publication and check remakes, special editions and the Tęcza example. Track a 95% target per field on film screenings and compare venues separately. Keep manual decisions local until a reviewed production import and rollback process exists. Never expose the loopback editor on the public site.

### D. Redesign desktop and mobile around finding a screening

Use the [design brief](docs/WEBSITE_DESIGN_BRIEF.md) and [desktop research](docs/DESKTOP_DESIGN_RESEARCH.md). Test alternatives before settling the layout.

- [ ] Desktop first. Bring search and dates forward, keep discovery accessible, compact cinema rows and make showtimes the strongest visual element. Explain price, fees, availability and observation age progressively. Design intentional poster fallbacks.
- [ ] Add time, language and format filters, earliest-showing sort, shareable URLs and remembered cinema preferences. Evaluate price and rating sorts with unknown values.
- [ ] Prototype the [saved search](#saved-search-alerts) filters and show matching screenings before signup. Use the same matching rules for the preview and future email alerts.
- [ ] Give phones a dedicated layout with reachable date controls, compact filters, touch-friendly showtimes, a detail sheet and reliable return to results. Test narrow screens, keyboard focus, contrast and slow connections.
- [ ] Explain popularity as observed unavailable seats with coverage. Keep newly listed films, returning films and Polish or international release dates distinct.

**Done when** desktop and phone users can find tonight's subtitled films at selected cinemas, compare prices and book without losing context. Record usability findings and visual regressions.

### E. Stage and verify the public beta

- [ ] Keep FastAPI, SQLite and systemd while measuring contention and load. Serve the read-only API through same-origin HTTPS with bounded requests, caching and compression. Keep SSH, diagnostics, administration and collection private.
- [ ] Measure cold and warm concurrent traffic alongside scheduled jobs. Monitor latency, errors, cache behaviour, data age and public availability. Add privacy-conscious measurements for searches, empty results, filter use and outbound booking clicks.
- [ ] Verify a clean release, migration, isolated restore, rollback and external outage/recovery alerts. Run the Section 11 reliability pilot for at least seven days including a busy evening. Keep the existing public site available through validation.

**Done when** the public path meets the agreed performance and reliability criteria, rollback has been demonstrated and the cutover plan covers the Windows refresh and GitHub Pages fallback.

### F. Expand after validation

- [ ] Implement [native email notifications](docs/discovery-and-notifications.md) with confirmation, preferences, deduplication and unsubscribe. Evaluate watchlists, calendar export, price comparisons, last-chance screenings and occupancy trends using beta feedback.
- [ ] Consolidate current status, architecture, runbooks and release evidence into linked documents. Keep the active checklist short and archive dated reviews separately.

#### Saved search alerts

Let someone follow a kind of film without knowing its title. For example, “Tell me when Tęcza lists a film directed by either Coen brother from 1980–1999.” Offer **Save this search** from programme results, show why each film matches and let users edit the rule.

**Feasibility.** Director and genre are currently optional text, production year is optional, and stored ratings include source, score, vote count and freshness. A local filter is straightforward. Reliable email delivery depends on consistent credits, late metadata and the [native subscription workflow](docs/discovery-and-notifications.md#native-email-workflow). No additional cinema requests are needed per subscriber.

- [x] **Phase C — measure coverage.** [Audit by venue](docs/preview-review-2026-12-13.md#coverage-by-cinema) found 152 of 302 groups with directors, 160 with genres, 54 with production years and 104 with usable TMDB averages.
- [ ] **Phase D — match credits.** Use the Phase C.5 director list and normalized genre keys while retaining original credits. Prefer verified person IDs where available. Otherwise match unambiguous full credits, never a surname substring. Allow a director-only rule to use trusted cinema credits even without a TMDB link.
- [ ] **Phase D — preview rules.** Combine different filters with AND and selections within a filter with OR. Support multiple directors, genres, inclusive production years, cinema and format. Treat “Coen brothers” as a shortcut for Joel or Ethan and show both selections. Start with one optional rating source, an inclusive minimum score and an optional minimum vote count. Default to TMDB out of 10 when a score is requested. Offer existing Letterboxd (5) and Filmweb (10) scores. Use stored records only, with no new provider or scoring fetch. Show how many films lack required data.
- [ ] **Phase F — deliver confirmed subscriptions.** Reuse one-time and continuing email preferences, management and unsubscribe. Match verified future screenings after publication and recheck when credits or scores arrive. Missing or stale required data stays pending. Unselected fields never block a match. Revalidate before sending, group by film, deduplicate by subscription and screening across refreshes and score changes, and cap continuing mail at one per Warsaw day.

**Acceptance example from December 13, 2026.** The stored Tęcza programme lists *Śmiertelnie proste* (*Blood Simple*, 1984) on December 18, 19 and 20. Both directors are credited. The director/year rule should preview three screenings and group them in one email. A rule also requiring Crime or a TMDB minimum must wait for the missing field. Test late enrichment, same-name directors, inclusive boundaries, cancelled screenings and repeated publication without duplicate mail.

## Review and deployment history

### December 12 — readiness review, 21:38 CET

Read-only review. These measurements are a dated baseline. Recheck live status before repairs.

- **Operations.** API ready, no failed units, acknowledged heartbeat, successful local and offsite backups, empty notification queue. Seat windows 7,988/7,992 successful (99.9%), zero missed or overdue. Four Wisła timeouts recovered. Two Elektronik incidents were expected cutoffs.
- **Open alert.** Wisła returned an unconfirmed empty response for December 12 with one previously upcoming screening. Near-term refresh accepted 47/48 scopes. Horizon attempted 288/288, including 46 unconfirmed empty responses. Health also flagged historical seat incidents. Its read transaction took about 8.5 s.
- **Enrichment.** Next 24 hours had 727/756 displayable prices and one stale quote. Of 141 active identities, TMDB covered 141, Letterboxd 123 and Filmweb 121, with 20 Filmweb unmatched and zero stale ratings. All three discovery lists were operational.
- **Release.** Local HEAD c9fb94b was 75 commits ahead of the remote development branch. The VPS marker read 37a624a. All 81 compared server modules and migrations matched the working tree. There were 63 modified tracked files and 199 untracked files including outputs, with 18 untracked backend files including migrations 0018–0023.
- **Checks.** 705 offline tests passed with five warnings. Strict mypy passed on 82 files. Basic Ruff passed. Extended backend Ruff reported 268 findings, including 247 long lines and ten loop-variable warnings.
- **Browser.** The 6.7 MB fallback selected December 10 and showed zero results until live data showed 14 films and 24 remaining screenings on December 12. The local SSH preview took about 24 s through the final movie page. At 390 px wide the two discovery shelves pushed search below most of the first screen.
- **Public site.** The separate December 12 static publication contained 5,385 screenings, 23 cinema health entries and zero published alerts. Its Windows task still runs at logon.

### December 10 — health review and live-connected local preview

Audit09:43CET: no current service warnings or failed systemd units. Seat coverage
99.6% (7740/7768finished windows successful),missed0,overdue0.279heartbeat
acknowledgements since deployment, no failures.18recent screening incidents:
10recovered,1schedule change,4expected cutoffs,3upcoming Wisła NHEF events explicitly
sales_unavailable. No major new collector outage found; no production code/settings
changed. Latest near-term48/48refresh complete; horizon complete/no scope issues.
PricesOK708/726next24hdisplayable,stale0; remaining unknowns kept conservative.
All rating sources stale0/no pauses/config errors:159active,TMDB159checked,
Letterboxd139collected,Filmweb137collected/22unmatched. Local/cloud backups succeed;
DB729MiB,backups4.18GiB,disk22.20GiBfree. Notifications queue empty. Prior day's
price/ratings/schedule warnings recovered automatically after the repairs.

Live local preview now at http://127.0.0.1:8767/ (new port). Loopback-only Python
server allowlists only public GET API routes and invokes existing SSH command
access to read the VPS's localhost API. SSH forwarding is administratively disabled
and remains disabled; no firewall/authentication/public exposure changes made.
GETcinemas200,unapproved/admin API404,POSTmovies501 verified. Saved fallback
refreshedDec10–16:342film groups,4924screenings,132stored rating identities,no rating
fetch errors. Forthcoming discovery-only identities without stored ratings stay
unrated. No extra cinema/ratings fetches initiated by preview reads.

Browser loads saved data immediately with explicit capture timestamp, then real
API programme/prices/seats/discovery pinned to a revision. Refresh every5minutes
when visible/not reading details; manual “Odśwież dane” refresh preserves filters.
Live rating/description reads on opening modal or inline details have5minute
per-film cache. Failed refresh keeps last-good data with an explicit banner.
Pending initial live data do not interrupt an open detail panel. Status distinguishes
live server data from offline snapshot. All prior desktop features retained.

Browser QA verified live banner,Dec10–16dates,film details with current scores,
Polish description and both histogram types. Manual refresh preserved Ebenezer
search andDec16selection (30screenings); initial saved-data paint was immediate
while live connection loaded. No console errors. JavaScript/Python syntax checked.
Read-only integration evidence:outputs/operations-review/2026-12-10/health.json.
Local-only UI/bridge changes; production app untouched. README documents launch.

### December 9 — local full-feature desktop preview

Local prototype at http://127.0.0.1:8765/ refreshed forDec9–15. Export now reads all
stored ratings/descriptions for film identities in the week plus all discovery
entries, not merely five films per shelf. Single SSH session reads existing local
public API sequentially; no extra cinema/ratings scraping or production changes.
Programme remains pinned to one snapshot/grouping revision; export saved atomically.

Film cards now show score/star badges and open detailed modal from title/poster.
Existing details include original title/director/cast/genres/year/runtime, Polish
Filmweb description, source score/vote counts, Letterboxd lazy embed and Filmweb
histogram. When no base-film runtime exists, a single consistent screening runtime
is labelled as a screening runtime, not silently promoted to film metadata.
Prices preserve separate online fees and unknown/estimated labels. Seat status,
booking links, popular/new shelves, upcoming releases, date/cinema/search filters
and full-week film drilldown available. Fixed initial upcoming-list registration
and duplicate entries on filter resets. Current time hides started screenings;
capture date remains explicit. Legacy email form link retained.

Browser QA: actual Letterboxd chart, Filmweb10buckets, description, three rating
sources, separate2.20PLNfee, title-click details, upcoming10films/Polish dates,
film-specific week browsing andDec15 selection passed. No JavaScript errors or
horizontal overflow at desktop viewport. JavaScript/Python syntax checked.
This is a local saved preview for design iteration, not the public-site cutover.
### December 9 — collection repairs deployed and verified

Release SHA256 ec5f4bdaed50bc0c006adf452c9927aa8f9f53d1b5bba61f3a911751da3b163b.
Six source modules changed; guarded updater24.61seconds, schema unchanged, historical
counts verified unchanged during deployment.705tests passed; typing82modules and
lint passed. No host reboot, access change, request-rate increase or TLS bypass.

Tęcza accepts both exact official MSI booking paths while retaining HTTPS, host,
event-ID validation. Published booking path is preserved. Live December page parsed
42screenings. Verified scoped repair used the adapter's cached monthly response:
today/tomorrow both accepted4screenings; all12failed horizon dates rechecked,
9nonempty scopes published and3empty/no-prior-data scopes safely reverified.
Existing recovery evidence now marks earlier48-scope refresh complete_after_repair;
horizon complete with no scope issues. Original failed runs/retry history retained,
prior horizon status copied before repair, cohort age not reset artificially.

Price expiry/refresh share one absolute boundary including the shift from distant
3day validity to near-term1day validity. Helios retains6hour validity. Refresh is
scheduled1hour ahead, normal pacing unchanged. Each worker pass reconciles older
successful quotes in25-row write batches; in-flight leases/backoff/cooldowns
protected. Live validation:181expired successful next24hquotes,zero scheduled
incorrectly in future after reconciliation. New actual successful lookups from
Multikino, CinemaCity, Wisła and Amondo saved with23hour refresh interval.
Current next24h sample482/714displayable;179actionably expired quotes remain queued
for paced catchup. Do not claim instant100%coverage or mark stale values fresh.
Health/status/alerts now show displayable/expired coverage;3verified quotes expired
for over30minutes trigger freshness attention even with healthy worker heartbeat.

Muranów explicit no-places/sales-ended page classified sales_unavailable. Missing
Amondo exact event classified listing_absent; ambiguous multiple matches stay
invalid_data. Old quotes hidden in these states, rechecks paced; no sold-out count
or alternate-date price invented.49old parser diagnostics queued for real recheck,
not rewritten as resolved. Old errors remain visible until actual attempts replace
them. Continued absent provider events may remain unknown.

Overdue ratings take priority once retry time is due, before new-match searches.
Normal night windows, request budgets, leases and error backoff retained. Safe
transport categories logged; rating alerts identify stale source/film links,
latest outcome and next eligible retry. Direct Letterboxd test returnedHTTP200;
intermittent timeouts cannot be guaranteed away. Post-deployment Filmweb/TMDB stale0,
Letterboxd stale2waiting existing retry times; no provider paused. Last valid
ratings retained. Status attention remains honest while prices/ratings catch up.

Post-health10:28CET: seat coverage99.5%,missed0,overdue0,API ready,no failed systemd
units,notification queue empty. Remaining upcoming seat incident is Wisła NHEF
Pikkuli explicitly unavailable, not reclassified or fabricated as recovered.
Post-deployment local backup completed successfully; compression and normal
retention reclaimed~710MiB. Evidence and operational repair script:outputs/operations-review/2026-12-09/.

### December 9 — operational review (read-only; targeted repairs needed)

Reviewed current health10:04CET and journals sinceDec6 16:45CET. API and seat worker
active,zero automatic restarts.777heartbeat acknowledgements without failures;
notification delivery queue empty. Latest24h seat coverage99.5%,7453/7490finished
windows successful,zero missed/overdue. No missed jobs since prior review.38recent
incident groups:12recovered,11schedule changes,8expected cutoffs,7remaining
historical/current provider availability cases. Only current upcoming seat incident:
Wisła NHEF Pikkuli, provider explicitly reports sales unavailable (not proof of
sold-out seats or a collector outage).

PRIORITY1: Tęcza monthly parser fails sinceDec7 19:49CET. Live repertoireHTTP200,
actual official links now use `/MSI/OrderTickets.aspx?event_id=...`, while parser
allows only `/MSI/Default.aspx`.42published links rejected. Whole month is rejected,
so today/tomorrow refresh46/48accepted and future horizon12Tęcza scopes fail. Other
cinemas continue updating and retained data are preserved. Three service warnings
(latest partial, no fully complete refresh~44hours, horizon partial) share this
root cause; they do not mean every cinema stopped updating. Fix precise approved
endpoint support, preserve event identity/security checks, then verify real refresh.

PRIORITY2: known price freshness scheduling bug remains unfixed. Sample10:05CET:
next24h713supported jobs,663ever collected,474currently displayable,188expired
quotes all scheduled too late to refresh. Full14days7311jobs,3755ever collected,
3076displayable,596expired (468not due yet). CinemaCity369/371near-term displayable;
Multikino66/180. Other missing prices include absent adult tariffs, unverified
Bilety24 ticket/fee split and Amondo identity mismatches. Example La Gradiva source
screeningDec11 12:30, current booking API returns onlyDec9 20:15 for same show;
never substitute that other event. Fix refresh-vs-TTL boundary, monitor actual
fresh/displayable coverage, then investigate booking/source mismatch classification.

Ratings operational but partial freshness warning:158active identities/source;
averages TMDB134,Letterboxd137,Filmweb131; Filmweb134histograms (3without average),
23unverified identities. Letterboxd20not published;13timeout events since previous
review with old good scores retained. Initial health showed5stale Letterboxd,
1TMDB and1Filmweb; TMDB stale cleared during audit. No global cooldown/config
errors; retries and new-film catchup continue. Investigate remaining stale entries
and bounded transport behavior; do not bypass site access restrictions. Letterboxd
graph remains external browser embed (sample visually verifiedDec6), Filmweb
buckets persisted; do not claim a new full browser retest onDec9.

Retention alertDec7 14:07resolved14:52; logs show deferred-busy cleanup operations,
current retention complete with no backlog. Latest local backupDec9 03:30CET and
cloud upload/restore~04:21CET successful. DB729MiB unchanged allocated size since
Dec6,local backups4.14GiB (advisory6GiB),disk22.31GiBfree,B2stored1.83GiB. No storage
warning. Host uptime~47days; maintenance/reboot remains separately planned.

Evidence:outputs/operations-review/2026-12-09/{dec9-health.json,
dec9-investigation.json,summary.json}. No collection code or server configuration
changed in this review. Prioritize collection correctness before frontend work.

### December 6 — operational review (read-only; price freshness repair needed)

Reviewed live health at16:42CET and journals since theDecember4deployment.
Core API/seat worker active with zero automatic restarts, no failed systemd units,
619heartbeat acknowledgements without failed acknowledgements. Latest24h seat
coverage99.9% (8304/8314finished windows successful),missed0,overdue0. Latest48/48
near-term schedule scopes accepted;14day horizon completed. No current unresolved
upcoming seat incidents. Telegram delivery queue empty.

Since deployment:21screening incident groups in retained health evidence;7have
recovery evidence,6schedule changes,6expected cutoffs,plus historical Amondo Amelia
missing listing and Elektronik Pieśni lasu unavailable after start. These counts
are historical, not21current outages. Three Cinema City windows missedDec5 10:20CET:
Peppa Bemowo/Janki T+10 and Odyseja Arkadia T0. Local journal around that burst shows
47Cinema City attempts, queue delays~170seconds, one database-busy deferral; current
service has recovered. Review dispatch/deadline priority, do not call historical
misses a current outage or assume the exact bottleneck without further evidence.

Ratings operational:141active identities per source, no stale/configuration errors
or paused providers. TMDB141checked (120nonnull averages,21without a score);
Letterboxd123averages/vote counts,18not published; Filmweb115verified matches with
histogram buckets (113nonnull averages,2without score),26identity-unverified.
One Filmweb HTTP204 occurred since deployment; subsequent collection recovered.
Letterboxd histogram is an external embed, not stored buckets: VPS HTTP probe403,
but same official Forrest Gump embed rendered correctly in the browser. Filmweb
histograms are stored and rendered locally; TMDB does not expose a distribution.

IMPORTANT: price worker activity/collected counts hide a freshness scheduling gap.
Sample16:45CET:742supported next24h screenings,700ever successfully collected,
only90currently displayable.601expired quotes were not yet due for refresh.
Distant-screening success schedules +3days, but display TTL tightens to1day once
screening is within2days; queued next_attempt_ms is not adjusted at that boundary.
This affects mainly Cinema City and Multikino, also Kinoteka/Elektronik. Provider
circuits are not paused; last repairs' real successes remain valid, but prices
cannot be described as fully operational. Priorities: align queue due times with
freshness boundaries, protect near-term refresh capacity, and add displayable/
stale coverage to health alerts. Do not simply extend TTL or relabel stale quotes
as freshly checked.14day sample4697price jobs,4111ever collected,2847displayable.

Only active service warning is3Muranów invalid_data records reported as time
mismatch. Real GET for Najlepsza owsianka19:45Dec6 returned HTTP200 with explicit
'Brak miejsc', omitting event date/time. Classify availability separately while
preserving identity caution; do not infer free tickets or numeric sold-out capacity.
Other missing prices include unverified Bilety24 ticket/fee splits and no verified
adult tariff; preserve unknowns instead of guessing.

Storage safe: live DB~729MiB (growth~7MiB sinceDec4), local backups3.99GiB versus
6GiB advisory,22.58GiBfree. Local Dec6 03:30CET backup successful, cloud verified
upload/restore04:20CET successful, B2~1.67GiB. No new capacity warning. Host uptime
44days; pending host maintenance remains separate. No collection code or server
configuration changed in this audit. Evidence:outputs/operations-review/2026-12-06/health.json.

### December 4 — price failures repaired and deployed

Five source modules updated through the guarded updater (30.87seconds); no schema
change or loss of historical observation counts. Kinoteka GA route, Iluzjon exact
published-link fallback, explicit free-ticket support, earlier-screening price
refresh priority and provider-scoped circuit handling are live. Real VPS retries
saved22PLN+1.50fee for WATCHDOCS Nakba,25PLN for Kandydaci Śmierci and verified0PLN
for Elektronik Idzie Nowe. Cleared only the reviewed obsolete Kinoteka/Iluzjon
circuits; explicit blocks remain protected.313legacy Multikino quotes queued for
normal paced refresh and6known fixed endpoint failures queued. Fresh Multikino
quotes now include actual online fee separation.

Price healthOK, no paused providers. Backup advisory6GiB with10minute compression
grace;8GiB immediate, low-disk thresholds unchanged. Backup succeeded11:48:55UTC
(12:48:55CET), compression/normal retention reclaimed~711MiB. No analytics or manual
backups deleted. Price/backup alerts now explain scope, reason and booking link
where applicable. Full suite695passed, later added queue/free-ticket checks passed
in92-test focused run; alert wording check also passed. Typing82modules and lint
passed. Local prototype refreshed:457groups,11rating records.

Seat coverage99.5%,zero missed/overdue at verification. Remaining separate current
conditions: Luna explicitly ended ticket sales, Amondo Amelia absent from listing,
and a stale-source skip; do not fabricate seat counts or resolve absent listings.
Host maintenance/pending OS updates and reboot remain a separate scheduled task.

### December 4 — pre-repair overnight audit (historical snapshot)

Core healthy:99.5%seat windows successful,zero missed/overdue windows,latest48/48
schedule scopes accepted,API/seat worker no unexpected restarts,163observed
heartbeat acknowledgements without failures. Notifications drained. Ratings warning
resolved07:20CET; current ratings/discovery/retention/offsite statusOK.

Price warmup:745/754next24h jobs have fetched data;525displayable,including all386
Cinema City screenings in that window.207/208near-term Multikino quotes still
lack displayable split, mostly old cached rows without fee fields; prioritize
these for actual paced refresh.14day queue5927jobs,2697collected,2267displayable.
Kinoteka price circuit paused after numbered-seat ticket requests on GA events:
correct /ga/tickets returns200 andWATCH DOCS normalny22+1.50. Add GA route and
recognize that explicit normal label; individual400s must not pause all venue
prices. Iluzjon two individual film URLs500 while ordinary control works: scope
retries/circuit appropriately. Explicit free Elektronik ticket0/0 is wrongly
rejected. Other conservative missing-price cases include moved Helios starts/404,
Muranów date validation and one absent Amondo event.

Recent seat failures: Młociny Chmurka provider unavailable,Helios Pikkuli temporary
maintenance,Młociny Hokus repeated time changes. Current availability checks:
Amondo Sekrety missing listing/old eventSOLD_OUT identity unconfirmed;Luna
Narodzenie15:15explicitly ended booking,one stale-source window skipped.
These are distinct from a core host outage; historical incidents remain retained.

Backup advisory resolved: first seenDec3 22:33during deployment copy,notification
cleared23:03. Local3.86GiB versus4GiB warning,22.59GiBdisk free. Local backup03:30
and cloud upload/restore04:19 succeeded;B2stored1.60GiB. Managed copies2478.6MiB,
7deployment copies1211.7MiB,legacy/manual262MiB. Price tables/indexes only3.8MiB;
live DB715MiB,mostly seat/schedule history and indexes. Retention already compresses
all but latest managed copy and bounds daily/weekly/deployment copies. Recommend
backup grace/completed-state reporting and realistic e.g6GiB advisory rather than
repeated transient4GiB alerts; do not delete analytics history or unreviewed manual
copies. Host also has pending OS updates/reboot-required; schedule maintenance
rather than interrupting collection during this audit.

Evidence: outputs/operations-review/2026-12-04/overnight-review.json.
No code,deployment,retention policy or manual cleanup changed in this audit.


### December 3 — verified fee rules implementation

User checked Wisła30+1.40, Luna25+2 (display27), Kultura weekday22 with no
extra line. Provider resolver separates a known nominal ticket amount from an
unknown internet fee for Atlantic/Tęcza/Amondo/Muranów/Iluzjon/Kultura. Wisła
uses its strictly numeric NORMALNY label and actual returned total difference;
no universal MSI fee formula. Luna supports only the reviewed NORMALNY27 price
point as25+2, estimated when applied to another screening; other totals and
unnumbered Elektronik remain unresolved. Kultura's exact reviewed weekday22
point records fee0; no blanket zero-fee rule. Multikino subtracts the actual
feePriceInCents field rather than a hardcoded fee. Cached compatible quotes can
be reclassified with original timestamps retained and no extra network calls.
Legacy Multikino records missing fee fields await their existing paced refresh.
See docs/ticket-fee-discovery-2026-12-03.md for evidence and limitations.
Deployment verified: guarded26.12-second update, no schema/history-count changes;
689tests passed, mypy82files and lint/JS checks clean. Reclassified557cached quotes
in short compare-and-swap batches without requests or altered check times.
API-backed preview confirms Wisła30+1.40, Luna25+2 (price-point estimate),
Kultura22+0 for the exact reviewed bookings. Preview refreshed451groups with
929normal/estimated quotes at verification; pending backfill and unmatched fees
remain explicit. API/seat worker/price timer active, API restart count0;
managed backup completed, local backup total3.9GiB after cleanup.



### December 3 — remaining fee discovery (research, not deployed)

Investigated all remaining price systems using fresh upcoming bookings, public
API/HTML/JS and official tariffs. Multikino exposes an explicit included fee
field (current300grosz); sample21.90 splits18.90+3.00. Atlantic30,Tęcza25,
Amondo26,Muranów28 match their published ticket fares. Iluzjon normal25 is readable;
a shared2% fee translation is not proof of an active surcharge. These known
nominal amounts should not be hidden merely because exact online fee is unknown.

Manual verification narrowed to3 exact Dec4 bookings: Wisła16:20 event115795
(label normal30, returned31.40), Luna16:30 event1029181 (returned27, nominal/
commission unclear), Kultura17:45 event53916 (normal22, later fee unclear).
All3 links returned200 and matching dates/times. No seats/cart/orders were
created during research. No production pricing rules changed in this pass.
Next: incorporate verified provider field semantics and report online fee unknown
separately, then use the user's3 checks to finish the ambiguous mappings.
See docs/ticket-fee-discovery-2026-12-03.md for evidence and direct booking links.


### December 3 — Cinema City estimated adult prices enabled

All seven Cinema City venues now participate in the paced price queue. Per exact
booking, validate presentation ID, cinema location ID and Warsaw start; read one
public presentation GET and use maxPrice minus220grosz internet fee. Explicit
kind=estimated/reason=inferred_adult_from_screening_range; never a proven minimum.
Only one understood available-seat range is accepted; hidden/multiple groups stay
unknown. This user-approved inference matches seven manual venue checks and the
current official tariff. Wednesday is taken from the actual event price, not a
calendar override: Dec9 Arkadia ordinary2D20.90,4DX50.90,SadybaIMAX44.90, each
plus2.20 online. Kinowa Środa excludes IMAX/4DX/ScreenX and holiday Wednesdays;
special events may differ. Official tariff and terms linked in collection docs.

Compatible wheel deployed; API/seat worker/price timer active. Planner includes all
24 venues (raw tariff readers; ticket-only display still requires a split for
other providers). Shared City price budget remains one request per minute across
seven venues. Initial 14-day backfill is gradual. First14City quotes succeeded,
no provider failures/cooldown at verification. New focused price/public API suite
69passed, mypy82files clean, Ruff and JS syntax checks passed.


### December 3 — ticket price and internet fee separation

User confirmed normal versus family/card/concession categories for seven Cinema
City venues and Ujazdowski. These examples are reference observations, not fixed
venue tariffs. Main API/prototype price now means the ticket excluding internet
fees; a separate fee field displays the online add-on. Mandatory hall/format
supplements remain in the ticket. REST/Bilety24 split arithmetic is tested.
Unseparated online quotes stay unknown, including older cached records until
recollected. Automatic Cinema City labelled tariffs remain a follow-up. Ujazdowski now
uses a verified same-session initial-form transition and validates exact event,
start and single normal ticket (20.00 sample); no ticket quantities are submitted. The Północna sample is verified as location1096/Białołęka;
seat probes reject a response for another cinema. See docs/ticket-price-collection.md.
Deployment verified after the ongoing 48-scope refresh completed: guarded update
20.37 seconds, protected historical counts unchanged, API/seat worker/timers active.
Automatic price collection persisted Ujazdowski20.00 (online fee unknown),
Kinoteka30.00+1.50 and Helios32.90+1.50. Five previously explicit Bilety24
commission splits were retained without new requests; other unseparated legacy
quotes remain unknown. Full suite668passed before the Ujazdowski extension;
then65focused price/venue/dispatch and24public API checks passed; typing/lint clean.



### December3 — screening price collection

Implemented schema0023 and an independent durable price queue fed by committed
schedule/horizon revisions. Initially16 researched venues; Ujazdowski brings the
price-reader set to17 initially; the later explicitly estimated Cinema City
fallback extends the price queue to all24 venues.
API screenings/movie groups and the prototype display normal/from/unknown prices,
category/zone,timestamp and fee uncertainty. No legacy public-site cutover.
Single-seat availability filters cheaper Multikino zones and excludes sofas,
packages and card offers;unverified final-fee arithmetic prevents an all-in minimum
claim. Bilety24 supports verified available-seat category minima. Requests are
paced/cached,with near dates first and gradual14-day backfill;provider access
blocks/retries and price-worker health are monitored separately from seat checks.
See docs/ticket-price-collection.md for refresh intervals,limits and operation.


### December3 — ticket price feasibility (research only)

Reviewed all24 schedule venues for unrestricted adult ticket prices. Named normal/
general-public fares found for16 venues;Cinema City's seven venues expose ranges
without verified adult-category mapping;Ujazdowski has published tariffs only.
Confirmed Film Dnia15.00/16.50online for today's Rozważna i romantyczna.
Use screening-specific categories and mandatory fees rather than a cheapest-price
field or simple weekday rule. Price collection/display is not implemented. See
docs/ticket-price-feasibility-2026-12-03.md for all venues,links,fees and limitations.


### December 3 — Filmweb histogram repair

Diagnosed the provider pause: Filmweb omits zero histogram buckets; the strict
parser incorrectly rejected valid low-vote film responses, triggering a global
validation-error circuit. Missing fields now default to zero only with an exact
vote-total check; malformed explicit values remain rejected. A per-film histogram
inconsistency cannot pause every film, while transport/access protections remain.
Structured failure logs show film identity,source URL,HTTP status and validation
code/counts. Deployed with history-count checks and a consistent rollback backup.
Cleared only the diagnosed parser circuit, preserving the shared minute budget.
All630 tests,strict typing and lint passed. The normal daytime worker and a
subsequent automatic timer poll stored new sparse histograms successfully; Filmweb
provider failures and cooldown are zero. See docs/film-ratings.md for evidence and
refresh policy. This supersedes the earlier cooldown caveat below.


### December 3 — deployment verified after interrupted session

- Both additions are deployed on the VPS. The regular refresh completed48/48
  cinema/date scopes. A targeted Tęcza14-day run completed13 accepted dates plus
  one empty/unconfirmed date, preserving the existing programme. Current snapshot
  contains58 Tęcza screenings and23 title groups;21 have enrichment records.
- Filmweb has96 nonempty Polish descriptions stored (100 checked records), with
  attribution exposed through the ratings API. Verified Forrest Gump in the local
  prototype: Polish description, source link, score and vote histogram render.
- All628 tests pass; strict typing over79 server files, configured lint and JS
  syntax checks pass. Updated health fixtures to use the configured cinema count.
  Fixed a pre-existing Windows test isolation issue: clearing/restoring the whole
  environment removed empty Git config values from child processes; tests now
  modify only the TMDB setting under test.
- Seat collection remains unchanged: Tęcza schedule/metadata only. Overnight
  scheduled-seat coverage99.7%, no overdue unfinished checks, no failed units.
- Operational caveat: Filmweb automatic collection is currently in its persisted
  cooldown after repeated invalid rating payloads; stored descriptions/ratings
  remain served. Do not bypass the cooldown or describe enrichment as fully green.
  Follow up with response diagnostics when eligible. Backup post-update cleanup
  completed successfully; no outage or full disk was observed.

### December 2 — Polish Filmweb descriptions and Tęcza schedule integration

Implementation: schema0022 stores short Polish Filmweb descriptions separately
from cinema/event metadata. Verified matching previews save descriptions alongside
rating work; existing verified Filmweb matches receive one paced preview backfill.
No extra nightly synopsis stream. Empty summaries are recorded as checked, and
summary updates preserve rating observation timestamps. The existing ratings API
exposes attributed descriptions; the Polish prototype displays them in film details.

Tęcza joins the server schedule catalogue (24 venues; seat collection remains20).
Its14-day window uses one monthly repertoire read, or two across months, cached
within a collection run. Each failed month is bounded to two HTTP attempts.
Explicit `Brak biletów` rows retain the screening with no booking link; absence of
sales is not proof of full occupancy. Film pages provide posters/runtime/genres,
and director/country/year where stated. Recognised exhibition labels are removed
from matching titles while advertised titles remain available. Film-page reads
are cached and spaced3seconds apart. Tęcza seats require a separate validated MSI
parser/cutoff activation and are not enabled by this schedule change.

Validation: production-copy migration preserved668 rating rows and protected
history counts; integrity passed. Live repertoire returned56 screenings within
December2–15 from one request, including one explicitly unavailable booking.
Relevant94-test and97-test regression groups passed; the added unavailable-row
regression and affected22 tests passed after the live edge case was found.
Earlier research notes below describe the pre-approval state.


### December 2 — description comparison; Tęcza integration deferred

Owner requested a source comparison before restoring descriptions or fully adding
Tęcza. Current enrichment/public film data intentionally omits synopsis/overview;
`without_descriptions` also removes the retired fields from old cached payloads.
No description collection/API/schema change has been deployed for this review.

Sampled the current top five popular films: Igrzyska śmierci: Wschód słońca w dniu
dożynek, Ebenezer, Hokus, Violetta Villas and Poznaj swojego teścia. All five matched
on both sources. Filmweb Polish synopsis lengths: 30/20/18/12/29 words. Letterboxd
English synopsis lengths: 35/43/53/52/53 words. Taglines are separate promotional
slogans and must not be used as if they were plot summaries. The one-off sampler
shared each provider's persisted minute budget and respected provider pauses;
it did not modify ratings, matching decisions or scheduled jobs. Evidence:
outputs/operations-review/2026-12-02/description-samples.jsonl.

Proposed future preference: Filmweb short Polish synopsis, with explicitly labelled
fallbacks/source attribution. Letterboxd JSON-LD synopsis is already returned with
normal rating-page reads; Filmweb `plot.synopsis` is returned with matching previews
but not rating-only responses. Save descriptions per verified film identity and
retain them without additional nightly preview reads. Existing films can receive a
bounded paced backfill if this feature is approved.

Tęcza load estimate: one monthly HTML read (two when the window crosses months),
not74 booking requests. There are31 distinct linked film pages to cache separately.
Maelström page exposes title/series,88min,NAP,drama,16+,poster and showtimes but no
synopsis/year/director. Violetta page additionally gives director/country/year in
free text, mixed with event/Q&A promotion. Separate base-film facts from event text;
strip only recognised exhibition labels such as Villeneuve while retaining the
original advertised title. Do not copy a Q&A announcement to every screening.

### December 2 — Kino Tęcza feasibility (not activated)

Inspected https://kinotecza.pl/repertuar/ and anonymous booking pages from the VPS.
The WordPress/Kadence site renders its monthly repertoire in HTML: 74 screenings,
31 distinct advertised titles, December 2–29. There are 56 screenings within the
current 14-calendar-day window. January (`?rep_m=2027-01`) explicitly says
`Repertuar wkrótce`; a missing date must not be inferred to mean confirmed closure.
Titles, times, version, runtime, age/genre, film-page links and posters are exposed;
film detail pages can also provide production year/director in their text.

Booking uses the existing MSI/ASP.NET family at https://bilety.kinotecza.pl.
The normal hidden-state session handshake opens numbered seat maps without a
browser or selecting seats. At 14:42 CET, event129 Violetta Villas (today18:00)
returned SeatCount145, selectable controls135 and OccupiedSeats10; event90
Villeneuve: Maelström (today20:30) returned 145/129/16. Numeric fields corroborate
one another. Our current strict MSI parser rejects the absent visible capacity
markers, so activation needs a tested Tęcza-specific count-source rule and host
allowlisting rather than assuming the existing parser works unchanged.

Event166 Mali detektywi i tajemniczy prezent (December6,12:00) is unnumbered and
offers quantities0–4; this is booking availability only, not seat counts/capacity.
Event128 Złudzenia z Yukushimy (today15:30) already reports sales unavailable.
No sold-out/cutoff explanation or fabricated full-occupancy observation is justified.

Next: catalogue/schedule adapter using one monthly response (two when the window
crosses a month), MSI numbered-map support, availability-only handling for unnumbered
events, existing enrichment/health integration, then a small monitored pilot and
separate cutoff verification. Shared software does not establish a shared cutoff.
No production catalogue, scheduling or collection changes made in this assessment.
Research evidence: outputs/operations-review/2026-12-02/tecza/.

### December 2 — Filmweb ratings activation

Added Filmweb to the existing initial/nightly ratings worker with independent
durable minute spacing, existing retry/backoff/circuit-breaker policy and the same
active-film eligibility rules as Letterboxd. Search, candidate verification and
rating retrieval each consume one separately paced request. No page visit triggers
an upstream call. The API now serves Filmweb averages/vote counts and validated
1–10 distribution buckets; the desktop prototype includes a labelled local chart.

Matching requires a unique title/year/director candidate. For missing production
years, exact original title plus a named director and uniqueness are required;
known-year mismatches are rejected. Candidate checks and progress persist in SQLite.
Unmatched identities remain explicit and are not reported as provider downtime.
See docs/film-ratings.md for policy, unofficial access caveat and expected backlog.

Production-copy migration preserved 546 rating records and existing provider
budgets, preserved protected collection/history counts and passed SQLite integrity.
Migration took 1.20 seconds including integrity verification. The guarded initial
activation passed in 22.48 seconds; the final matching fallback passed its guarded
update in 36.23 seconds. Schema 0021 and installed sources were verified. The
normal scheduled worker matched Forrest Gump and saved 8.54855/10 from 1,051,335
votes, with ten histogram buckets summing to that total. The public API returns
the stored result; both Letterboxd and Filmweb charts rendered together in the
browser. The prototype capture was refreshed from the live API (December 2).
Ratings health is `ok`; initial Filmweb backlog is 122 eligible identities with
one complete at verification, zero provider failures/cooldown and zero stale rows.
The earlier strict missing-year decision for TMDB 62 was requeued with evidence
retained for the deployed original-title/director policy; provider pacing was kept.
A fresh post-deployment local backup completed successfully at 14:05 CET.
114 relevant tests passed across ratings, API, health, discovery, database and
backups; strict typing (77 files), configured lint and JS syntax checks passed.

### December 2 — operational repairs

Deployed six reviewed application files through the guarded updater; historical
table counts were preserved and API/worker readiness passed. Maintenance took
24.48 seconds in a verified quiet gap. Regression validation: 103 tests, strict
backend typing (75 files), configured lint and whitespace checks passed.

- Multikino: combine previous/current business-day feeds into actual Warsaw
  calendar dates, deduplicate, cache adjacent feeds and retain conservative pacing.
  Late-night screenings keep their actual timestamps. Unexpected scopes remain
  errors; one bad retry scope no longer aborts all subsequent cinema repairs.
- Discovery: defer known SQLite BUSY/LOCKED contention to the next normal poll,
  retain published lists and committed provider pacing/reservations. Cache reuse
  now checks both local lists and their error state. Live discovery API returned
  HTTP 200 with all three lists `ok`, ten items each.
- Booking identities: refreshed Helios Blue City and Multikino Targówek for
  December 3 (37 and 49 accepted screenings). Both missing event IDs disappeared
  from the fresh provider schedules. Twenty pending old checks were superseded;
  the two earlier failed checks remain as history with schedule-removal evidence.
  Current booking probes succeeded: Helios Pikkuli at 10:00, 132 available / 133
  capacity; Targówek Hokus at 12:35, 39 available / 80 capacity. These are current
  listings, not proof of a one-to-one replacement for the removed events.
  Helios's explicit screening-not-found response now triggers the existing
  targeted verification workflow rather than a generic upstream-error incident.

Live horizon repair completed: all four December 15 scopes accepted (Młociny 4,
Złote Tarasy 1, Targówek 4, Reduta 3). Horizon status is complete with no remaining
scope issues. The regular refresh timer was restored after the repair; API, seat
worker and both refresh/retry timers are active, with no failed systemd units.
A fresh local backup passed and compressed the new deployment rollback copy.
Final report: discovery `ok`, horizon `complete`, heartbeat acknowledged and alert
evaluation successful. Current unresolved upcoming screenings: zero; service
issues: zero. Rolling coverage is 99.8%, with zero missed/overdue windows. Historical
seat incidents still make the detailed health command return ATTENTION/exit 1;
this is not a new service outage. Database is about 606 MiB, local backups 3.46 GiB
and disk free 23.7 GiB. Continue watching the existing 768 MiB database warning.
Evidence and test output: outputs/operations-review/2026-12-02/. No missing
historical seat counts were invented, and no alert records were erased.

### December 2 — weekly operational review

Read-only review of November 25–December 2. Seat windows: 51,121/51,259 successful
(99.7%), zero missed or overdue. All 1,998 heartbeat attempts acknowledged and all
670 evaluator runs completed. Seven daily offsite backups passed upload/restore
verification. Ratings currently have zero stale records. The repaired Carrie
collector saved later successful observations, including 20 available / 29 total
at its final observed pre-start check.

Outstanding work before further frontend development:

- Correct Multikino trading-day/calendar-day handling. A live December 15 feed
  for Młociny returned four December 15 screenings plus December 16 premieres at
  00:05/00:15. Strict scope rejection also aborts horizon retry processing.
  Four Multikino cinema/date scopes for December 15 currently need verification.
  Preserve actual timestamps when routing overnight shows to calendar dates.
- Verify two upcoming booking identities: Helios Pikkuli on December 3 at 11:00
  explicitly returns screening-not-found; Multikino Targówek Hokus at 12:00 returns
  event-details 404. Distinguish changed/removed schedules from transient API faults.
- Harden discovery against recurrent SQLite contention. Weekly logs include
  failed writes in discovery_upcoming.reserve and a failed discovery.revision
  read. All discovery lists have recovered; avoid unsafe mutation replays.

Storage is 587.7 MiB database, 3.42 GiB local backups and 1.53 GiB cloud, with
about 23.8 GiB disk free. Local retention is holding, although history growth
still requires review before the 768 MiB database warning. Audit evidence is in
outputs/operations-review/2026-12-02/weekly.json. No production changes were made
as part of this review.

### November 25 — rollback retention, ratings eligibility, Amondo halls

Nightly backup now retains the newest three updater-created rollback copies plus
one per four older ISO weeks. Pruning follows integrity validation of a fresh
managed backup. Only exact timestamped backup-pre-update names qualify, keeping
manually named copies protected. Live execution retained seven deployment copies,
retired sixteen redundant copies and reduced backup usage from 3.97 to 3.14 GiB.
Regular daily/weekly retention and raw observation history are preserved.

The overnight backup confirmed that future-listed films were marked inactive
while fresh publication metadata links were incomplete, then reactivated during
the day. Ratings planning now preserves eligibility through the last known
upcoming screening. Records expire naturally at that time. Removed listings can
therefore receive cache refreshes until their last known start. Updates older
than 48 hours can catch up during the day with existing provider minute spacing.
Both providers have successfully started refreshing the stale records.

Amondo Carrie/FEDERA has two same-show/same-time events, with the second named
Sala 2. A unique exact full advertised title now disambiguates them. Otherwise
the ambiguity error remains. Live verification selected event 363877 and counted
24 available / 5 unavailable / 29 capacity. Asterix event 363753 still returns 404
for its seat plan. Its current finished/sold-out state cannot reconstruct missing
earlier counts, which remain missing.

66 targeted tests, strict typing and configured lint passed. Guarded deployment
preserved historical table counts. Monitor the automatic ratings catch-up and
the next scheduled Carrie check for persisted recovery evidence.

### November 21 — heartbeat contention and backup capacity

Alert evaluation now retries its initial read-only health report up to three
times for SQLite BUSY/LOCKED errors, with one- and two-second backoff. Alert
state mutation and message delivery are outside this retry, and persistent or
unrelated failures still fail evaluation.

Reviewed live growth at 503 MiB, chiefly retained seat jobs/observations and
their indexes. Backup capacity is now 1024 MiB per database, with a 768 MiB
warning. Cloud storage warns at 3 GiB and stops at 4 GiB, including hidden
versions and the existing upload/repack reservation. The previous 2 GiB guard
blocked today's upload despite only 1.04 GiB stored remotely. These are internal
budgets and remain below B2's first 10 GB free storage allowance.

Nightly local backup retains one raw managed copy, compresses older retained
copies with SHA256 verification, and continues seven-daily/four-weekly retention.
After a verified local backup, deployment rollback copies are all retained as
checksum-verified gzip archives. Raw observation history is preserved. Targeted
alert, heartbeat, health and backup tests passed (67 tests), plus strict typing
and configured lint. An additional all-rollback compression regression passed,
bringing the targeted total to 68. Guarded deployments completed with protected
counts unchanged.

Live verification on November 21: cloud upload and restore completed at 13:57 CET,
with matching SHA256, integrity/foreign-key checks, and restored counts including
377,031 seat observations. B2 storage is 1,243,308,093 bytes (1.16 GiB).
Local backup/compression completed at 14:00 CET; local backups now occupy
4,085,062,434 bytes (3.80 GiB), including ten managed and forty rollback gzip
archives. One raw managed backup remains. Final evaluator status is success,
heartbeat acknowledged (HTTP 200), and offsite status is ok. Relevant recovery
notifications were delivered. Optional rating freshness and historical seat
incident warnings remain separate.

### November 10 — film-first desktop prototype

The [local review build](prototype/README.md) uses a dated capture of the API's
programme, availability, and discovery data. Review the poster shelves, date and
cinema filters, film details, and showtime booking flow before connecting the UI
to the live API. Mobile design follows desktop review.

November 12 iteration uses a black/charcoal theme with lime accents, larger posters
and shorter labels. Removed operational measurement totals from film dialogs.
Letterboxd histograms use the official external iframe and load only when film
details open. Prefer the verified Letterboxd film slug over the TMDB redirect
for the embed. Verified the Godzilla Minus Zero histogram in both the local
dialog and expanded programme details. External embeds can still be unavailable
in individual browsers; retain the direct Letterboxd link.
Preview data remains the November 10 capture, labelled as archival.

### November 9 — discovery, heartbeat and local backup fixes

Deployed with the guarded updater. New schedule snapshots carry film links only
for identical upcoming screenings with unambiguous prior metadata. Restored
seven exact Szwagier links in the live snapshot. Discovery evaluates upcoming
availability against current links. A confirmed Cinema City catalogue asset
links its 2026 Lalka screenings to the verified film in discovery and movie
browsing. Independent Iluzjon classic links and stored observations are preserved.

Health uses the last completed heartbeat during the first 30 seconds of an
in-progress ping. The nightly backup job keeps one raw deployment rollback
and checksum-verifies older copies as gzip archives. Managed retention continues
to keep seven daily and up to four weekly recovery points. The 512 MiB offsite
snapshot limit still applies, so track database growth separately from local
archive usage.

Live verification returned seven Szwagier screenings, one Lalka card in the
popularity list and 163 listings via that card. The local backup completed and
three archived rollback copies passed checksum verification, bringing local
backup storage to 3.72 GiB. Readiness, heartbeat delivery and 573 tests passed.

The later Ujazdowski repair records `confirmed_closed` when the official
repertoire selects the requested Warsaw date and shows a single closure card
with no showtimes. Regular refresh and horizon repair publish that cinema/date
as verified with zero listings. Blank, mismatched and conflicting responses
do not qualify. The November 18 horizon retry completed and published the
closure while retaining the old snapshot. The full suite passed 582 tests.

### November 5 — Amondo and Lalka repairs deployed

See [repair release notes](docs/repairs-2026-11-05.md). Amondo now recognises
unnumbered offers and returns booking availability with a separate remaining-ticket
quantity; it does not request a numbered map for those events. A real worker
diagnostic returned32remaining tickets for today's17:30festival screening, with
all seat-count fields null. Independent provider-director conflicts now reject
TMDB identities even when cached/complete; unverified aliases cannot adopt a
verified same-title film. Discovery retains verified metadata over newer empty
payloads. Audited Lalka correction relinked1,241retained screening references to
modern TMDB1321666; old payloads, actual1968film and all seat observations preserved.
Live popularity API now shows one modern Lalka entry,17,417observed unavailable
seats across472measured screenings. Guarded deployment12:47CET/15.59s, migration
count checks and rehearsals passed; full569tests plus subsequent targeted tests,
types, configured lint and secret scan passed. Public Amondo quantity projection
verified; ratings/discovery healthy. Existing Amondo incident awaits its next
scheduled14:30CETcheck because diagnostics do not resolve scheduled incidents.
Post-repair backup verified, backup-budget recovery delivered, rehearsal copies
removed. Earlier failed observations remain unchanged.
Next: native email matching/subscriber/outbox/provider work and responsive design.

### November 5 — operational and discovery API review

See [review and evidence](docs/operations-review-2026-11-05.md). Discovery is deployed
and enabled: all three lists return10items; TMDB96/96activefilms, Letterboxd82/96
with14unpublishedratings. Collection99.8%over48h, zero missed/overdue windows;
571acknowledgedheartbeats, no current delivery backlog or failed units. Latest
46-scope refresh and276-scope horizon complete; earlier horizon/backup-budget
alerts recovered. Database383.48MiB unchanged in allocated size,25.62GiBfree.
Before publishing discovery cards, repair Amondo's unnumbered festival event
(salesInfo200/32remaining tickets but numbered-map404) and modern Lalka incorrectly
linked to1968TMDB81315 in retained commercial metadata, splitting ranking totals.
This review changed documentation only; original observations/alerts preserved.
Native public email and frontend design remain upcoming work.

### November 3 — discovery backend and API implementation

Implemented stored top-ten popular/arrival lists, durable first-discovery facts,
and paced/resumable upcoming-film discovery with verified country/type dates.
New read-only `/api/v1/discovery` serves snapshots without provider calls or
ranking work; `/api/v1/movies?film_id=...` selects screenings by film identity.
Monitoring exposes individual list failures/freshness and preserves last-good
data. Upcoming shares the ratings worker's durable TMDB budget; polling cannot
double the source request rate. New UI and native email matching/delivery are not
implemented in this step; existing public site and Forms subscriptions stay live.
See [discovery API operations](docs/discovery-api.md) for semantics and release
evidence. Full suite558passed; subsequent targeted checks/types/lint/secrets pass.
Final production-copy migration preserved history and backfilled676first-seen
facts in0.388s. Resource-limited list build18.489s/160.4MiB, max read transaction
201.3ms. Production deployment and enabled timer verified November5; all three
lists have successful published snapshots (see current review above).
Next: verify initial upcoming list and then implement safe flexible notification
matching, confirmed subscriber/outbox workflow and a free email delivery provider.

### November 3 — discovery and native email requirements agreed

Product decisions and proposed backend/API sequence are recorded in
[discovery and notifications](docs/discovery-and-notifications.md), with a current
scope summary at the top of the [design brief](docs/WEBSITE_DESIGN_BRIEF.md).
Rank by unavailable-seat totals across seven completed days, accept partial
coverage, and identify arrivals by first discovery in our listings. Upcoming now
targets Polish releases within 90 days, including films already released abroad;
advance bookings remain eligible. Ten entries per list, five initially visible on
wide screens, filter-independent. Polish UI; responsive film-detail popup proposed.
Native email replaces Forms/Apps Script with one-time/continuing alerts and a free
delivery provider to be selected. Matching must support accents, English aliases
and meaningful partial titles; prevent Opi/Chłopi substring collisions while allowing
Avengers -> Avengers: Doomsday. Exact selected-film and broad query subscriptions
are distinct. Current script's bidirectional substring matching is confirmed in
source; production matching has not been changed here. No new discovery/subscriber
endpoint, collector or sender has been enabled by this documentation update.
Next: audit durable first-discovery/final-observation evidence, build stored list
snapshots, then add typed read-only discovery API. Keep current collection running.

### November 3 — paced film ratings backend

Deployed and enabled November 3 at 13:46 CET (10.81-second guarded update), with
73 active verified films registered from the freshly published programme.
Implemented TMDB and Letterboxd latest score/count collection, verified-identity
deduplication, persisted request budgets, initial lookups and active-film nightly
refreshes (00:00–06:00 Warsaw). Read-only ratings API and health monitoring added;
failed refreshes preserve last-good values. Migration rehearsed on a production
copy; 74 active verified identities planned in 0.202s with history counts unchanged.
Real isolated VPS requests successfully collected both sources. See
[film ratings operations](docs/film-ratings.md) for deployment status and limitations.
Letterboxd histogram is an official embed reference, not stored bucket counts;
TMDB histogram is unavailable. No rating-over-time history. Frontend integration,
on-demand iframe/CSP verification and display remain future work.

### November3 — discovery feature scope before frontend design

Two requested homepage poster carousels are captured in the
[design brief](docs/WEBSITE_DESIGN_BRIEF.md): popular films over seven completed days
and recent arrivals. Define ranking/coverage and verified release versus first-seen
semantics before layout/implementation. Ratings research recommends TMDB score/vote
count first; other services need supported access/display review. Current metadata
lookup remains provider-first; the ratings backend is now implemented as above. Frontend redesign is
deferred while page/feature scope is agreed.
Letterboxd sandbox subsequently inspected: public-page rating parser/cache is
reusable with expiry/failure-preservation fixes and a new verified film resolver.
One ordinary VPS request succeeded with rating fields. Proposed bounded nightly
refresh plus first-seen lookup is documented in the brief; no ratings collector is
enabled at that research stage; implementation is recorded above. Historical sandbox ratings are not presented as fresh.
Further research found Letterboxd's official histogram/weighted-rating iframe,
supporting TMDB/IMDb identifiers. Evaluate a lazily loaded film-detail embed before
custom histogram scraping; both chart endpoints returned403 from the VPS despite
main-film-page200. Direct browser test of the official embed rendered its histogram
and weighted score; parent-page/CSP integration remains open. User explicitly excludes
rating-over-time history: current TMDB/Letterboxd score and vote count plus rating
distribution only. Main experience remains selected-day programme grouped by film;
inline film details/other dates are proposed before committing to full film pages.

### November 3 — concise notifications and scoped retries

Implemented and locally verified: short impact/action Telegram messages; retry-first
seat notifications; recovery only after a successful observation; historical gaps
kept out of current-service counts. Missing schedule listings are distinct from a
stopped collector, including while the next batch runs. Added bounded hourly retries
for unresolved future cinema/date scopes with persisted budgets, pacing and guarded
publication. Seat history unchanged; unavailable booking never invents occupancy.
531 tests, types/configured lint/source scan and isolated wheel installation pass.
See [release notes](docs/alerts-2026-11-03.md) for behaviour and activation evidence.
Deployed12:02CET with rollback protection in12.4seconds;96assets match/schema
unchanged. Real scoped retry published Luna November5 (eight screenings) and Wisła
November7 (one); warning resolved and recovery delivered. API/worker/heartbeat and
alert delivery healthy;99.8%coverage with zero missed/overdue checks. Amondo booking
uncertainty and DB early-warning remain explicit. Public website unchanged.

### November 3 — alert assessment and proposed redesign

See [the alert design proposal](docs/alert-design-proposal-2026-11-03.md) and
[operations review](docs/operations-review-2026-11-03.md). Live read-only rechecks
recover eight Luna November5 screenings and one Wisła November7 screening; saved
overnight warnings have not been republished/cleared. Tonight's Amondo `Bez końca`
has no successful seat observations; disabled booking must not create synthetic
full-occupancy counts. Before frontend implementation, prioritise service-alert
classification, bounded scoped horizon rechecks and concise impact/action-based
alerts. These are proposed follow-ups, not implemented/deployed changes.

### November 1 — website design research and first proposals

Research and proposed feature placement are recorded in
[the website design brief](docs/WEBSITE_DESIGN_BRIEF.md). First interactive proposals
compare film-first desktop/phone browsing with a time-first phone alternative.
They use illustrative data and are not an approved design or deployed frontend.
Review browsing, filters, availability language and film-detail placement before
implementation; test narrow screens and keyboard use. Keep analytics separate
from the main booking journey and native email subscriptions as a later feature.
The current website and collection services remain unchanged by this design work.

### November 1 — cleanup capacity and listing uncertainty repairs

Hourly30second retention passes replace the insufficient daily pass. Backlog metrics
and six-hour eligible-backlog/three-hour stale-maintenance monitoring added; history
and latest publications protected. Recent partial batches with only absent listings
remain scope-verification warnings without misleading whole-collector stale/failure
labels. Repeat empty counts visible; old source data not rewritten as verified empty.
Amondo matches exact show/organiser/start; genuine duplicate events get specific
diagnostics without guessed counts. Full525tests plus final19focused tests, types,
lint/source scan and wheel checks passed. Disposable copy preserved all27,108source
revisions/protected counts and cleared46,070duplicate rows. See docs/repairs-2026-11-01.md
for deployment evidence. No frontend changes; proceed to design after live checks.
Deployed18:03:04CET in11.25seconds;95assets match/schema unchanged. Hourly timer
active; live46,070-row backlog cleared, history retained. API200, healthy worker,
eight timers, real evaluator/heartbeat, no failed units or missed/overdue checks.
Scope uncertainty and existing DB size warning remain explicit; no fake recovery
of missing listings. Ready to proceed with overall site/interaction design.

### October 28 — focused collection repairs

Implemented/tested explicit Bilety24 ended-sales and Multikino sold-out classification,
including consistent historical report/API interpretation without rewriting attempts.
Amondo exact prior event fallback is diagnostic only when current start identity is
absent; richer bounded evidence aids investigation without inventing counts/recovery.
Regular refresh gains one bounded retry pass for at most two transient failed
cinema/date scopes; no whole-batch replay or automatic trust of empty responses.
Schedule HTTP status categories and scope-versus-batch alert wording improved.
Kultura Rejs/Kultura hall names were already excluded from film identity; hall tags
and regressions now preserve room metadata explicitly.520tests/types/lint/secret
scan and wheel checks passed. See docs/collection-repairs-2026-10-28.md for evidence
and deployment. Kultura November1 uncertainty remains; no guessed cancellation.
Deployed October28 14:05:55CET in11.76seconds;94assets match, schema unchanged.
API200, worker heartbeat<1s, eight timers active, no failed units/notification
backlog/new missed or overdue checks. Full refresh succeeded13:45before deployment;
stale/partial alerts cleared naturally. Remaining service warnings: Kultura future
scope uncertainty and database-size early warning. Raw historical failures retained.

### October 23 — host/storage/refresh maintenance deployed

Printing snap services disabled persistently; TCP631 externally rejected, no
IPv4/IPv6 listener, Chromium packages retained. Ubuntu updates applied and planned
reboot activated kernel6.8.0-147; all eight timers/API/worker restored. cloud-init
remains Ubuntu-phased10%. Needrestart skips only short-lived cinema oneshots so
updates do not interrupt refresh/backup work; next invocations load new libraries.
Full body retention reduced7→2days with durable seat/source/film/evidence history.
Copy and live cleanup removed146,511 duplicate rows; latest publication/source
revision checks and table-count/integrity/FK validation passed. Planned offline
compaction reduced DB404→238MiB. Older managed backups compressed after checksum
round-trip, newest three raw; local total2.85GiB including fresh rollback copies.
Multikino event-details404 now requests paced schedule verification; other404s
remain errors. Update guard accounts for retry timestamps.480tests, types/lint,
source scan and clean wheel check passed;92live assets match. Update11.95seconds.
Final12:22:50successful observations after reboot, no new missed/overdue jobs,
no service/storage warnings or notification backlog. New238.75MiB offsite snapshot
uploaded/restored/checksummed successfully, repository611MiB. Existing seating
incidents remain; no fabricated resolution. Disposable copy removed.
See docs/maintenance-2026-10-23.md. Continue measuring history growth and observing
next update/refresh; Luna/Amondo/Kinoteka/CinemaCity follow-ups remain, then mobile
frontend/public HTTPS. Current GitHub site unchanged.

### October 23 — vacation operations review and launch priorities

Read-only eight-day investigation; seven-day numeric coverage99.7% (51,446/51,577),
six missed Cinema City historical windows during slow responses/timeouts onOctober20.
All2,275 recorded heartbeats acknowledged;763 evaluator completions, no delivery
backlog. Eight nightly local/offsite backups worked. DB404MiB, local backups3.98GiB,
remote557MiB, disk free26.3GiB. Daily retention works, but recent DB growth16MiB/day
could reach512MiB backup guard in about a week if sustained. Prioritize reduced
publication-body retention/backup compression with preserved seat/source history.
Unattended library updates interrupted refreshes onOctober21/23; later runs
recovered. Coordinate application restarts without disabling security updates.
CUPS snap printing port631 externally reachable; close unnecessary exposure.
PHP runtime absent. Kernel updates require planned reboot. Luna explicitly ended
sales misclassified as identity error; Kinoteka returned invalid available=-1.
October14 Multikino404/Amondo fallback proposals remain unimplemented.
See docs/operations-review-2026-10-23.md. No production changes performed.

Delivery order: focused host/storage/refresh fixes → mobile API frontend → public
same-origin HTTPS/external monitor → acceptance and cutover. Do not require broad
historical analytics to ship. Older phase checklists below contain historical
pilot notes; use this entry and October12 implementation evidence as current state.

### October 14 — focused collection/storage investigation

Read-only review: 48-hour seat coverage99.5%, no missed/overdue jobs, acknowledged
heartbeats and healthy backups. Młociny metadata404s affect individual events;
future control works. These errors currently bypass targeted schedule verification
because they are classified upstream_error, not screening_missing. Amondo Camp
Miasma declined7→3→1 available before disappearing; exact stored event now reports
SOLD_OUT and finished, which cannot date the sellout retrospectively. Twin Peaks
absence remains unexplained. Consider exact verified event-ID reuse for Amondo,
and metadata404-specific verification for Multikino; neither is implemented yet.
Daily retention works; larger14-day catalogue and copied publication bodies grew
DB beyond256MiB warning (266.4MiB after20:45 publication), with~28GiB disk free.
Review body-retention/storage policy without deleting seat history or simply
raising thresholds. See docs/investigation-2026-10-14.md. No deployment/data edits.

### October 12 — API caching and bounded load checks

Movie responses have a 10-second process-local cache: 64 entries/16 MiB total,
4 MiB per entry. Fresh schema/publication/metadata validation on every hit; new
snapshots, expiry and enrichment invalidate reuse. No errors cached; changed
build contexts bypass storage. Original as_of and Age/X-Cinema-Cache show age.
Identical cold requests coalesce; two builds maximum, 16 waiting requests and
10-second admission wait. Excess load gets 503/Retry-After:1. Operational cache
counts available at loopback /health/cache, without query/content leakage.

Shadow DB unchanged; live 40-request concurrency-eight check returned all HTTP200.
Cold shared-page median 2.029s, warm 24/24 HIT median 0.3417s, eight distinct cold
queries queued (slowest 11.5466s). No added missed/overdue jobs; worker heartbeat
fresh. Later 64/64 warm reads succeeded with a real job in flight; no fake writes
or observations. A separate concurrent-writer test proves 20 commits alongside
32 cached reads. API memory peak ~176 MiB under 256 MiB guard. 474 tests, strict
checks, source scan and clean wheel check passed. Guarded deployment 19:02:43 CEST
in 9.53s, 92 matching assets, schema unchanged; no extra provider or cloud calls.

See docs/api-cache-load.md and docs/public-api.md. Next: mobile frontend/API
integration prototype, preserving current site, with explicit freshness, bounded
retry/loading states and the existing filters/booking links. Before public HTTPS
rollout, keep operational routes private and recheck real usage capacity. Current
load evidence is modest-burst validation, not an unlimited-traffic guarantee.

### October 12 — complete movie grouping

Added read-only GET /api/v1/movies: pagination counts movie/version groups and
includes all matching screenings. Ukrainian versions remain separate, sharing
underlying film metadata where identity is established. Verified identities and
consistent provider title/director or year anchors merge presentation variants;
conflicts stay separate. Uncertain entries remain within their venue. Raw titles,
language/tags, booking links and observations remain on screenings. Provider cut
runtimes are not copied into a shared film runtime. Poster cleanup has a precise
suffix boundary so Aqua/Joshua are not mistaken for UA markers.

Subsequent pages require snapshot_id plus grouping_revision. Enrichment membership
changes return 409/restart; expired bodies return 404. Complete groups are never
silently truncated. Source index bounded at 10,000 rows, returned page at 5,000
screenings, group limit 50. No schema migration/provider requests/database writes.
467 tests include a lock-free matching regression; strict types/lint, source scan
and clean wheel check passed. Production
copy: all 2,894 rows represented exactly once across 251 groups (247 standard,
four Ukrainian); test DB unchanged. Digger 255 standard/19 Ukrainian; Avengers
extended variants 44 screenings under one film. See docs/movie-grouping.md and
docs/public-api.md. Deployment uses the guarded updater; no quiet-window override. Live cold reads
exposed the old 25% CPU quota; matching now runs outside read transactions and
the API is budgeted one core (100%) of the existing two-core VPS.
Final guarded deployment 18:33:25 CEST in 9.75s; 91 matching assets, grouped API
2.347s unfiltered / 1.161s selected date, pinned next page verified, worker healthy
and no notification backlog or new service issue. Schema remains 0017.

Next: response caching/load verification before public API exposure and mobile
website integration. Larger grouped reads need measured capacity safeguards;
copy timings are not public-load guarantees. Existing GitHub site unchanged.

### October 12 — durable publication evidence deployed

Schema 0017 persists exact publication/cinema/Warsaw-date verification and new
horizon attempt history. Fingerprint-matched rebases inherit original acceptance
and timestamps; failed/quarantined scopes retain prior proof without claiming a
fresh success. Source import headers survive body expiry. API date scopes expose
last_verified_at, verified_source_snapshot_id, verified_source_kind and
verification_inherited. Empty responses remain unconfirmed; no request fetches
upstream or writes the database.

Published regular evidence was safely backfilled; the mutable old horizon JSON
was not treated as proof. 452 tests, strict types/lint, source secret scan and clean wheel check passed.
Copy verification: 44 publications, 2,941 evidence rows,
zero count mismatches, historical table counts/latest screenings/all 238 incidents
unchanged, integrity/FK passed. Guarded deployment at 16:38:34 CEST took 13.04s.
Live: 90 assets match, readiness/date API 200, date request 0.078s, worker active,
no notification backlog/delivery failures or new service issues. Current date
catalog: 46 verified scopes, 173 stored_unverified future scopes, 103 unverified
empty/absent scopes. Next normal horizon run will produce new future-date proof;
no need to wait 14 days or refetch the entire horizon manually. Retention timer
moved to 00:50 UTC to avoid the 01:15 UTC horizon start.

See docs/publication-verification.md and docs/public-api.md. Next implementation:
complete movie grouping across API pagination, followed by mobile website
integration and public HTTPS. Existing GitHub site remains unchanged.

### October 12 — snapshot retention deployed

Schema 0016 stores content-addressed source revisions and historical film links,
with explicit publication expiry. Seven-day bodies/latest protection; each 200-row
batch atomically preserves history and deletes duplicates. No seat history removed.
Incident URL lookups use retained rows plus durable history; expired API snapshot
requests return 404. Import/run/scope audit records remain. This does not yet migrate
horizon evidence from its private ledger; that is still the next API task.

442 tests, types/lint/secret scan and clean wheel installation passed. Production
copy verification: all 238 incidents/latest API page unchanged, historical table
counts preserved, source revision coverage intact, integrity/FK passed. Deployed
16:21:53 CEST; first live cleanup finished 16:22:48: 35,002 duplicate rows removed
from 42 publications, 3,204 source revisions preserved, 19.85 MiB reusable pages.
Latest 2,894 screenings retained, API 200 and expired snapshot 404; 88 wheel assets
match. File remains about 229.6 MiB; no live VACUUM or extra B2 calls.

Daily monitored timer at 01:15 UTC. Recent verified local backup required, 30-second
budget, pauses between transactions, deferral during refresh/enrichment. Safe
updater includes the new retention unit. See docs/data-retention.md. Next: durable
cinema/date publication verification, then complete API movie grouping. Keep older
Helios capacity-basis audit as a prerequisite for numeric trend analytics.

### October 12 — snapshot retention design

Measured 86 snapshots / 199,920 schedule rows; duplicated schedule rows, indexes
and film links account for about 166 MiB. Proposed seven-day full-snapshot
retention with the latest and in-flight publications protected. Preserve durable
screening revisions for every venue, including screenings without seat checks,
plus film identity, raw seat observations and publication/run audit evidence.
No production pruning is enabled. Incident-history readers depend on old schedule
rows and must be adapted before removing snapshot bodies. Next: durable history
and cinema/date publication evidence, copy-based backfill/retention verification,
then bounded monitored daily pruning. This is a prerequisite for safe API history,
not a replacement for the remaining API work. See docs/data-retention.md.

### October 12 — collection repairs

Fixed Multikino changed-time verification and bounded booking-detail correction
for previously flagged sessions; published Reduta 14:45/17:15 revisions while
retaining old observations. Added one transient schedule-fetch retry and a
failed-scope-only horizon repair; Elektronik October 24 repaired, horizon complete.
Full schedule-health freshness no longer resets on a single-cinema repair.

Helios now validates occupancy against cached physical seat layouts and preserves
provider counters. Physical capacity includes permanently blocked places; the
affected hall has 207 physical places versus 204 offered for sale. Kultura ends routine checks at T−5; only matching
late session-expiry failures with a timely pre-start success are policy-retired.
Earlier failures remain actionable. No sales-closure/sold-out claims are inferred.

Older rollback copies are SHA256-verified gzip archives; nightly backups retain
the newest 3 originals. Archives are counted in the 4 GiB budget, sized for the actual
11 managed-copy retention and 3 rollback originals. Initial archival saved 820 MiB;
local backup totals 1.89 GiB, with offsite restore verification successful.

Initial release deployed and live verified:85matching Python assets, readiness,
integrity/foreign keys, no missed/overdue checks, no notification-delivery failure,
and zero original service warnings. Supplemental Helios-maintenance alerts/retries
and Wisła HTTP503 retries deployed 14:46:12 CEST after the regular refresh completed.
The new Elektronik October 13 protocol failure was repaired with a published
single-date refresh; full-cohort freshness remains intact. Raw failures retained.
Final layout release deployed at 15:33:02 CEST. Verification: 435 tests; lint,
types and source secret scan passed. No failed units or missed/overdue checks;
zero service issues, 99.5% coverage. Local/offsite backups verified; 19 rollback
archives plus 3 originals, local total about 2.04 GiB, remote bucket 186 MiB.
Reduta T−5/T0/T+5 succeeded. Helios geometry audit corrected 19 successful
observations from today's intermediate release with original values retained.
Older Helios history needs a capacity-basis audit before trend analytics.
One earlier Helios maintenance incident remains until its next scheduled check.
See docs/incident-2026-10-12-collection.md for policy, evidence and restoration.
Next: monitor revised sessions and plan publication-snapshot retention (DB now
229 MiB against a 256 MiB warning), then resume 14-day publication evidence/API
integration. Existing GitHub site unchanged.

### October 10 — reliability remediation

Implemented a managed wheel updater that stops timers, waits for all running
oneshot operations (including activating/deactivating states), and postpones
deployment unless there is a quiet seat-check window. It preserves a consistent
database/package rollback pair and requires real alert evaluation before the
next heartbeat. See deploy/update-seat-pilot.py and docs/reliability-update.md.

Notification queues now distinguish waiting messages from failed delivery, record
actual enqueue time, prioritize service/upcoming-screening alerts, and deliver up
to four messages per evaluation. Service issues that clear before their opening
message was delivered do not produce an unexplained recovery notification.

Cinema City keeps one in-flight request across the chain, with a two-second
post-request pause instead of five. Provider block cooldowns remain unchanged.
New indexes and a failure-first incident query reduce health-report reads.
Production-copy verification: all 210 historical incident episodes matched the
previous implementation; health report took 1.56 seconds versus approximately
10 seconds before. Migration retained all six checked historical table counts,
passed quick_check and foreign_key_check; copied database size approximately 181 MiB.

Kinoteka's festival page explicitly directs sales exclusively to the organiser.
Verified external-ticketing entries are excluded by exact venue/event/start
identity. Prior failed snapshots remain; retirement does not claim successful
seat collection or sold-out status. Invalid numeric responses now include safe
reported counts in diagnostics. The API exposes excluded collection as unsupported.

Verification: all 417 tests passed, including exact-exclusion API, coverage,
deployment rollback and slow-notification budget regressions. Clean wheel
installation and strict type checking passed. Deployed October 10 at 20:46:50 CEST
after the existing refresh completed naturally. Worker maintenance was 8 seconds;
the full updater including real evaluator/heartbeat verification took 13.59 seconds.
All 84 installed Python assets match the wheel; schema 0015, quick_check and
foreign_key_check passed. Readiness/catalog/dates/200 screenings returned HTTP200.
Live health report 1.94 seconds, zero service issues, zero queued/failed deliveries,
no overdue unfinished jobs and worker heartbeat below one second. A fresh managed
backup includes the new schema and two source-verified festival exclusions.

Health ATTENTION still includes 15 historical missed checks and three unresolved
upcoming screenings: Elektronik Pompa explicitly unavailable, and two Kinoteka
network failures from earlier. Exact affected Kinoteka revisions now respond
successfully in read-only diagnostics (Primetime 11/37/48; Social Reckoning 44/4/48),
but those diagnostic reads do not fabricate scheduled recovery or fill missed
snapshots. Real scheduled observations will establish incident recovery.

Encrypted offsite backup and restore verified at 20:49:45 CEST: whole-file checksum,
schema, integrity, foreign keys, eight historical table counts and repository
check passed. Cloud footprint 147735792 bytes (~141 MiB), no storage warning.

First post-deployment observations:28scheduled successes, including all eight
Cinema City jobs due20:50CEST; no new missed windows. All seven timers restored,
worker heartbeat0.4seconds. This is an initial live check; larger peak batches
remain to be observed before claiming the capacity issue eliminated.
Next: observe busy Cinema City batches, then resume durable 14-day publication
evidence. The existing GitHub site remains unchanged.

### October 10 — monitoring investigation before more API work

User-reported10minuteHealthchecks failure traced to API deployment interrupting
aType=oneshot alert evaluation at19:28:07CEST. Heartbeats explicitly signalled
stale evaluation19:37:52–19:47:52, not a missing-ping/collector outage.79numeric
seat observations succeeded during that interval. Deployment running-operation
guard must include activating/deactivating states and await real evaluator success.

Also identified15CinemaCity missed windows during22–25job batches; five-second
serial pacing exceeds120second near-start capacity. Health-report read locks9–11s
and one database_busy dispatch deferral merit improvement. Seven notifications
queued behind2messages/15min cap; backlog is not necessarily Telegram failure.
Kinoteka festival event returns0available/0occupied HTTP200, currentlyinvalid_data
without useful diagnostics; classify only after verifying event type.

No operational/code changes during investigation. Prioritize these reliability
tasks before resuming durable14day publication verification. Detailed evidence:
docs/incident-2026-10-10-monitoring.md.

### October 10 — API catalog and screening detail continuation

Added GET/api/v1/cinemas (all23configured venues,20tracking-enabled),
GET/api/v1/dates (1–14Warsaw calendar dates, full snapshot counts, cinema filter,
snapshot pinning and conservative publication verification), and
GET/api/v1/screenings/{snapshot_id:ordinal} (one enriched screening).
Catalog remains available without the DB. No request triggers provider requests
or database writes; no schema change. Date validation handles DST and calendar
overflow; historical row detail survives new publications.

Important remaining gap: horizon scope results are currently kept outside the
main DB. The date API labels rows without exact publication evidence as
stored_unverified rather than claiming verified coverage or an empty repertoire.
Next: durable/inherited cinema-date publication evidence for horizon and rebases,
then complete movie grouping across pagination, mobile UI and public HTTPS.
See docs/public-api.md for contracts and limitations.

Verified403tests, strict backend lint/types, zero source-secret findings and clean
wheel installation. Production-copy read:3922screenings/14dates,23venues;
date catalog0.043seconds. Deployed October10 at19:28:07CEST, schema0014 unchanged,
maintenance5.74seconds, protected rollback backup retained. Initial readiness
probe ran before startup and triggered safe package rollback; retry used a20second
bounded readiness wait and passed. Live date catalog0.111seconds, detail0.013seconds;
four concurrent date reads HTTP200 in1.19–1.29seconds. All83installedPythonassets
match wheel; DBquick_check passed,worker heartbeat1.12seconds,no overduechecks.
API remains loopback-only; current GitHub website unchanged.

### October 10 — stored film metadata and availability API

Implemented additive fields on GET/api/v1/screenings: stored film metadata/posters,
exact provider/event/start screening keys, observation/attempt separation, numeric
and booking-only availability, freshness/next planned windows and temporal/link
states. Added Warsaw-date, multiple-cinema and literal Unicode title/original-title
filters. Snapshot pinning and bounded flat pagination remain; no upstream calls or
DB writes in request handlers. Internal refresh/horizon reads skip public projections
and serialize only legacy schedule fields, preserving collector behavior.

Migration0014 adds an exact-revision lookup index. Verification copy retained all
159800screening rows,76551jobs,61442observations,74560metadata links and456payloads;
quick_check and foreign keys passed. Real-data HTTP reads returned187Kinoteka rows
with159film links and47count observations; tomorrow's200-row page had200film links.
Sample read durations0.09–0.33seconds on the VPS copy, not a load/SLA guarantee.
Full suite388passed, changed-backend strict lint/types, source-secret scan and clean
wheel migration/import smoke passed. Loopback-only API deployed October10 at
19:16:50 CEST, releasefc96b28/schema0014; consistent rollback backup retained.
Maintenance4.51seconds, historical table counts unchanged. Live readiness/data HTTP200;
200-row tomorrow page contains200film links/192count observations,0.80seconds.
Four concurrent50-row reads HTTP200,1.30–1.79seconds under CPU caps. Worker heartbeat
0.05seconds,no overdue jobs; six subsequent observations succeeded. All82installed
Python/migration files match the reviewed wheel. Fresh local backup read through
actual API succeeded; external heartbeat acknowledged HTTP200. No public port exposed.
See docs/public-api.md.

Next website contract work: complete cinema/date/horizon/coverage catalog and
screening detail lookup; keep movie groups complete across flat pages. Then mobile
frontend integration and public HTTPS/repeatable release. Public GitHub site unchanged.

### October 10 — backup recovery and metadata storage reduction

Offsite protection restored after the128MiB application ceiling caused October8-10
failures. New512MiB ceiling,256MiB DB early warning, actual-size upload headroom;
cloud1GiB warning/2GiB stop unchanged. Cloud upload/download, checksum, full DB
integrity/foreign keys and restic repository checks verified on both the original
and compacted database. No historical screenings or seat observations purged.

Migration0013_shared_film_payloads stores canonical immutable JSON once and uses
payload_id links. Production reduced292.4MiB to152.4MiB (~48%);70677links shared
420payloads. A frozen production-copy comparison verified every historical count
and metadata value unchanged. Producer uses the shared format; migration and
VACUUM ran with writers stopped for16.7seconds. Rollback DB/package retained.

Continue monitoring growth. Historical schedule snapshot retention/archive remains
planned, not enabled; compaction fixes duplication, not all future growth. Next
feature milestone remains stored film metadata/availability API, then mobile UI.
See docs/offsite-backups.md and docs/film-enrichment.md for updated structures.


### October 7 — resume: production enrichment is running

Movie metadata storage and the separate hourly worker are deployed on the VPS
(schema0012_film_metadata). First bounded batch and cached runtime-scope correction
both completed:39film groups processed per run,71source pages,3306stored screening
links across publications,24verified TMDB film records. Further title groups are
processed incrementally each hour. Missing/ambiguous metadata remains a coverage
gap rather than a seat-collector outage. Public website and API responses unchanged.

Accepted display fields: posters, original title, director, runtime, genres and
 top-billed actors; descriptions excluded. Next milestone: database-backed film
metadata and seating/booking availability API, then mobile-friendly frontend.
See docs/film-enrichment.md for monitoring and production structure.


### October7 — broad TMDB metadata fallback and edition-aware review

Prior15-group coverage reflected cinema-page enrichment limited to Muranów and
Iluzjon, not all films we could identify. --film-details now additionally resolves
TMDB identity for film groups even when a cinema poster already exists. Unique
exact translated/original title matches only, with known-year constraints; no
automatic newest-result choice. Fetch movie details plus credits once per TMDB ID
with7-day cache. Cinema metadata wins; mixed-source fields retain individual source
URLs. Failed/ambiguous identities remain visible with a reason and warnings file.

Known terminal edition labels 'wersja rozszerzona / Infinity Vision' and language/
prelecture annotations normalize to the underlying film for metadata grouping;
all raw labels and booking links stay attached to screenings. Avengers extended
variants now share Avengers: Endgame, TMDB299534, original release2019, Russo
directors, cast and plot. TMDB runtime explicitly describes the base film and must
not replace an extended-cut screening's duration. TMDB release year is separate
from production year and is not a Polish release or re-release date.

Current upcoming-only review:43/51 groups enriched,393 screenings. Eight groups
without metadata: Resident Evil, SB19 concert, Rolling Loud, Odyseja, Marsupilami,
Tony, Lalka (ale to horror), Zaproszenie. Nine identity warnings include a partial
Lalka cinema metadata entry without a unique TMDB fallback. Next improve those
using official cinema movie details/year/director rather than fuzzy/newest guesses.
18 focused tests pass; local review only, no production DB/worker/API change.
Final suite354 passed; Ruff and existing server typing checks passed. Review HTML
verified Avengers director credits and extended-cut/runtime notice. Source scanner
checked160 files with zero findings.

### October7 — film detail enrichment implemented for local review

Independent review CLI now supports --film-details for Muranów/Iluzjon. Discover
explicit Muranów film links from its repertoire; use Iluzjon's existing film-info
links, canonicalized without screening query parameters. Serial read-only HTTPS
fetches, approved hosts/routes and bounded redirects/body size; one-second gap.
Cache repertoire discovery1h and film pages7days, once per canonical film page.
Failed requests are not cached as successes or repeated for every screening in
the same run. Safe warnings in film-detail-warnings.json; no credentials stored.

Extract original/display titles, production year (not Polish release date),
director, runtime, optional cast, explicit poster and attributed plot excerpt.
Choose dedicated poster fields/filenames rather than gallery stills or banners.
Source heading must match the screening; explicit supplied-year conflicts reject
enrichment. Programme-labelled Róża can group as Róża (2026), retaining full raw
programme titles on booking links. Title/year grouping remains provisional; stable
film IDs and cross-source identity conflict handling are subsequent DB work.

TMDB fallback searches both translated and original titles, retaining exact-title
and known-year constraints. A no-result year search can expose unfiltered candidates
for human review but never auto-accept a conflicting year. Cinema-page metadata
and all source links now appear in the review gallery. Plot snippets are short
source excerpts (up to24 words), not AI-generated summaries; full text stays on
the linked cinema page. Expandable richer plot summaries are later work.

Fresh read-only VPS export, upcoming October7 only:53 film groups,431 screenings,
16 cinema/title metadata identities shared into15 film groups,0 fetch/identity
warnings. Love Lies Bleeding (2024) and Orlando (1992) posters obtained directly;
Róża preview shares the ordinary film poster. Totoro, Szopy w natarciu and Angel's
Egg match translated titles despite romanized originals. One unresolved poster:
Podglądacz/Peeping Tom source year1957 versus TMDB1960; candidates visible, no
automatic override.13 focused tests passed, Ruff and secret scan passed.
Final full suite349 passed; existing server typing checks passed. Generated HTML
verified53 cards, requested film metadata/source links present, one missing poster.

Review-only rollout; no production enrichment worker, film DB migration or API
fields deployed. Public site, live schedule collection and seat jobs unchanged.
Next: visually verify review, then persist film/source identities and enrichment
in a separate background job, expose metadata through the API, and surface true
identity conflicts for review. Keep enrichment outside seat deadlines/DB writes.

October7 owner clarification: current alert/terminal summary counts only
unresolved upcoming screenings, excluding recovered/cutoff/rescheduled incidents
and pending schedule verification. Remove the one-hour recent-failure grace and
historical/missed counts from this compact summary. Detailed health/status keeps
all historical evidence and missed-window reporting. A passed screening is not
declared recovered; its failure simply no longer counts as a current upcoming
screening issue. Service problems remain separately counted.
Releaseec4d0a7 applied atomically to the summary module while the full refresh
continued; all other packaged Python modules verified identical.22 focused tests,
strict lint and typing passed. Live13:11 CEST summary still showed nine unresolved
upcoming screenings, genuinely future events rather than the removed recent
past-screening grace. Worker heartbeat0.085s. No historical observations changed.

October 7 reliability implementation: Multikino stays one request in flight
across all five venues, with a two-second post-request gap instead of five;
other providers keep five seconds. Rate-limit/block cooldowns remain unchanged.
Regression exercises a 27-job simultaneous burst within the 120-second start
window with one-second responses and conservative dispatch overhead. Slow
provider responses can still exhaust capacity; review actual next busy burst.

Amondo root cause verified: repertoire booking links now use /repertoire/?...
while the legacy parser only recognized /repertoire?.... Server-only parser
accepts both, matches day and month, and retains explicitly sold-out screenings
without inventing booking links or counts. October7 19:30 Nie chcemy innej ziemi
is explicitly sold out on the cinema page. Missing booking API entries get an
extra bounded cinema-page verification of exact title/date/time; confirmed
sold-out evidence is distinct from unexplained listing absence.

All seat providers now persist safe transport category and exception-class chain;
exception messages, request tokens and raw auth URLs are excluded. Screening
failure/recovery alerts include the identity-validated booking URL from stored
schedule data, stripping unrelated query parameters. Historical failures are
retained; new diagnostics cannot retroactively establish old transport causes.
Deployment verification and test results follow below.

VPS release59c0691 deployed October7 around13:00 CEST with a verified consistent
rollback backup and all timers resumed. Full suite341 passed; Ruff, strict server
lint, mypy44 modules and secret scan156 files passed. Live Amondo parser returned
today's three screenings (two bookable, one explicitly sold out); exact missing
event fallback confirmed sold-out text without numeric counts. Kinoteka alert
rendering verified a clickable stored booking link. Eighteen Multikino attempts
in the latest five-minute deployment check succeeded. This does not yet establish
next peak-burst coverage. Worker fresh, external heartbeat acknowledged; Telegram
evaluator delivered normal opening and recovery messages successfully. Its queue
still drains at the existing bounded batch rate. Started a full46-scope refresh;
completion and clearing its stale/partial warnings remain to be observed. No
historical misses erased. Public GitHub Pages site unchanged; commits local only.

### October 7 — planned film details and synopsis enrichment

Follow explicit film-detail links supplied by cinema repertoires. Start with
Muranów and Iluzjon: extract original title, production year, director, runtime,
clearly associated poster and a short plot description. Store source URL and
retrieval time. Prefer verified cinema metadata, with verified TMDB fallback.
Use year/director and optionally cast to corroborate identity; descriptions are
supporting evidence, not an automatic identity key. Never choose a film solely
because it is the newest title match.

Keep film identity/poster/synopsis separate from screening-specific event labels,
language, time and booking link. A programme-labelled Róża preview should share
the ordinary Róża film's poster when identity is corroborated. Cache film-detail
pages once per film, outside the seat-worker deadline path. Strip event publicity
and reviews from plot text; show a short preview with attribution/source link.
No AI-generated summaries initially. This is planned, not implemented/deployed.

### October 7 — operational investigation (approximately 12:45–12:50 CEST)

Worker heartbeat fresh; external heartbeat acknowledged HTTP200 and evaluator
successful. Four current incidents: Kinoteka Lalka at13:30 and18:30 today,
Odyseja tomorrow12:30 (network errors, including bounded retry), and Amondo
Nie chcemy innej ziemi today19:30 (exact listing absent). Latest regular refresh
retained Amondo's prior known screening after an unconfirmed empty response;
this makes the refresh partial and drives the stale healthy-refresh warning.
Empty Ujazdowski scopes without prior rows are informational. These two refresh
warnings are related, not proof that all cinema fetching stopped.

Single read-only Kinoteka occupancy request returned HTTP200 in0.26s; other
recent Kinoteka failures recovered automatically. Stored network errors currently
lack exception-class detail, so DNS/TLS/connect/reset root cause is unproven.
Follow-up: preserve bounded safe transport classification in diagnostics.

All20 missed windows in the rolling report are Multikino screenings starting
today10:00: seven T-5, six T0 and seven T+5 checks. Investigate chain queue burst
capacity separately from provider network failures; do not erase missing snapshots
or declare them recovered merely because a later window succeeds. No runtime
configuration or collector code changed during this investigation.

October 7 poster review adjustment authorized by owner: unique exact translated
or original-title TMDB match now accepted without year; multiple exact matches
still require review. Existing unique candidates are promoted without new lookup.
Specific repertoire aliases: Helios Veriti UA -> Verity. Coraz większy mrok (2026),
Resident Evil: Oselia Zla UA -> Resident Evil (no guessed year); Amondo Człowiek
słoń -> The Elephant Man (1980), Do utraty tchu -> Breathless (1960). Known years
stay separate; no universal newest-result rule. CLI --today-upcoming filters in
Europe/Warsaw, shows generation timestamp and each included booking link/time.
Fresh read-only VPS export used: 57 film groups, 485 future screenings October 7,
three missing groups (Love Lies Bleeding, Róża program-labelled preview, Orlando).
Six focused poster tests and Ruff passed. Local review only; no VPS/public-site
deployment. Stable provider-film identities and runtime/director corroboration
remain follow-up work; exact titles without years are owner-approved heuristics.

Poster candidate review October 6: missing film groups now show up to five TMDB
candidate images, title/original title, release year, brief description and TMDB
ID/link. Exact-title candidates first, newest first within each category; no
automatic first/newest selection. Group remains missing until verified. Candidate
metadata is cached; old missing cache entries are refreshed once to populate it.
Existing TMDB key used only in subprocess environment; no key printed or committed.
Focused poster tests and Ruff passed; review regeneration result follows.
Regenerated local gallery: 13 missing groups, 12 with candidate images. One group
returned no candidate poster. Public site and VPS remain unchanged.

October 6 alert overview: every sent failure/recovery notification now appends a
timestamped current-issue summary, also shown at the top of health/status. Counts
come from evaluated incidents, not Telegram message history. Recovered, expected
cutoff and schedule-changed incidents are excluded. Upcoming screenings or
failures within the last hour are active/recent; older past-screening failures
are explicitly historical unresolved records. Historical missed checks are a
separate rolling-window count. Pending schedule verification is shown separately.
At most three detail entries per category plus remaining count; full terminal
report retains all evidence. Telegram UTF-16 length budget reserves footer space.
No extra periodic messages or upstream requests. 35 focused tests, Ruff, mypy and
secret scan passed; deployment evidence follows after verification.
Deployed release 02338b6 October 6 at 20:57 Warsaw, no schema migration. Production
terminal summary verified: one active/future Wisła Niebo nad Normandią redirect
incident, zero service issues, 18 historical unresolved screenings and one missed
check in the rolling window. Worker resumed with fresh heartbeat. Notification
footer delivery is verified by mocked send tests; no synthetic production alert
was sent. Existing incidents are unchanged and no alerts are replayed merely
because formatting changed. Public website unchanged.

Poster grouping follow-up October 6: the development builder and local review
now choose one poster per cleaned title/production-year group, sharing provider
images across participating cinemas before any TMDB fallback. Conflicting supplied
years stay separate; same-title groups without years remain provisional and need
visual verification. Full substantive subtitles are retained. Review filter is
group-level; expandable alternatives list preserves venue/image provenance.
Regenerated from the same 930-row saved source: 99 groups, 86 with provider images,
13 missing. Five focused poster tests and Ruff passed. No public-site or VPS change.

October 6 reliability fixes validated locally: 329 tests passed; Ruff full/strict
server checks, mypy and source scan passed. Unknown empty scopes without prior
rows no longer make otherwise accepted refreshes fail; their per-scope outcome
remains empty_unconfirmed, never confirmed-empty. All-unknown runs still fail,
and empty responses replacing known rows still warn. Health also recognizes old
partial runs whose only uncertain scopes had no history, without rewriting them.
Deployment/production evidence follows after release verification.
Deployed release a8b023d to VPS October 6 about 18:59 Warsaw, no schema migration.
Worker drained and resumed; refresh/alerts/heartbeat timers restored. Both
schedule_refresh_stale and latest_refresh_failed_or_partial recovery messages
were delivered successfully. Live saved diagnostics: Kultura Lalka (Rejs)
48 available/12 unavailable/60 capacity; Wisła Lalka 443 available/499 capacity
(worker claimed the diagnostic before the separate probe command). Worker
heartbeat 0.072s, evaluator success, external heartbeat HTTP200, no pending
notification deliveries after deployment. Existing historical incidents/misses
remain attention; no recovery or replacement fabricated for old missing snapshots.
The exact previously failed Wisła future link also worked in a read-only fresh
probe before deployment; scheduled recovery still requires a persisted later
observation for that same screening. Next near-term refresh is 20:10 Warsaw plus
jitter; watch its scope outcomes and busy evening deadline coverage. Capacity
has not increased, so deadline ordering reduces starvation without promising zero
misses. No GitHub push or public-site change.

2026-10-06 18:37 Warsaw read-only production review, rolling 20 hours: 5,493/5,499
finished numeric-seat windows successful (99.9%), 42 booking-only observations,
one missed City Janki T+5 window, zero overdue unfinished. All five Multikinos
had 100% finished-window success in this interval. Worker/evaluator/heartbeat
journals showed no process failures or database-busy retries. Daily horizon
completed 276/276 responses at 06:45; 192 accepted scopes, 84 empty/unconfirmed.
Latest browsing snapshot has 2,724 rows. Three near-term refreshes each accepted
45/46 scopes; Ujazdowski October 7 empty with no previous rows alone keeps them
partial and triggers stale-complete warning. No evidence of whole-refresh outage.
New unresolved seat incidents: Wisła Niebo nad Normandią Oct7 11:00 T-24h redirect
limit; Kultura Vivaldi i ja Oct6 13:30 T+5 SessionExpired (not proven cutoff).
Recovered: City Promenada HTTP500 via same-window retry; Elektronik network error
via retry; Kultura Lalka 158 published versus 160 controls at T0, succeeded T+5.
Elektronik Renoir T0/+5 explicit unavailability classified expected cutoff.
City Janki Psi patrol T+5 missed during 18 executed City checks in the two-minute
window; T-5, T0 and T+10 succeeded, so no whole-screening data loss. Queue margin
remains a capacity follow-up. Twelve Telegram deliveries (six open/six cleared)
all succeeded in evaluator logs; external Healthchecks message history was not
queried. Backups/restore verification healthy. Review only, no runtime changes.

Poster correctness slice (2026-10-05, local development branch): cinema-first
selection preserves each provider image; TMDB fallback requires a unique exact
title plus supplied production year, otherwise a placeholder. Old title-only
cache results are ignored and new decisions expire after seven days. A standalone
visual review is available; see POSTER_REVIEW.md. Read-only VPS snapshot export
produced 306 cinema/title/image cards (273 provider images, 33 placeholders) from
930 screenings. This is source-selection evidence, not visual verification of
every image. Public site and VPS services remain unchanged. Next: owner visual
review, then stable film identity/metadata and cached database enrichment before
the availability API. No automated runtime/director matching is implemented yet.
Validation: 321 offline tests passed; Ruff, server mypy (42 files) and source
secret scan passed. No GitHub push, public-site publication or VPS deployment.
Review follow-up: missing-poster checkbox combines with search. TMDB key is absent
from this review process; environment-based configuration is implemented, but no
TMDB vault provisioning is established by the local configuration or roadmap.

October 5 14-day horizon design/implementation: retain frequent all-23 today/tomorrow
refresh unchanged. New daily horizon service checks offsets +2 through +13 (276
cinema/date scopes), sequential 45s pacing (~3.44h spacing alone), CPU 25%, memory
384MiB, low CPU/I/O priority, 4h45m timeout. Nightly timer 01:15 UTC follows the
00:10 near-term refresh. Slow network collection writes only to disposable isolated
staging SQLite, not the live DB and not the main refresh lock. At completion acquire
shared refresh flock briefly, re-read latest live snapshot, apply accepted future
scopes, validate count drops against current data and retain empty/error scopes.
Never overwrite current today/tomorrow, including midnight rollover. Publication
bounds current browsing rows to yesterday through today+13; historical snapshots
and seat jobs/observations remain intact. A new explicit staging DB is migrated;
the live DB schema is unchanged. Payload validation/serialization prepared before
live write transactions; one rolled-back busy publication retry reuses the same
payload without additional provider requests. Future rows retain real fetch time.
Horizon progress/last-success/unknown-empty/retained-issue evidence stored in private
atomic horizon-status.json, reported separately in health/Telegram; horizon cannot
clear near-term refresh failures. Retry start doesn't claim recovery. Empty future
responses with no prior rows remain unconfirmed, not proven no screenings; horizon
completion means finished collection/publication, not universal provider coverage.
Deployed 8755be8; full suite 316 passed, then 23 focused health/horizon tests passed
including added retry-status integration. Ruff, strict server lint and mypy pass;
source scan found no secrets. Real VPS staging smoke: Kinoteka Oct 7 (20 rows)
and Oct 18 (9 rows) accepted and merged into live snapshot e29dd46c2189. Isolated
live-DB copy benchmark with 12,000 synthetic future rows plus retained rows:
12,901 published rows, 869ms total, 359.8ms write transaction, 134.9MiB process
peak memory. Synthetic rows never entered the live DB. Live smoke publication
finished below the 250ms slow-write logging threshold. Schema/journal unchanged.
Timer enabled; first full 276-scope backfill started Oct 5 22:06:56 Warsaw and is
still running (2/276 responses accepted at immediate verification). Horizon memory
~71MiB then, worker heartbeat <1s, evaluator success, external heartbeat acknowledged,
zero overdue unfinished seat jobs. No full-pass result or universal provider coverage
claimed yet. A late bootstrap crossing midnight can omit the new trailing date until
the next daily pass; the 03:15 Warsaw timer then fetches the current day's full horizon.
Monitor first full-pass duration, accepted/unknown/quarantined scopes and publication
lock metrics before declaring page-cutover readiness. Poster enrichment next.


October 5 full near-term schedule coverage: separate explicit SCHEDULE_CINEMAS
from seat PROVIDERS. Routine refresh now covers all 23 configured venues for today
and tomorrow, including schedule-only Muranów, Iluzjon and Ujazdowski. These three
remain excluded from seat planning and dispatch. Existing validation, quarantined
count drops, retained previous schedules, alert reporting and shared refresh lock
apply unchanged. Live VPS adapter smoke for Oct 6: Muranów 11, Iluzjon 4,
Ujazdowski 1; validated absolute booking/detail links. Full run grows from 40 to
46 scopes (~33.75min spacing, plus requests); retain 40min service timeout and
scope-based stuck warning (~36.5min). Monitor duration before widening horizon;
do not put 14 days into this frequent run. Deployed f37d43e; 305 tests passed,
ruff/strict server lint, mypy (41 files) and secret scan (142 files) pass. Tomorrow
seed completed 3/3 and published snapshot 680e1b0a55fa; real repository/API response
construction reads 11/4/1 screenings for the three venues with validated HTTPS
links. Zero seat jobs for these schedule-only venues; zero overdue unfinished seat
jobs at verification. Worker and refresh/alert/heartbeat timers active. Next routine
46-scope run starts Oct 6 around 02:11 Warsaw; full-run duration/coverage still needs
observation. This seed is only three scopes, not proof all 46 refreshed successfully.
Next gap: separately paced 14-day horizon ingestion, then cached poster enrichment,
then database-backed availability API. Public legacy website unchanged.


October 5 website/API data design: [WEBSITE_DATA_SPEC.md](WEBSITE_DATA_SPEC.md)
reviews the actual public page and source, maps every existing displayed field and
control to storage/API support, and defines new availability states. Preserve movie
posters/runtime, language/tags, dates, all-dates title search, multi-cinema selection,
booking links and external email-alert form. Public seat data separates latest valid
provider evidence, last numeric counts, latest completed attempt and scheduled
coverage; null never means zero, unavailable never means purchased, started never
means sales closed. Before page cutover, address 23-venue versus 20 pilot coverage,
14-day versus two-day horizon, missing server TMDB enrichment and Warsaw timestamp
formatting. Next: implement read-only availability projection/identity bridge;
public website and production collection unchanged by this documentation task.


October 5 full Multikino rollout: enable Targówek (0024), Wola Park (0025),
Reduta (0052), alongside Młociny and Złote Tarasy. All share one dispatch group,
one check in flight and 5s completion-to-next-claim spacing, shared cooldowns,
existing bounded retries and unchanged observation offsets. Protect T-5 first,
Multikino final T+5 second, other post-start checks third and historical snapshots
fourth; earliest deadline within each tier. No extra simultaneous provider calls.
Full refresh now 40 scopes (~29.25min spacing alone); increase timeout to 40min
rather than interrupt healthy refreshes near 30min. Dynamic stuck threshold remains
scope-based (~32min). Queue saturation can still cause misses; inspect actual burst
metrics before changing pacing. Deployed a0a4c39; full suite 299 passed, then
20 focused tests passed after extending guest-auth success coverage to all five
venue IDs. Ruff, strict server lint, mypy and secret scan pass. Tomorrow-only seed
completed 3/3: Targówek 49, Wola Park 28, Reduta 23 screenings. Scheduled pending
jobs at verification: 490 / 282 / 230 respectively. Worker handled three diagnostics
through the normal shared queue and saved success: Zapomniana wyspa Oct 6 10:00
Targówek 67/2/69; Lalka Oct 6 10:00 Wola Park 171/4/175; Odyseja Oct 6 09:55
Reduta 126/26/152 (available/unavailable/capacity). Zero overdue unfinished jobs;
worker and refresh/alert/heartbeat timers active. Existing historical incidents
remain visible. Next review scheduled burst coverage across all five venues;
live diagnostics do not establish sustained coverage. Current GitHub Pages site
unchanged; deployment is the isolated VPS pilot.


October 5 Multikino expansion: Młociny reviewed with 1,568 successful scheduled
observations and zero missed windows. Enable Złote Tarasy (0013) only as next
venue; strict allowlist now 0040/0013, requested venue/start metadata validated.
Same guest-session read-only API, no orders/holds, shared one-request Multikino
dispatch group, 5s pacing, unchanged historical and T-5/T0/T+5 offsets, alerts
and backups. Other three Multikinos still disabled. Full refresh grows from 32 to
34 scopes (~25.5min at 45s pacing), within 30min systemd timeout.
Deployed f1984c6. Today/tomorrow seed completed 2/2 scopes; tomorrow has 28
screenings and 280 future scheduled windows. One durable diagnostic saved:
Resident Evil Oct 6 10:00 Warsaw, 151 available / 4 unavailable / 155 capacity.
Full suite: 298 tests passed; subsequent dynamic-threshold change passed three
focused tests, strict server lint and mypy. Worker and refresh/alert/heartbeat
timers active. Health still ATTENTION for existing incidents and historical
misses; evaluator successful and external heartbeat acknowledged. No production
Zlote scheduled window has finished yet; observe tomorrow before wider rollout.
VPS smoke: tomorrow 28 screenings; Resident Evil Oct 6 10:00 Warsaw, event85529,
151 available / 4 unavailable / 155 capacity. Direct smoke helper initially used
naive timestamp as UTC; corrected to existing production Warsaw normalization
before validation. Production normalization unchanged. Refresh stuck threshold
now respects max(25min, planned scopes*45s+2min), avoiding false warnings with
34 scopes; systemd 30min limit unchanged. No wider Multikino rollout yet.

October 5 evening empty-repertoire semantics: a successful adapter response with
zero rows is day_elapsed_retained only for today's Warsaw date, with nonempty
previous schedule and zero previously upcoming starts. Preserve all previous rows
and scraped timestamps (late seat checks still need them). Count elapsed scopes
as completed run work, separately from accepted schedule updates; never use them
to reconcile removals. Unknown/first-fetch empty, future/past date empty, any
previously upcoming screening, errors and quarantined drops retain warnings.
An elapsed day does not prove the provider is healthy, sales closed or every newly
added screening known. Tests cover date boundary, upcoming and absent history.
Deployed 9a305a9; 297 tests, types, strict server lint and secret scan pass. VPS-copy
replay of empty Elektronik/Wisła responses reports complete with two elapsed scopes
and no accepted updates/snapshot replacement. Production historical partial run is
not rewritten; next scheduled successful refresh clears its incident normally.

October 5 Cinema City queue investigation: historical missed windows cluster in
same-time bursts, chiefly T+5/+10, plus one interrupted request during database
crash. Successful request median 455ms / p95 1590ms / max 18.9s; serial pacing
and dispatch overhead mean ~6–7s per completed job. Oct 5 14:30 had 18 T0/+10
jobs in a two-minute window, one T0 never attempted. Missing attempts do not
prove provider errors. Exact attribution for older unattempted jobs is unavailable.
Updated October 6: all near-start -5 through +10 checks share the first tier,
ordered by deadline; -5/-2 win equal-deadline ties. Historical checks follow. This
can defer historical work under sustained load; no throughput guarantee. Keep
one City request in flight and 5s spacing; no extra requests or widened windows.
Structured observation logs now split queue delay, request duration, save duration
and deadline budget at start. Existing missed history remains unchanged. Next:
observe burst metrics after planner fixes; evaluate bounded load spreading only
if remaining misses justify it, then handle empty evening repertoire semantics.
Deployed 8178fcb; 292 tests, types, strict server lint and secret scan pass.
Worker heartbeat 3.6s, evaluator successful, external ping acknowledged, zero
overdue unfinished jobs. One historical miss remains in 24h report. No new due
observation during immediate verification; queue metrics will arrive on normal
scheduled requests. Post-deployment burst coverage is not yet established.

October 5 cutoff evidence review / sales classification:
| Provider | Latest routine observation | Evidence and qualification |
| --- | --- | --- |
| Luna | T-5 | 35 inactive responses at T0 and 35 at T+5; 33 successful pre-start booking observations. Remove future unattempted T0/+5 jobs. |
| Elektronik | T+5 retained | 11 inactive responses at each T0/+5 but four festival events still open at +5. Two events inactive already at T-15/-5; no universal cutoff. |
| Wisła | T-2 | 71 successful T-2 counts; early unavailability remains visible. |
| Atlantic | T-5 | 61 successful final counts; one event unavailable from T-60, not an expected start-time cutoff. |
| Amondo | T-2 | 14 successful final counts; three earlier experiment events absent at T0/+5. |
| Kultura | T+5 | 26 successful final counts, one session-expired response; insufficient closure evidence. |
| Cinema City | T+10 | 1,740 successful post-start counts across configured venues. |
| Kinoteka | T+40 | 230 successful late counts. |
| Helios | T+5 | 107 successful final counts, one upstream error. |
| Multikino Młociny | T+5 | 149 successful final counts. |

Counts are observations, not independent screenings or guarantees of exact closing
minute. Other historical offsets retained. Recognise Bilety24 inactive-sales and
Atlantic online-sales-disabled messages. Interpret historical HTTP-200 validation
failures from saved explicit text without changing stored outcomes/diagnostics.
Reports expose original attempt outcome counts separately. Expected-cutoff alert
resolution requires same-event successful T-5/T-2 count OR booking-only observation
before start, plus explicit post-start sales unavailability; mixed technical or
pre-start failures remain open. No sold-out claim or fictitious recovery. Luna
post-start checks with no pre-start proof remain unresolved historical observations.
Deployed 874279e; 291 tests, types, strict lint and secret scan pass. Worker active,
zero pending Luna post-start jobs. Live report identifies 29 Luna and 9 Elektronik
episodes as expected cutoff (raw history retained). Health still flags unrelated
incidents/misses and latest evening partial refresh: empty_unconfirmed Elektronik
and Wisła same-day scope. Do not claim fully healthy or suppress those failures.

October 5 prevention step 4: independent cinema-pilot-heartbeat timer every 5min
reads evaluator-history.sqlite3, separate from collector DB and alert_state locks.
Alerts record started/success/failed locally (30-day retention). Heartbeat reports
normal success only after a completed successful evaluation within 25min; missing,
failed or stale evaluation sends Healthchecks /fail. HTTP-200 acknowledgement of
that failure signal is recorded as evaluator_failed, not a network outage. Healthy
evaluation later restores normal pings. Local health exposes evaluator completion
and state separately. Existing check URL reused; no additional account required.
Heartbeat does not directly verify every cinema or replace worker/refresh alerts.
Deployed c76dba9; independent timer enabled, systemd units verified, evaluator
bootstrapped by successful evaluation before initial independent ping. 289 tests,
types, strict server lint and secret scan pass. Failure/recovery signalling tested
with mocked Healthchecks responses; no deliberate production outage injected.

October 5 prevention step 3: planner batches stable job upserts using executemany
instead of thousands of SQLAlchemy calls inside its write transaction. Same
IDs, offsets, conflict/reschedule handling and observation history. Isolated VPS
copy with 8,402 upserts: indexed baseline 2.218s / batched 0.584s (74% shorter).
Worker completion exceptions are contained per dispatch group; interrupted leases
remain visible in durable records. Save retries SQLITE_BUSY once after 250ms using
the same response/claim token, without re-fetching; transaction context rolls back
failed mutations. Exhausted saves remain failures, never successful observations.
Periodic planner/claim/verification SQLITE_BUSY defers dispatch until the next
loop; other database error types are not silently treated as contention. Startup
failures still use systemd recovery. Heartbeat/evaluator separation and inactive
sales classification remain subsequent work, not included in this deployment.
Deployed 1429ce2 with unchanged schema 0011. First live planner transaction 1.215s
(previous indexed live measurement 4.634s); heartbeat 0.5s and zero overdue jobs.
Full suite 285 passed, then two additional bounded-retry cases passed in focused
suite (25 tests); types, strict server lint and secret scan pass. Live timings
are single measurements, not an outage-free guarantee; continue observation.

October 5 prevention step 2: live timing identifies seat_pilot.plan holding the
write transaction for 12–14 seconds. Reschedule/identity-conflict updates search
all pending jobs with the existing due index. Schema 0011_planner_index adds a
partial pending-job index on provider_cinema, cinema_event, starts_at_ms, bounding
these lookups to the event. No booking policy, observation history or journal-mode
change. Isolated VPS-copy benchmark: 6.088s before / 2.524s after (58.5% shorter);
copy runs exclude live contention and are not a production guarantee. SQLite
online backups remain compatible; take a validated pre-migration backup. Next
still includes worker failure isolation and targeted transaction reductions;
WAL is not claimed to solve contention between writers.
Deployed aa2adf8 / schema 0011 after validated backup
backup-pre-0011-aa2adf8.sqlite3. 283 tests, types, strict server lint and secret
scan pass. Post-migration online backup integrity_check OK with schema 0011.
First live planner transaction: 4.63s versus prior repeated 12–14s; worker active,
heartbeat 0.1s, zero overdue unfinished jobs. Residual multi-second planning must
still be reduced; no claim that all lock failures are eliminated.

October 5 reliability investigation / prevention step 1:
- Three worker exits (Oct 3 14:55, Oct 4 11:40, Oct 5 09:45 Warsaw) and an
  interrupted Oct 4 morning refresh explicitly report SQLite database lock failures.
  Five alert evaluator OperationalErrors coincide with four 30–45 minute heartbeat
  gaps. Heartbeat is currently sent after evaluation; every attempted ping succeeded.
- Instrument transaction acquisition waits (>=100ms), exhausted acquisition, and
  transaction duration (>=250ms or failure), including commit wait. Structured
  journal events contain PID, application caller, read/write mode and durations;
  no SQL, parameters, file paths or exception messages. Connection-setup retries
  retain their existing diagnostic. Short transactions do not emit timing events.
- Release health-report read transaction before decoding notification evidence.
  This is a limited reduction, not a claim that all report queries are fast.
- Next: use live timings to identify long readers/writers; shorten transactions,
  evaluate WAL/write coordination with backup compatibility; isolate failed worker
  tasks and retry idempotent saves; separate monitoring health signals; recognise
  inactive-sales messages; investigate Cinema City queue misses. These later
  prevention steps are not implemented by the instrumentation change.
- Do not remove failed observations or label inactive sales as sold out. Weekend
  Elektronik pages were inactive even at T-15/T-5 for two events, so do not infer
  one universal cutoff. Keep legacy public-site collection unchanged.
- Deployed d68b5ca to VPS; 282 tests, types, lint and secret scan pass. Live health
  emitted a measured 848.6ms read transaction owned by pilot_health.report.
  Worker active, heartbeat 12.1s, no overdue unfinished jobs; this measurement
  identifies report duration, not proof it held the lock during prior crashes.

October 1 schedule-change handling (schema 0010_schedule_changes): published accepted
cinema/date scopes reconcile pending seat jobs against exact booking identity/start.
Removed jobs are superseded; existing observations remain. Audit records reference
confirming fetch run/time. Empty, failed, quarantined or invalid-identity scopes do
not cancel jobs. Replacement bookings are new identities, not merged histories.
Cinema City PRESENTATION_NOT_FOUND is screening_missing with bounded provider code
and booking URL diagnostics, not a misleading HTTP-200 upstream error.
Durable deduplicated cinema/date verification requests run off-thread with the regular
refresh flock, provider cooldown and global 15-minute minimum targeted spacing.
Only missing-booking incidents get up to 15 minutes verification grace; accepted
refresh still listing the booking, failed verification, or grace expiry remains
alertable. Confirmed removal resolves as schedule_changed without fictitious seat
recovery. Other providers continue while verification reserves Cinema City dispatch capacity.
Live schema migration backed up and verified. Original Mokotów booking 1721575
confirmed absent by accepted targeted refresh; 11 pending jobs superseded, failed
attempt retained, replacement 1731203 planned independently. Deployed 525f20e; original alert resolved as schedule_changed, zero old pending
checks and 12 replacement scheduled checks verified. Worker heartbeat healthy,
no overdue jobs, SQLite quick_check OK. 245 tests, lint, types and source secret
scan pass. Backup: backup-pre-schedule-changes-20261001.sqlite3.


October 1 cutoff policy update: routine T0/T+5 removed for Wisła, Atlantic and
Amondo. Historical checks unchanged. Final offsets: Wisła/Amondo T-5 and T-2;
Atlantic T-5 (T-2 not yet validated); Cinema City and Kinoteka unchanged.
Unattempted pending removed windows become superseded; attempted history retained.
Expected post-start availability notices are retired only for the established
provider/outcome combination with successful T-5/T-2 observations of the SAME
screening before showtime. No network, HTTP, validation or pre-start failure is
silenced. Resolution is labelled expected_cutoff, never a fictitious seat recovery.
Health retains these observations and last pre-start counts without open warnings.
Historical technical failures and missed jobs can still produce ATTENTION.
Deployed as 7ad27b3; worker active. Verified zero pending removed T0/T+5 windows;
17 evidenced cutoff alert records resolved. Health displays EXPECTED CUTOFF with
last pre-start counts. Other historical technical failures/misses remain visible.


October 1 18:53 incident review: Novekino showtime unavailability repeats;
Amondo Do utraty tchu returned 20/0/20 at T-2, then listing_absent at T0/T+5.
This establishes disappearance from repertoire, not direct sales closure.
Both Cinema City HTTP 500 incidents recovered (Odyseja via same-window retry;
Resident Evil at later offset). Worker restarted at 17:12:41 after SQLITE_BUSY
while checking journal mode during connection setup, outside BEGIN retries.
Add two bounded setup-check retries, close connections on failed initialization,
and retain all original incident evidence. No cutoff observations are disabled.
Deployed 93e1b09; worker active and installed setup retry/database access verified.
233 tests plus lint/type/source secret checks pass. Lock holder is not identified.
Next: show last successful pre-start counts alongside availability notices and
separate expected cutoff experiments from actionable collector incidents without
hiding evidence or assuming that missing listings prove closed sales.


October 1 Amondo integration: dedicated independently paced provider queue;
read-only repertoire, salesInfo and seat-layout requests. Exact organizer/show/start
matching prevents selecting a different screening. Historical offsets plus T-5,
T-2, T0 and T+5 remain experimental; provider sales stop/status and event ID are
stored in bounded diagnostics. Missing listing is not proof of cutoff or sold out.
No layout-capacity fallback from available-seat count. Existing retries, SQLite,
health and failure/recovery alerts apply. Deployed as c7c8da9; worker active, eight screenings imported, 85 future scheduled jobs verified. Saved production diagnostic: Stop Making Sense at 20:45, 12 available / 8 unavailable / 20 capacity. Direct probe of Do utraty tchu at 17:30: 20/0/20. Same-show links on different dates retain independent jobs.


October 1 transient HTTP retry: HTTP 500/502/503/504 now qualify for the existing
single delayed retry (30 seconds), only for scheduled checks with enough request
budget inside the original deadline. Provider pacing and cooldowns still apply.
Both attempts remain in SQLite; no historical failed jobs are automatically replayed.
Deployed as 7218097; worker active and installed retry policy verified. All 222 tests, lint, type checks and source secret scan passed.


October 1 Cinema City expansion: all seven venues from the legacy page passed fresh
VPS booking probes. Enabled together under the shared chain cooldown and
existing historical/late-check schedule; Sadyba remains IMAX-only.
Early checks now have ten-minute queue slack after a measured 55-job peak; near-start
windows remain two minutes. Refresh timeout now 30 minutes, stuck warning after 25.

October 1: historical observation scheduling deployed for the three enabled venues.
T-24h/-12h/-6h/-3h/-2h/-1h/-30m/-15m/-5m, plus existing Kinoteka/Arkadia late checks.
Wisła's final check is now T-2, with a hard showtime cutoff and T-5 fallback.
No past historical slots are backfilled; review traffic and timing evidence today.

Wisła pilot deployed: October 1 Kura at 10:00 verified 103 available / 17 unavailable /
120 capacity through a saved production diagnostic. All 15 tomorrow screenings have
45 pending T-5/T/T+5 checks; first at 09:55 Warsaw. Refresh includes Wisła from the next
timer run. Missing MSI pages remain technical failures, not confirmed closures.

September 30 evening maintenance: schedule-count validation and refresh alert clarity
corrected; see the latest handover entry. Seven-hour stale warnings concern the last
fully accepted schedule run, not a seven-hour interruption in seat collection.

**Current checkpoint, September 30:** Arkadia now
uses automatic T-5/T/T+5/T+10 seat jobs; Kinoteka retains T-5/T/T+5/T+40. Shared schedule
refresh fetches both venues today/tomorrow. Provider cooldowns are independent; status
and existing Telegram failure/recovery alerts identify the cinema. Other venues remain
disabled. Next: review Arkadia scheduled observations, burst delays and closure timing
before expanding. Both Telegram integrations now use Cinema Alerts; the independent
missed-heartbeat/recovery exercise remains outstanding. Public website unchanged.
Bounded transient retries are also deployed: one retry after 30 seconds, only with
enough time remaining inside the original window. See runbook for exact exclusions,
timing reserves, coverage and recovery semantics.

Encrypted B2 offsite backups are now deployed and scheduled daily at 03:15 UTC
(+ up to two minutes). First upload and cloud restore passed at 17:24:59 Warsaw:
381 observations and 990 jobs preserved, full integrity/schema/foreign keys and hash
verified. A second cloud download was checked on the PC through the actual API.
Retention keeps seven daily/four weekly points; hidden versions expire after one day.
Failure/staleness/storage alerts use existing Telegram monitoring. Recovery credentials
are protected outside Git on the PC as well as the VPS. See
[offsite runbook and restore evidence](docs/offsite-backups.md).
Next: inspect the first unattended overnight backup, complete the independent
missed-heartbeat/recovery exercise, and review Arkadia's full 24-hour pilot before
expanding. The earlier [local restore drill](docs/backup-restore-drill-20260930.md)
remains historical evidence.

Observations are stored in SQLite. See the [seat-pilot runbook](docs/seat-pilot.md);
run `sudo cinema-pilot-status` on the VPS. This remains an isolated pilot, not the
completed server app/public website migration. Historical credential rotation remains
an owner item if live.

| Item | Current position |
|---|---|
| Existing app | Static HTML/CSS/JS; Python adapters generate showtimes JSON |
| Seat research | Experimental probes and recorded cutoff observations |
| VPS | OVH VPS-1, reported 2 vCPU / 4 GB RAM / 40 GB storage; Ubuntu installed |
| VPS evidence | User-reported September 27 smoke results returned counts for 19 sampled cinemas across seven booking platforms |
| Still unproven | Sustained multi-provider load, remaining fresh-session timings, complete host hardening, full replacement-host recovery and independent outage detection |
| Architecture | One VPS, FastAPI, SQLite, separate background processes, Nginx, systemd |
| Current scope | Development API/database/collection plus Kinoteka and Arkadia pilots on the VPS; public site unchanged |

### Storage/provider preparation checkpoint

Local backup rotation and storage reporting are deployed. Managed copies retain seven
daily plus four older weekly copies; manual/legacy backups are protected. New backup
validation precedes pruning. Status selects latest backup by modification time and
shows DB/backup/disk totals, with low-space and backup-budget warnings. No screening
or observation retention/deletion has been enabled. Encrypted offsite backups and a
cloud-download restore are verified; first unattended overnight run is pending.

Cinema City Arkadia is now scheduled. Investigation history: September 29
VPS schedule fetch returned 77 screenings for September 30; the earliest booking
(Marsupilami 09:00, presentation 1717810) returned HTTP 403 at presentation lookup.
The probe stopped. September 30: restored experiment request headers, accepted integer
reservation metadata and corrected sparse seat-status parsing using the public frontend.
Fresh VPS probe succeeded: 74 October 1 screenings; Odyseja 09:30, presentation 1709930,
157 available / 29 unavailable / 186 capacity. Unavailable is not confirmed purchased.
Provider-aware jobs, worker dispatch, refresh and health/alerts are now deployed for
Arkadia. Activation skips earlier check windows instead of manufacturing startup misses.
Next: validate sustained coverage and hall formats before adding other venues.

### Next implementation sessions

1. **Independent outage detection:** Healthchecks free check selected (15-minute period,
   10-minute grace). Sender deployed after completed monitoring work, with 30-day local
   attempt history. Both Telegram integrations are connected to Cinema Alerts.
   Verify missed-heartbeat and recovery notifications without interrupting seat collection.
   Telegram delivery from the VPS cannot report loss of the VPS itself.
2. **First 24-hour pilot review:** save a short evidence report covering schedule refreshes,
   due/successful/missed/late checks, transient failures, recovered incidents, notification
   delivery and overnight backup. Separate the three known startup misses from later misses.
   This review gates provider expansion, not all parallel development.
3. **Bounded transient seat retries — deployed:** one retry after 30 seconds for the first
   scheduled network error/timeout, reserving 20s Kinoteka or 60s Cinema City before the
   original deadline. Both attempts persist; no retry for TLS, other HTTP errors, blocks, invalid
   data, closure or diagnostics. Review real retry outcomes during the pilot.
4. **Broaden collection one provider at a time:** validate fresh schedules, identity, seat
   counts, TLS, browser resource usage and timings on the VPS before enabling each provider.
   Measure bursts before increasing concurrency; keep the legacy site operational.
5. **Finish unattended-operation safeguards alongside expansion:** review exposed ports and
   host security and exercise independent outage detection. Offsite storage/retention and
   cloud restore are implemented; verify the first overnight timer execution and later
   practice replacement-host recovery.
6. **Serve observations through the API, then integrate the frontend:** timestamps and
   freshness/error semantics first; mobile accessibility, usability and privacy-conscious
   visitor analytics remain planned. Public HTTPS and switch-over follow validation.

Current implementation limits: only Kinoteka and Arkadia enabled; external outage testing still pending,
first unattended offsite timer run and full host recovery still unverified. Incident reconstruction
currently scans retained observations; incremental/indexed processing is needed before large
history/multi-provider scale. The 15-minute Telegram timer controls notification latency.

### Keep the existing site operational during development

- Development checkout: this repository folder, branch `codex/server-app`; roadmap/server-app edits remain separate from production.
- Live checkout: `C:/Users/Kacper Szatkowski/.codex/worktrees/cinema-live-maintenance/warsaw-cinema-aggregator`, branch `main`, with its own Python environment. **Do not archive this worktree or switch its branch while the daily refresh task uses it.**
- The existing Windows task retains its registered launcher path because Windows denied changing the task definition. The launcher reads `%LOCALAPPDATA%/WarsawCinemaAggregator/live_checkout.txt` and delegates to the live checkout before loading application code. Preserve this routing behavior when editing development scripts; an administrator can later point the task directly to the live checkout.
- Daily fetching/publishing still uses the original frontend/adapters. Only explicitly reviewed maintenance fixes and generated data go to `main`; the full server-app website is not deployed; only the isolated Kinoteka/Arkadia background pilot runs on the VPS.
- Refresh transcripts: `%LOCALAPPDATA%/WarsawCinemaAggregator/logs`. A successful local push triggers the existing Pages deployment; check that deployment separately.

After each implementation session, update the phase status and handover log: completed work, exact commit, checks performed, remaining issue, and next small step. Record local and VPS status separately. Code existing is not enough to mark a phase complete.

## 1. Engineering review: corrections to the original plan

These are requirements for implementation, not capabilities already present.

| Priority | Finding in the current project | Required correction |
|---|---|---|
| Before release | Initial review found an API-key-shaped TMDB credential in tracked configuration; removed from development source, but retained in Git history | Revoke/rotate if live; environment configuration and current-source secret scanning are implemented |
| Before unattended collection | Missing maps/handshakes, expired sessions and some generic API failures become `closed` in the monitor | Separate technical failure from confirmed sales closure; failure never becomes zero seats |
| Before selecting timings | Wisła failed as early as T+2; Kultura has no observed open-to-closed transition | Replace the previous “T+3 is conservative” and “T-20 is safe” assumptions |
| Before selecting timings | MSI experiments reuse a client/session and cached booking URLs | Validate opening a fresh session at the intended production time |
| Before public seat features | One late observation occurs near or after showtime | First release offers timestamped snapshots; live pre-show availability needs another collection policy |
| Before ingestion | Failed fetches can look like empty schedules; one failing date can discard other successful dates | Typed per-cinema/per-date outcomes; preserve last successful data |
| Before scheduling | Long showtime refreshes and simultaneous seat jobs compete for time | Separate processes, shared provider budgets, durable jobs and measured capacity |
| Before public exposure | `app.js` interpolates external values into HTML; Kultura research disables TLS validation | Safe DOM/URL handling; validated HTTPS for production collectors |
| From the first backend phase | Monitoring and logs were mostly left until the end | Build structured logs, health semantics and failure categories early |
| Before launch | Restart settings and backup commands do not prove recovery | Demonstrate restore, restart and release rollback; test external monitoring |

Local evidence: [build](src/cinema_agg/build.py), [monitor](scripts/monitor_booking_cutoffs.py), [selector](scripts/select_cutoff_targets.py), [seat parser](src/cinema_agg/seat_availability.py), [frontend](app.js), [workflows](.github/workflows), [cutoff summary](outputs/seat-cutoff/cutoff-summary-combined-2026-09-27.txt). Preserve a sanitized evidence summary in Git in Phase 0; raw experiment files are currently local and may not exist in a fresh clone.

## 2. Product scope and truthful data

First release:

- Continuously hosted, mobile-friendly showtime website and read-only API.
- Durable scheduled collection with useful data retained when a cinema fails.
- Seat checks at T-5, T and T+5 plus the evidence-based provider offset; deduplicate coincident checks and bound retries/provider traffic. Revisit the number of checks only after reviewing repeatability.
- Private operational report, actionable alerts and documented recovery.
- Public timestamps and clear unknown/stale states.

**Unavailable seats are not verified purchases or attendance.** They can include temporary reservations, blocked seats and capacity restrictions. Call derived percentages “observed seat unavailability.” Do not label them tickets sold, revenue or attendance.

Store these independently:

| Concept | Values / meaning |
|---|---|
| Observation outcome | success, timeout, network_error, upstream_error, tls_error, blocked, parse_error, invalid_data, unsupported |
| Sales state | open, confirmed_closed, unknown; only what the source establishes |
| Counts | available, capacity, unavailable; nullable when unknown |
| Freshness | observed_at, last_success_at, stale |
| Schedule state | upcoming, started, removed/cancelled; start time alone does not prove closure |

A generic 403/404, expired session, missing selector or changed JSON shape is not sufficient proof of closed sales. Use explicit, tested provider closure evidence. Zero available means “no seats available at last check,” not a permanent sold-out guarantee. Unknown remains null, never zero.

### Live website versus live collection

The API exposes committed database updates without rebuilding the website. The browser can refresh our API every 60 seconds while visible and stop polling when hidden; this creates no cinema traffic.

But a late snapshot cannot tell a visitor at 14:00 how many seats remain for 20:00. Most first-release seat data will be retrospective. “Available now,” “only bookable now” and early sold-out detection require a separate pre-show refresh/freshness policy and request budget. Keep booking links usable when our seat data is absent, stale or failed.

## 3. Architecture and selected tools

```mermaid
flowchart TD
  Visitor[Visitor browser] -->|HTTPS| Nginx[Nginx]
  Nginx --> Static[Static frontend assets]
  Nginx -->|loopback only| API[FastAPI / Uvicorn]
  API -->|read queries| DB[(SQLite on local disk)]
  Refresh[Showtime ingestion process] --> DB
  Seat[Seat scheduler and worker] --> DB
  Refresh --> Cinemas[Approved cinema endpoints]
  Seat --> Cinemas
  Systemd[systemd services and timers] --> Refresh
  Systemd --> Seat
  Systemd --> API
  Ops[Health and backup timers] --> DB
  Ops --> Alerts[Private owner notifications]
  External[External uptime and heartbeat monitor] --> Nginx
```

One repository and deployable application with separate process responsibilities; this is not a microservices project.

| Component | Decision and reason |
|---|---|
| OS | Keep installed supported Ubuntu LTS; verify exact release and update status |
| API | FastAPI + Pydantic; one Uvicorn process initially |
| Database | SQLite; SQLAlchemy 2 for access and Alembic for reviewed schema migrations |
| Seat jobs | Durable SQLite job table; one scheduler/worker service with bounded execution slots |
| Showtime refresh | Separate process invoked by systemd timer; one refresh at a time |
| Browser | Packaged, pinned Chromium tooling; prefer Playwright for explicit waits/cleanup after validating migration of existing probes |
| Frontend | Existing vanilla JS/CSS, improved structure and accessibility |
| Public entry | Nginx serves frontend and `/api/v1/*` on the same HTTPS origin |
| Operations | Python JSON logs to journald, private health report, one alert channel and independent external monitoring |
| Quality | pytest, Ruff, type checks for new backend code, dependency/secret checks in GitHub Actions |
| Packaging | Python 3.13 primary / 3.12 supported; uv 0.12.19 lock and Hatchling wheel; optional curl_cffi transport is explicit |

The proposed browser-tool migration is not proven by the current smoke test. Validate counts, memory and sandbox compatibility before adopting it. API requests read stored data only; they never scrape or launch jobs. Keep blocking DB/browser operations out of an async event loop: synchronous FastAPI handlers suit synchronous DB queries; browser work needs a bounded executor/process boundary.

HTTPS, startup, restart and memory management are explicit deployment concerns. systemd supervises processes; additional API workers are justified by measurements, not added automatically. [FastAPI deployment concepts](https://fastapi.tiangolo.com/deployment/concepts/)

### Capacity and cost

Use the existing VPS before considering upgrades. Start with one browser check at a time and up to two lightweight HTTP seat jobs, still limited per provider. Reserve capacity for Linux, Nginx, API and ingestion. Measure peak memory, CPU, job duration and queue delay before changing concurrency.

No required paid database, Redis, Celery, Kubernetes, ELK or Grafana installation. No automatic VPS upgrade. A domain and independent backup storage may cost extra; verify actual prices/quotas when selecting them. Budget against the existing invoice, not an assumed promotional VPS price. Sentry can be added later for grouped exceptions, but does not replace dead-worker or server-outage detection.

SQLite remains appropriate while brief writes on one host meet latency/locking goals. Consider PostgreSQL if write contention persists after transaction tuning or multiple application hosts become necessary. Such a move needs a tested migration, not just a connection-string change.

## 4. Collection policy and cutoff evidence

T is the advertised start, interpreted in `Europe/Warsaw`. These are small historical samples, not chain-wide guarantees. Keep policy versions, sample dates, venue scope and evidence confidence.

**Updated user requirement (September 28):** for each eligible screening, plan
checks at **T-5 minutes, T, and T+5 minutes**, plus the provider-specific timing
below. This is relative to the advertised start, not the film's end. Deduplicate
identical offsets (one observation serves both purposes); nearby but different
offsets are not automatically equivalent. Usually this means four observations,
not the previously proposed single check. Save actual observation time/offset,
event identity and outcomes to investigate cutoff variability. A failure never
establishes closure or zero seats. Blocked/rate-limited endpoints still require
cooldown; report skipped or late checks instead of bypassing provider limits.
**Now running for Kinoteka only.** Its additional evidence-timed check is T+40.
Other providers still need validated implementations before enablement.

| Venue/platform | Actual evidence | Provisional completion target for fresh-session validation |
|---|---|---|
| Atlantic / MSI | Readable around T-2; missing handshake T-1 in three samples | T-4; confirm fresh entry and closure classification |
| Wisła / MSI | First failures T+2, T+4, T+10; other samples readable through T+45 | T-2 initially; T+3 was not conservative |
| Kultura / MSI | Missing handshake at first T-15 probe in four runs; no preceding success in those runs | T-30 is an experiment candidate only, not an established safe rule |
| Multikino | Readable around T+14, missing map T+15 in several venues | T+10; disappearance is weaker evidence than explicit closure |
| Cinema City | Corrected September 17 API sample readable T+14; explicit TICKETING_ENDED at T+15 | T+10; verify more venues |
| Helios | Readable T+29, missing map T+30 in two samples | T+25; confirm fresh sessions |
| Bilety24 / Elektronik | Readable T-1, missing map at T in one sample | T-3; do not automatically generalize to Luna |
| Kinoteka | Counts still returned T+45; closure not measured | T+40 for a late snapshot; verify count freshness |
| Amondo / Biletomat | Corrected September 21 flow returns counts through T+45 | T+40; verify identity and count freshness |

Earlier Cinema City rendered-page failures and pre-fix Amondo failures are invalid cutoff evidence. Preserve them as debugging history. Kinoteka/Amondo T+45 is the observation horizon, not a sales deadline. Kultura must have valid TLS before production eligibility; research exceptions are not inherited.

These targets intentionally leave more execution margin than the earlier recommendations, but remain proposed. Dispatch before the completion target using measured runtime/queue allowance. Define `not_before`, desired completion and `deadline_at` before enabling each policy. Deadlines are operational limits, not public claims about cinema sales rules.

### Provider enablement gate

1. Inventory every configured cinema: showtime adapter, seat capability, approved hosts, TLS, evidence and limitations. Unsupported cinemas remain in showtimes and coverage reports.
2. Test a fresh session at the candidate time for at least three screenings on at least two days, with venue-specific checks where behavior differs. This is a launch sample, not statistical proof.
3. Compare event identity, hall and counts with a manual view. Include no-availability and technical-failure fixtures.
4. Confirm the flow never selects/holds seats or submits orders. An MSI hidden-form handshake can use POST; method alone does not establish whether an action is safe.
5. Measure actual request count and duration. One observation may require several HTTP requests and many browser assets.
6. Replay the busiest known cluster offline with measured durations, then run a bounded live pilot.

Failure disables only the affected seat capability. Do not silently remove its cinema or improve coverage percentages by excluding errors.

### Traffic limits

- Initial proposal: full 14-day showtime refresh daily; today/tomorrow every four hours. Tune per provider after measuring duration and publication patterns. A slow full refresh must not delay seat work.
- Bound traffic by provider/host, not merely cinema. Ingestion and seat processes share request budgets; defer lower-priority refresh work when seat deadlines need the allowance.
- Retain cautious Multikino pacing initially. Cache static metadata/seat plans only with identity/version validation.
- Limit redirects, response sizes, per-request timeouts and total job duration. Respect Retry-After and upstream restrictions. Repeated access denial causes a cooldown, not escalating requests or rotating identities.
- Current pilot: at most one additional attempt for network errors/timeouts and HTTP 500/502/503/504, after 30s and only when delay plus expected duration fits the original window. No automatic retries for TLS, other HTTP errors (including 404/429/501), malformed data or confirmed closure. Broader retry classes require separate provider evidence and review; respect provider cooldowns.
- Persist provider cooldowns. Permit one controlled recovery probe, not one probe from every queued screening.

## 5. Data model and integrity

Use committed Alembic migrations, reviewed before execution; no schema mutation in API startup/requests. Use constraints and indexes as well as application validation. [SQLAlchemy SQLite guidance](https://docs.sqlalchemy.org/en/20/dialects/sqlite.html), [Alembic migrations](https://alembic.sqlalchemy.org/en/latest/tutorial.html)

| Table | Core fields / purpose |
|---|---|
| cinemas | Stable ID, adapter, timezone, seat capability, enabled state; support separate from health |
| screenings | Stable ID, cinema/provider event/hall identity, title, start UTC, booking URL, first/last seen, schedule revision/status |
| fetch_runs | Run ID, release, start/end, requested scope, overall success/partial/failure |
| fetch_results | Per run/cinema/date outcome, counts, duration, reason and sanitized diagnostic reference |
| seat_check_jobs | Unique job key, screening revision, purpose/policy, not-before/target/deadline, next attempt, state, lease token/expiry |
| seat_checks | Append-only attempts: job/attempt ID, start/end/observation time, outcome, sales state, nullable counts, identity/capacity source, session mode, adapter/release |
| cinema_health | Rebuildable showtime/seat health summary, freshness and streaks |
| service_heartbeats | Service instance, progress/heartbeat time, release and last completed task |
| alert_state | Fingerprint, open/resolved state, first/last seen, last notification, bounded suppression |

Invariants to implement in Phase 2:

- Prefer `(provider, cinema_id, provider_event_id)` uniqueness when valid for that provider. Document ID reuse and fallback identity including hall/start/source; do not merge simultaneous halls by movie title/time alone. Strip session/tracking tokens from identities.
- A reschedule keeps source identity where possible, increments schedule revision and replans pending work. History records the start time actually checked.
- Store UTC instants in one enforced representation, e.g. Unix milliseconds; use aware datetimes at boundaries. Interpret local sources with `ZoneInfo('Europe/Warsaw')`. Do not strip offsets or rely on server timezone. Test DST, midnight and ambiguous local times.
- Counts must be nonnegative integers; available cannot exceed capacity. Derive unavailable only for a common seat universe. Reject unknown seat status values, duplicated seats and unidentified halls.
- Verify/version Atlantic's hardcoded capacities. Unknown capacity stays null. Amondo must not substitute available for total capacity or select an arbitrarily distant nearest event. Reject ambiguous/wrong event identity.
- A failed attempt never replaces the latest valid observation. Return the earlier observation with its timestamp and latest attempt outcome.
- Index cinema/start, source identity, job state/next-attempt/deadline and screening/observation time. Bound reads and avoid per-screening queries.

### Partial failures

Validate and commit each cinema/date scope atomically. Distinguish a successful empty schedule from an error/parser failure. Keep last good rows when a scope fails and label them stale; do not advance last-success timestamps after a failed/partial parse.

Retire missing screenings only after a complete trustworthy refresh of their scope. Quarantine suspicious count collapses for confirmation instead of mass-cancelling bookings. Other cinemas/dates can still update.

### SQLite operation

Use local disk, WAL, short transactions, per-connection foreign keys and a bounded busy timeout. Network calls occur outside transactions. WAL still allows only one writer at a time. Test lock handling, WAL growth and API read-only permissions across restarts; do not use `immutable=1` for changing data. [SQLite WAL documentation](https://sqlite.org/wal.html)

Verify the SQLite library actually linked into Python and its distribution patch status before enabling WAL. SQLite documents a rare WAL-reset corruption fix in 3.51.3, with earlier backports including 3.44.6 and 3.50.7. Use a fixed release or confirmed vendor backport; a Python dependency lock does not prove this. [SQLite WAL-reset advisory](https://sqlite.org/wal.html#walreset)

## 6. Durable jobs and restart behavior

Processes: `cinema-api.service`, `cinema-seat-worker.service`, timer-triggered `cinema-fetch.service`, plus independent health/backup timers. A long refresh never blocks the seat scheduler.

Job states: pending, running, retry_wait, succeeded, failed, expired, cancelled. Explicit closure is a successful observation of sales state, but not a usable seat-count snapshot.

- One logical job per screening revision/purpose/policy. Policy changes cancel obsolete pending work to avoid collecting twice.
- Atomically claim with a unique lease token; renew only during progress. Commit results only while that token/revision owns the claim.
- Commit observation/attempt and job transition together. Execution is at-least-once: a crash after a request but before saving can cause a bounded repeat. Do not promise exactly one upstream call; database effects must be idempotent.
- Recover expired claims on startup. Run overdue jobs only if they still fit the window; mark other jobs missed/expired rather than replaying a historical backlog.
- Prioritize earliest deadlines; wake promptly (initially at most every five seconds). Measure scheduler delay. Do not depend on a minute loop when the timing margin is one minute.
- Budget session setup, rate-limit waiting, rendering and parsing together. Record actual start/end and observed offset from showtime.
- Drain briefly on shutdown, terminate owned browser children, retain recoverable job state and clean profiles in a dedicated cache directory, including after crashes.
- Owner-only CLI: inspect/pause/retry by job/provider. Audit manual actions and reasons. After-deadline diagnostics are separate jobs, not rewritten history.

## 7. Security baseline

Relevant risks: exposed management ports, malicious upstream data/URLs, third-party browser code, resource exhaustion, credentials in source/logs and unsafe deployments.

### Host and access

- Use SSH keys and retain OVH console recovery. Test a second authenticated session before disabling password login; keep the first session open until verified. Disable direct root login; use MFA on hosting/GitHub accounts where available. [Ubuntu SSH guidance](https://ubuntu.com/server/docs/how-to/security/openssh-server/)
- Permit only intended inbound SSH/HTTP/HTTPS traffic, including IPv6. Keep Uvicorn and browser debugging private.
- Dedicated unprivileged service users; code read-only to runtime identities; writable state/cache only. Separate API database access from worker writes and test WAL sidecar permissions.
- Apply OS/browser updates and plan reboots. Use measured systemd resource/restart limits and tested privilege/filesystem restrictions. Do not fix sandbox conflicts by running Chromium as root or disabling its sandbox.
- Protected runtime secrets outside Git/document root, with placeholder examples. Confirm/rotate the source-embedded key if live; removing it from the latest commit alone does not invalidate it.

### HTTP and untrusted data

- HTTPS with tested renewal and expiry alerts before launch. Same-origin frontend/API; trust forwarding headers only from the local proxy, not arbitrary clients. [FastAPI proxy configuration](https://fastapi.tiangolo.com/advanced/behind-a-proxy/)
- Nginx serves a dedicated asset directory, never the repository root. Database/WAL, config, `.git`, backups, profiles and diagnostic captures remain private.
- Parameterized queries; validated filters/IDs/dates; bounded ranges and pagination (initially max 200 rows/page); request/time limits and tested rate limiting.
- Treat scraped titles, metadata and URLs as untrusted. Use textContent/safe DOM APIs, validated schemes/hosts, event listeners instead of inline handlers, safe external links and a tested Content Security Policy. JSON does not make innerHTML safe.
- Public errors expose stable codes/request IDs, not tracebacks, upstream bodies or secrets. Public requests never trigger collection.

### Collectors

- TLS verification remains enabled in production. Kultura's authorized local experiment exception must be opt-in and confined to research; production reports tls_error/unknown until valid HTTPS works.
- Allow only configured provider schemes/hosts/ports. Check redirects and resolved destinations; reject private, loopback, link-local and metadata addresses for IPv4/IPv6, including browser traffic. Account for DNS changes. No public arbitrary-URL fetch endpoint. [OWASP SSRF guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html)
- Chromium runs non-root with sandbox enabled, a disposable profile and no public debug port. Inventory necessary provider/CDN domains. Browser processes must not inherit operator secrets or access protected application credentials. Enforce this with a separate restricted runtime identity/filesystem boundary (or equivalent tested isolation); a clean environment/profile alone does not prevent access to files readable by the worker user.
- Never hold/select seats, reserve tickets or submit checkout. Preserve aggregate counts/source IDs, not purchaser data.

Initial administration is SSH/CLI. A future web admin interface needs authentication, authorization, CSRF/session protection and auditing before exposure.

## 8. Logs, health and actionable alerts

### Structured events from the start

One JSON event per line to stdout, captured by persistent, size-limited journald. Include UTC time, severity, event name, service, release, relevant request/run/job/attempt IDs, cinema/provider, duration, outcome and reason. Emit start/progress/end events to distinguish slow work from a hang.

Illustrative event, not an actual incident:

```json
{"timestamp":"2026-09-27T17:02:11Z","level":"warning","service":"seat-worker","event":"seat_check_failed","release":"example-sha","job_id":"example-job","cinema_id":"kultura","attempt":1,"duration_ms":481,"reason":"tls_error","retryable":false}
```

Scrub passwords, keys, cookies, tokens, headers, raw forms and sensitive URL parameters. Bound/escape external text to prevent log injection. Tracebacks and optional captures stay private, scrubbed and expire. [OWASP logging guidance](https://cheatsheetseries.owasp.org/cheatsheets/Logging_Cheat_Sheet.html)

### Different health signals

| Check | Meaning |
|---|---|
| GET /health/live | API process responds; no external work |
| GET /health/ready | DB/schema readable; 503 when API cannot serve its contract; safe summary only |
| GET /api/v1/status | Public data freshness/degraded summary; one failed cinema does not make all API reads unavailable |
| Private report | Service progress, queue/deadlines, counts/errors, backup age, resources and release |
| External monitor | HTTPS/readiness and scheduled-work heartbeat checked outside this VPS |

An active process is not proof of progress. Send task-success heartbeats only after successful work and track a separate worker heartbeat when idle. Local monitoring alone cannot report total VPS failure.

Initial thresholds are configuration proposals; tune against a seven-day baseline:

| Signal | Initial trigger / purpose |
|---|---|
| HTTPS outage | External check fails for about five minutes; outage and recovery notification |
| API errors/latency | Request rate, 5xx, p95 latency; investigate >5% 5xx/5 min with at least 20 requests |
| Worker heartbeat | Absent >2 minutes even when no jobs are due |
| Missed deadlines | Report every miss; alert on clusters/repeated provider misses |
| Showtime freshness | No complete good current-day refresh >6 hours with a four-hour cadence |
| Count anomaly | Example >50% drop and >=10 fewer for a comparable cinema/date/horizon; confirm before retiring data |
| Provider failures | Three consecutive technical failures or sustained failure rate; classify TLS/blocked/parse/network separately |
| Host/DB pressure | Low disk (<20%, critical <10%), OOM, restart loops, repeated locks, abnormal WAL growth |
| Backups | Local copy >26 hours old; failed transfer; independent copy outside recovery objective |
| Certificates/notifications | Expiry <14 days; failed alert delivery; missed external work heartbeat |

Publication cycles and legitimate empty days affect counts. Compare matching scopes/publication stages and track parser yield/partial results alongside totals.

Measure usable snapshots / eligible supported screenings AND supported screenings / all screenings. Also report unsupported, disabled, discovered-too-late and expired jobs. Failures must not disappear from denominators. Track request counts, scheduler delay and p95 duration per platform.

Persist deduplicated alert state; group platform incidents, send recovery notices, allow bounded maintenance suppression. Each alert includes impact, first seen, last success, release, safe evidence and a runbook. Failed notification delivery must be visible. Choose one owner-controlled email/webhook channel and an external uptime/heartbeat service; verify current quotas at setup. A paid logging subscription is not required by this design.

### Objectives, not guarantees

After baseline measurement, provisional objectives are 99.5% monthly public availability and p95 API response <500 ms under documented modest load (initial test: five requests/second while workers run). Set seat coverage objectives from pilot results; report scheduler reliability separately from upstream availability.

These are operating targets, not an SLA. One VPS is a single point of failure. Report actual data and sample sizes; monitoring does not create high availability.

## 9. Backups, retention, releases and incidents

### Recovery

- Daily consistent SQLite backup and pre-migration backup using the supported backup API/command. Do not copy only a live .db file and ignore WAL. Validate backups before retaining/transferring. [SQLite online backup](https://www.sqlite.org/backup.html)
- Initially seven daily/four weekly backups within a measured storage budget. Keep an encrypted independent copy off the VPS with restricted access. OVH automatic backup is an extra layer; confirm its retention and restore procedure.
- Provisional RPO: at most 24 hours lost historical data. Attended RTO: restore within two hours after the operator begins recovery with a replacement host available. These depend on daily independent backups; document weaker objectives if the chosen destination cannot meet them.
- Restore to an isolated DB/environment; verify integrity, foreign keys, known counts and API reads. Rehearse before launch and after material schema/storage changes. Never drill by overwriting the live DB.
- Seat history cannot simply be fetched again after screenings pass. Retain matching migration/config versions and document secure credential recovery separately.

Initial retention: logs 14 days with a size cap (start around 500 MB); debug captures 72 hours; detailed fetch/job diagnostics 90 days; seat observations/required screening metadata 12 months, then review aggregation/archive. Measure growth, preserve minimal deduplication identities, and review access-log IP retention/privacy before adding visitor analytics. Page views are not unique people.

### Releases

GitHub Actions tests/builds code; VPS jobs collect cinema data. Deploy a tested commit/tag into a clean release directory/virtualenv with locked dependencies, protected config and separate data.

Sequence: CI green -> record release/config -> pause/drain all affected database writers -> take and verify the definitive pre-migration backup -> reviewed compatible migration -> switch release -> restart -> API/worker/job smoke checks -> record outcome. Keep prior release. Code rollback requires schema compatibility; otherwise use reviewed forward-fix/restore. Never blindly downgrade the live DB. Any restoration must explicitly account for observations written after the backup; an older snapshot is not a lossless rollback.

Manual SSH deployment with a documented script is adequate initially. CI needs minimal permissions, reviewed/pinned actions, no production secrets for PRs and a deployment concurrency guard. Add dependency/secret scanning and document exceptions. Offline fixtures drive CI; live cinema tests are deliberate bounded smokes.

The current Pages workflow checks cinema health after deployment. Separate upstream degradation from release verification: a stale cinema should trigger a data incident; code validation happens before deployment and a smoke check after it.

### Runbooks and interview evidence

Write short runbooks for missing data, TLS failure, 403/challenge, parser change, stuck worker/missed deadline, DB lock/disk full, certificate renewal, backup/restore, release rollback and SSH recovery.

Each: symptom/impact -> read-only evidence -> likely causes -> safe mitigation -> validation -> recovery/escalation -> prevention. Collect timeframe/release/run/job IDs before restarting when practical. Provide CLI/table output so diagnosis does not require reading huge JSON files.

Incident notes include detection/acknowledgement/recovery times, impact, timeline, contributing factors, resolution and prevention tasks. Practise a simulated incident and restore drill, explicitly labelled as exercises. Calculate MTTD/MTTR only from recorded events with definitions/sample sizes; do not claim drills are production incidents.

## 10. API and mobile contract

Near-term schedule ingestion covers all 23 venues; seat tracking covers 20.
The 14-day horizon and background poster enrichment remain migration gates before
replacing the public page's data source.

Detailed parity, data meanings, display states, gaps and implementation acceptance
examples: [Website data and display specification](WEBSITE_DATA_SPEC.md). Treat this
as the design baseline before extending the API or replacing the public frontend.

Initial endpoints:

- GET /api/v1/cinemas
- GET /api/v1/dates
- GET /api/v1/screenings?date=YYYY-MM-DD&cinema_id=...&limit=...&cursor=...
- GET /api/v1/screenings/{id}
- GET /api/v1/status
- Health endpoints above; historical statistics follow after metric definitions are verified.

Return latest valid observation, its time, latest attempt outcome and freshness with each screening. Typed responses, deterministic pagination, UTC timestamps with offsets, request IDs and documented errors. Add data version/generated_at and ETag or short cache lifetime (initially 30–60 seconds). Private diagnostics are never publicly cached.

Frontend: distinguish loading, empty, error and stale cached data; retain usable last-known data with age during refresh failure. Handle pagination and midnight changes. “Started” comes from time; “confirmed closed” requires evidence. A failed seat check never disables a booking link.

Mobile gate: usable at 360/390 px widths without unintended horizontal scrolling; touch targets around 44 px; visible keyboard focus, readable contrast and meaningful text alongside colors. Compact movie cards, cinema rows and showtime buttons. Test long Polish titles, many venues and absent posters. Bottom-sheet filters are optional.

## 11. Implementation phases and completion gates

Use [Resume here](#resume-here) for the current work order. The original phase checklists below are historical acceptance criteria. Some unchecked items have since been implemented. Verify the dated evidence before reopening work or marking a gate complete.

### Phase 0 — Repository and baseline

- [x] Review tracked/untracked files; preserve user edits/evidence. Ignore secrets, DB/WAL, logs, raw captures and profiles. Audit broad *.json/*.js ignores so intended fixtures are not lost.
- [ ] Owner: confirm historical source credential revocation/rotation if live.
- [x] Package existing src/cinema_agg with pyproject.toml; support Python 3.12/3.13 and lock runtime/dev dependencies. Pin production browser tooling when migrating providers in Phase 4; existing research still uses external Chrome.
- [x] Add offline tests, scoped correctness lint and source-secret/runtime-dependency checks in CI; document the existing baseline. All four hosted jobs passed for commit `600d148` ([run](https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36439248607)).
- [x] Write README, config example and sanitized provider/evidence summary; include research code in the development commit for fresh clones.

**Done:** a fresh environment installs/tests from documented commands; exact local/VPS code versions are identifiable. Save commit/CI/install evidence.

### Phase 1 — Secure host and observable skeleton

- [ ] Verify OS/Python/SQLite/Chromium, clock sync, updates, recovery and IPv4/IPv6 exposure.
- [ ] Establish tested SSH keys, unprivileged identities, private config/state and measured service limits.
- [x] Add validated config, FastAPI liveness and JSON logs/request IDs locally; 33 offline tests pass, strict backend types/lint pass, real localhost HTTP and clean wheel smoke pass.
- [ ] Add separate worker heartbeat/shutdown skeleton. No collectors run inside the API.
- [ ] Run systemd services on loopback; verify reboot/restart behavior and browser sandbox compatibility.

**Done:** no open terminal/root runtime required; config failures are actionable, logs searchable/redacted, restart demonstrated. Save sanitized service/port/restart results.

### Phase 2 — Database and restoration

Completed local subset: immutable `imports`/`screenings` snapshot tables, explicit
Alembic migration, atomic validated import, UTC milliseconds, query indexes,
read-only API connections and schema readiness. These snapshot-scoped row IDs are
not yet stable provider identities; do not schedule seat jobs against them.
Windows SQLite is 3.49.1 with unverified WAL patch status, so this slice deliberately
uses DELETE journal mode. Full phase completion below remains open.

- [ ] Implement schema/identity/time invariants, indexes, migrations, read-only API access and lock handling.
- [ ] Verify patched linked SQLite before WAL; add schema readiness checks.
- [ ] Build consistent backup/isolated restore tooling; choose independent storage and record cost/recovery limits.
- [ ] Test initialization, migration, duplicate identity, concurrent reads/writes and restore integrity.

**Done:** backup restores with expected data and API reads; migration and schema-compatible rollback procedures documented. Save restore/migration proof.

### Phase 3 — Reliable showtime ingestion

Local subset implemented: sequential legacy-adapter bridge; cinema/date run results;
empty/error/count-drop retention; API reports latest run and scope outcomes. Only a
Kinoteka one-day live pilot is verified so far. `accepted` means nonempty, validated,
scope-matching output that passed a count check, not proof of parser completeness.
Snapshot replacement does not establish cancellation of absent screenings; stronger
provider-specific completeness and long-running validation remain required.

- [ ] Typed per-scope results; distinguish empty/partial/failed/blocked, retain last-good data, quarantine suspicious drops.
- [ ] Persist run/results/health; normalize identity/time and reconcile changed/removed screenings.
- [ ] Implement timer-driven refresh, bounded provider budgets and optional transition JSON export.
- [ ] Add operator count/freshness/error report and first real failure/recovery alert.

**Done:** one failing provider/date cannot erase good data; diagnosis is possible by run ID. Save failure-fixture tests and a bounded VPS smoke.

### Phase 4 — Production seat adapters and validation

- [ ] Extract shared seat providers from experimental scripts; diagnostics use the same parsers.
- [ ] Correct closure/errors, Amondo matching, capacities, TLS/URL safety and browser cleanup.
- [ ] Add fixtures per platform: counts/no availability/explicit closure, challenge/403, schema change, wrong event, unknown status and timeout.
- [ ] Perform Section 4 fresh-session validation; version timing policies and capability inventory.

**Done:** each enabled provider has identity/count evidence, valid TLS, failure tests and a validated timing window. Others remain explicitly unsupported/degraded until resolved. Save provider matrix/evidence.

### Phase 5 — Durable jobs and load pilot

- [ ] Plan/reconcile unique jobs; atomic claims, leases, deadlines and attempts.
- [ ] Bounded concurrency, shared provider pacing, retries/cooldowns, draining and missed-window reporting.
- [ ] Test crashes after claim/request/before commit; stale completion, duplicates, restart, reschedule during execution and expiry.
- [ ] Offline burst replay then small live pilot; measure memory, actual requests, duration, lateness and coverage.

**Done:** recovery preserves state, expired jobs do not replay, and measured demand fits windows. Adjust dispatch earlier before raising concurrency. Save replay/pilot report.

### Phase 6 — API and operational visibility

Operator-view correction: status and health commands now share one report with
warning reasons first, all affected jobs/failed attempts with timestamps and IDs,
then recent results and upcoming checks. No warning evidence is hidden by the
recent-results limit. Startup causes are not inferred from absent attempts.

Implemented pilot subset: `sudo cinema-pilot-health` produces a read-only rolling
health report (text/JSON), covering refresh counts/freshness, worker heartbeat,
scheduled observation coverage/errors/delay and local backup checks. Startup misses
remain explicit. Telegram is configured on the VPS with durable delivery retries,
deduplication and screening-specific recovery. Independent evaluator heartbeat
monitoring is now deployed; a controlled outage/recovery exercise remains open.
See WEBSITE_DATA_SPEC.md for the original design and docs/public-api.md for the API contract.

- [x] Review live-site feature parity and define seat evidence, collection/freshness states, data gaps and acceptance cases in WEBSITE_DATA_SPEC.md (design only).
- [ ] Versioned contracts, pagination/caching, safe status and private reports.
- [x] Pilot health report and Telegram delivery: pending/open/resolved states, retries, sanitized delivery errors and recurrence handling.
- [x] Seat incident recovery requires a later successful scheduled check for the same cinema/event/start time; retain historical failures and combine failure/recovery notifications when appropriate.
- [ ] Configure/test an independent heartbeat monitor for VPS/evaluator outages; prepare public HTTPS checks for Phase 8 without exposing Uvicorn.
- [ ] Test DB outage, upstream outage, stale data and concurrent load; test notification and recovery delivery.

**Done:** API never causes cinema calls, failures remain distinguishable, owner can diagnose one cinema from report/log IDs. Save contract/load/alert proof.

### Phase 7 — Mobile and frontend integration

- [ ] API loading/pagination, resilient visible-tab refresh and timestamps.
- [ ] Safe DOM/URL handling, accessible responsive layout and clear started/unknown/stale/closed states.
- [ ] Snapshot labels and useful date/cinema/hide-started filters; defer unsupported “bookable now” claims.
- [ ] Test phone/desktop/keyboard, long titles, missing data and hostile title/URL fixtures.

**Done:** main journeys work; technical failures never falsely close sales; external content renders safely. Save screenshots/browser results.

### Phase 8 — HTTPS and repeatable publication

- [ ] Same-origin Nginx/TLS/renewal, asset-only web root, proxy trust, limits and security headers.
- [ ] Tested release/migration/backup deployment; verify intended public ports including IPv6.
- [ ] Demonstrate rollback, renewal and reboot. Activate the external public HTTPS/readiness monitor and test outage/recovery notifications against the real published endpoint.
- [ ] Switch public site after validation; retire competing PC/GitHub collectors, retaining an explicit static fallback if useful.

**Done:** real HTTPS URL works, sensitive files are inaccessible and rollback is documented/tested. Save release/exposure/recovery evidence.

### Phase 9 — Reliability pilot and portfolio

- [ ] Observe at least seven days including a busy evening; assess queue delay, coverage, freshness, growth and alert noise. Monthly availability claims need longer observation.
- [ ] Controlled worker-failure exercise and isolated restore; record detection/mitigation/recovery.
- [ ] Complete runbooks, architecture decisions, sanitized operator demo, limitations and measured cost.
- [ ] Tune policies using evidence and prioritize follow-up from incidents.

**Done:** another person can follow setup, understand tradeoffs, diagnose an example and reproduce recovery. Link measurements/runbooks/labelled drills.

## 12. Planned layout and future scope

Extend the existing package; these are proposed paths, not existing commands:

```text
src/cinema_agg/
  adapters/                 # existing showtime providers
  seats/                    # shared production seat providers
  api/                      # read-only routes and contracts
  db/                       # models, sessions and queries
  jobs/                     # planning, claiming, execution
  observability/            # logs, health, alerts
  config.py
  cli.py                    # inspect, fetch, pause, diagnose
migrations/                 # reviewed Alembic revisions
deploy/                     # systemd, Nginx, deploy/backup scripts
tests/fixtures/             # small sanitized provider examples
docs/decisions/             # reasons and tradeoffs
docs/runbooks/
docs/incidents/             # real incidents and labelled exercises
```

Runtime data: /var/lib/warsaw-cinema; protected config: /etc/warsaw-cinema; disposable profiles in a service-owned cache directory. Releases/assets outside writable state; permissions verified in Phases 1–2.

For interviews, demonstrate Linux/networking, TLS/proxy diagnosis, SQL/data integrity, job recovery, secure releases and incident communication. A useful story is: detect a provider change, trace it with correlated logs, contain impact, recover and add a regression fixture. Claims must match evidence.

Later: visitor analytics with intentional privacy/retention; limited earlier seat snapshots; historical charts with sampling limitations; authenticated admin UI; Docker as a reproducibility exercise; heavier monitoring/PostgreSQL only when justified. No accounts, payments or ticketing system is required.

| Choice still needed | When / default |
|---|---|
| Domain/DNS | Before Phase 8; frontend/API together; record renewal cost |
| Owner alert channel | Telegram configured and live delivery verified; external monitor destination still to configure |
| External monitor | Before Phase 6; verify current quota/cost |
| Independent backup destination | Phase 2, before important seat history accumulates |
| Retention/request budgets | Initial proposals above, revised from pilot measurements |
| Uncertain providers/timings | Phase 4 validation; never infer closure from generic errors |

## 13. Handover log

October 1 Cinema City expansion: six new venue probes succeeded (Bemowo, Sadyba IMAX,
Mokotów, Promenada, Północna, Janki). Schedule seed accepted all 12 cinema/date scopes
for today/tomorrow. Venue names/IDs centralized; planner and network boundary require
matching enabled cinema identity. One shared Cinema City cooldown/serial worker,
existing historical offsets and T/T+5/T+10 maintained. Regular refresh now 18 scopes
at 45s spacing: 30-minute service cap, 25-minute stuck warning instead of 10.
Forecast max 55 simultaneous jobs overall and 20 near-start; early snapshots have
10-minute queue slack to avoid forcing bursts, with deadline priority favouring
near-start checks. Actual per-job allowance displayed. No schema migration. Existing
history and unrelated local edits preserved. Sustained multi-venue coverage is pending;
do not infer guaranteed coverage from smoke tests. VPS deployed and scheduler confirmed pending jobs for every venue: Sadyba 87,
Bemowo 967, Promenada 1155, Janki 926, Mokotów 1269, Arkadia 1412 and Północna 1004
at activation (today/tomorrow, early elapsed slots skipped). Kinoteka/Wisła retained.
188 tests passed, strict lint/types and secret checks passed; worker, refresh and
alert timers active. First deployed historical checks for Mokotów/Promenada succeeded; no overdue jobs
at 11:11 Warsaw. Release b2934ac passed all Linux/Windows/security CI:
https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36841056842.
Separate Wisła finding: Lalka T-5 at 11:10:13 returned invalid_data, while Mistyczka
T-1h succeeded at 11:10:26. A blanket assumption of showtime closure is insufficient;
investigate the precise missing-map/parser cause before changing more timings.


October 1 historical scheduling: at 10:50 only Kura had reached Wisła check times.
Its 09:55 success (103/17/120) was followed by invalid_data at 10:00 and 10:05.
Next screening Lalka 11:15 was not yet due; lack of another alert was expected.
Added eight earlier historical offsets to all three providers; deterministic sub-minute
spread for T-30 and earlier. Wisła routine T/T+5 pending jobs retired, replaced by T-2.
Previously attempted failures retained; no closure/recovery invented. Worker skips
T-2 when <=60 seconds remain, checks showtime at each HTTP step and discards late
results. Skips explicitly counted separately from coverage. New elapsed slots are not
created or counted missed. 178 tests passed, including restart/dedup/jitter, no-backfill,
late-claim skip, late-result rejection and no request after cutoff. Lint/types/source
secret checks passed. Deployed without schema migration. VPS confirms no pending
Wisła T/T+5 jobs and all historical offsets queued; next review is actual load,
coverage and Wisła T-2 success. Original Kura incident remains unresolved. Release ffdeec5 deployed; all Linux/Windows
and security CI passed: https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36839405951.


September 30, Wisła pilot: fresh MSI session requires date-specific returnlink; a
missing returnlink caused a generic error and was not treated as closed. Production
probe now restricts redirects to the HTTPS Wisła MSI origin, posts only framework
hidden state, validates count labels against unique available seat controls, and
clears cookies between jobs. Independent msi_wisla cooldown; T-5/T/T+5 jobs;
immediate retries conservatively disabled for this initial multi-request flow.
Tomorrow's 15 screenings imported without touching current venue data; 45 pending
scheduled jobs verified, one saved diagnostic returned 103/17/120 for Kura 10:00.
First checks October 1 at 09:55, 10:00 and 10:05 Warsaw. Existing failure/recovery alerts
and backups cover these records. Health OK with 398/398 prior finished windows
successful at 21:48; Wisła diagnostics excluded from scheduled coverage. 174 tests pass,
strict lint/types/source secrets checks pass. Release 2386937 deployed; all Linux/Windows
and security CI passed: https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36768319956.
Overnight timing and closure behaviour
remain unproven. Security changes deferred at owner request; review retained as notes.

September 30, read-only host review: public CUPS TCP/631 verified from the PC; host
firewall inactive/accept-all, SSH passwords enabled, maintenance reboot pending, and
pilot state directory/database are 0755/0644 (unit StateDirectoryMode defaults 0755).
Root-only credentials and restricted service account/hardening verified. No server
changes or restarts. See [security review](docs/security-review-20260930.md).
Next hardening priority: unnecessary printing exposure and staged SSH-safe firewall;
then data permissions, authentication and a planned maintenance reboot.

September 30 evening, schedule alert correction: Arkadia's 20:10 response had 15
screenings versus 52 earlier, but exactly 15 earlier screenings were still upcoming.
The full-day comparison incorrectly quarantined normal expiry and subsequently caused
the seven-hour stale warning. Collection now compares upcoming counts at one UTC instant;
empty responses remain unconfirmed, and real upcoming drops greater than 50% remain
quarantined. Schema 0007_refresh_evidence persists both comparable counts (older rows
remain explicitly unknown). Terminal and Telegram now share cinema/date/count/retention
evidence, last complete refresh time/age, separate seat status and action. When both
conditions exist the stale alert explains its relationship to the partial refresh.
Recovery messages state the actual latest run instead of generic historical age-out.
167 tests passed, including regression coverage for elapsed removals, masked future
losses and alert explanations; lint/types/secret scan passed. VPS migrated after a
verified backup; seat worker restarted between checks. Live refresh completed at
21:25:21 Warsaw: Arkadia today 12 returned / 52 previous total, but 11/11 comparable
upcoming; all four cinema/date updates accepted. Health OK, 383/383 finished windows
successful, no missed/overdue jobs. Telegram accepted both condition-cleared messages
at 21:25:37. Deployed release 7645e3c passed all cross-platform/security CI:
https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36765346251.
First overnight offsite backup will validate the new schema; earlier restore evidence
uses its original schema/release.


September 30, offsite deployment: encrypted restic/B2 repository initialized and first
backup succeeded at 17:24:59 Warsaw. Both automatic cloud round-trip and a second
cloud download verified on the PC passed integrity/schema/hash/API checks (381 seat
observations, 990 jobs). Daily 03:15 UTC timer enabled; seven daily/four weekly retention,
one-day hidden-version lifecycle, storage guardrails, systemd credentials and existing
Telegram failure/recovery integration deployed. Recovery bundle protected outside Git
on owner PC. 163 tests passed locally, strict lint/types and secret scan clean. See
[runbook and evidence](docs/offsite-backups.md). No seat-worker interruption or public
site changes. Next: overnight timer evidence, independent outage exercise, 24-hour
Arkadia review. Deployed code release: b08c172.
[Cross-platform CI run](https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36737139399)
passed Linux Python 3.12/3.13, Windows Python 3.13, source secrets and dependency checks.

September 30, afternoon resume: Kinoteka 141/141 and Arkadia 131/131 completed scheduled
windows successful in the report at 14:59 Warsaw; no current issues, missed checks,
overdue jobs or active incidents. Arkadia has approximately five hours of evidence;
retain the 24-hour gate before adding venues. Created an integrity-checked fresh backup,
downloaded privately to the PC, matched SHA-256, verified full integrity/foreign keys,
read restored data through the actual API and ran the planner twice on a disposable
working copy without adding jobs. Preserved 316 observations and 990 jobs. No production
interruption. Backblaze B2 recommended as requested free offsite option; waiting for
owner account creation before credentials, uploads and end-to-end cloud restore.

September 30, bounded retries: schema 0006_seat_retry adds nullable retry eligibility
and a job/observation lookup index. One first-attempt transient retry is durable and
fenced; planning/restarts cannot reset the budget. Late queueing finishes an already
attempted job as failed, not a misleading unattempted miss. Late retry responses do not
inflate coverage. TLS transport causes are separated from retryable network failures.
Status and Telegram distinguish same-window retry recovery from later-offset recovery.
Migration deployed after an integrity-checked backup; Kinoteka/Arkadia schedules retained.
17 focused retry tests cover both providers, restart, timing limits, fencing, exclusions,
cooldown, late response, coverage and deduplicated alerts. Code release `535b234` passed
all CI jobs (149 tests across Linux 3.12/3.13 and Windows 3.13, plus security checks):
[validation run](https://github.com/kszat99/warsaw-cinema-aggregator/actions/runs/36686394109).
Live verification: five Arkadia scheduled T-5 checks succeeded at 09:55:04–09:55:25 Warsaw
(Luna i rozgadana świnka, Lalka, Pucio kocha zwierzaki, Zapomniana wyspa, Resident Evil).
No overdue jobs or active incidents. Alert evaluator and external heartbeat succeeded
09:54:43. No live transient failure was forced; automatic retry remains validated by
injected offline failures until a natural live failure occurs. Continue the 24-hour pilot.

September 30, Arkadia automatic collection: schema 0005_seat_providers adds provider
and catalogue cinema identity, backfills existing jobs as Kinoteka, and stores independent
activation/cooldown state. Existing Kinoteka IDs/history preserved. Shared refresh covers
both venues today/tomorrow. Arkadia offsets -5/0/+5/+10; no checks before activation.
403/429 pause that provider for at least 15 minutes (numeric Retry-After respected).
Health reports coverage/pending/closure counts per cinema. Existing Telegram delivery
includes named failures and same-screening recovery. Explicit closure keeps counts null,
is not an error and cannot resolve an earlier failure without successful seat data.
132 tests passed, plus strict lint/type/secret checks. Production migrated after a verified
backup; worker and refresh/alert/backup timers active. Runbook contains rollout evidence.
Refresh completed 09:39 Warsaw: 74 Arkadia screenings/day, 592 checks queued. Stored
Lalka diagnostic succeeded (120/252/372); first automatic Arkadia checks due 09:55.
Kinoteka scheduled collection continued at 09:40. Deployment test accepted by Telegram;
alert evaluator and external heartbeat verified. Review the scheduled Arkadia results next.

September 30, Cinema City readiness repaired: the new probe had diverged from the
working experiment's headers and misinterpreted the sparse response. Restored headers,
validated presentation identity and reservation metadata, matched status coordinates
against physical layout, and counted returned coordinates as available regardless of
ticket-group metadata. Unknown coordinates or malformed data remain unknown, not zero.
Read-only VPS sample succeeded (details above); no booking/seat-selection operations,
scheduled provider activation or public-site changes. Regression tests cover sparse
and empty availability, nonzero metadata, wrong event, and integer/boolean flags.
User-reported Kinoteka coverage: 128/132 successful windows, three startup misses,
one historical network failure and no overdue jobs; continue monitoring while expanding.

September 29, storage and second-provider preparation: deployed managed backup rotation,
latest-backup selection fix and disk/backup-budget reporting. First managed backup
validated at 21:49 Warsaw (397,312 bytes); no legacy/manual files pruned. Added isolated
Arkadia probe and offline endpoint/URL/count/error fixtures. VPS schedule succeeded
(77 screenings); presentation request returned 403 and no further booking requests
were made in that probe. Cinema City remains disabled. Runbook includes exact behavior
and limits; Kinoteka observations, live website and unrelated local edits preserved.


September 29, external heartbeat sender deployed (`7421d21`): root-only configuration
at `/etc/warsaw-cinema/heartbeat.conf`; evaluator checks in only after completing
monitoring work. HTTP 200 plus exact OK acknowledgement verified live at 16:52 Warsaw.
Sanitized 30-day delivery attempts are stored in `heartbeat-history.sqlite3` beside
the pilot database and surfaced in the health report. 105 local tests passed.
External Telegram integration and controlled missed-heartbeat/recovery notification
tests remain outstanding; full external monitoring is not yet verified.


September 29, notification repair and incident recovery deployed:
`9dc3036` repairs failed alert/recovery delivery retries and recurring alerts; pending
messages and sanitized delivery failures are visible in the status report. Live retry of
an undelivered seat-error alert succeeded. `b72a3c5` separates screening incidents from
rolling historical statistics: only a later success for the same cinema/event/start resolves
an incident; another screening or age-out cannot. An already-recovered incident sends one
combined summary, with durable retry on delivery failure. The former aggregate seat-error
alert is superseded. Zaproszenie 13:15 failed at 13:15:03, but 13:10, 13:20 and 13:55 checks
returned 289 available / 3 unavailable / 292 capacity. Recovery uses the 13:20 success;
Telegram acknowledged the recovery notification at 15:41 Warsaw. The failed snapshot remains
missing. 95 tests and all GitHub CI jobs passed; worker and alert timer remained active.
Other agent's roadmap notes retained, with the external-monitor checkbox separated from
completed Telegram work. No expansion of seat providers or public-site migration performed.


September 29, VPS alerts deployed: `cinema-pilot-alerts` timer added (15m interval) with Telegram integration. Deduplicated `alert_state` table created (Migration 0004). Alerts config locked down at `/etc/warsaw-cinema/alerts.conf`. Tested successfully on VPS; automatically reported `missed_jobs_in_window` due to morning startup misses. Worker shutdown skeleton and external uptime monitor still pending for Phase 1/6 completion.

September 29, VPS pilot deployed: `/opt/cinema-pilot`, isolated user `cinema-pilot`,
SQLite `/var/lib/cinema-pilot/cinema.sqlite3`. systemd seat worker plus six-hour
schedule refresh and daily local backup timers enabled. Fresh schedules: 33 rows
for September 29 and 33 for September 30. Diagnostic Momo 10:00 returned 70 available,
97 unavailable / 167 capacity. Automatic Zizzi 09:45 check also succeeded (190/69/259).
Worker started at 09:41 Warsaw; its initial T-5 attempt used the documented two-minute
late window, and three earlier windows were recorded as missed. Restart changed the
PID without duplicating jobs (265 total including one diagnostic). About 41 MB worker
RAM. Local SQLite backup integrity and isolated restore checked. No new public port,
no changes to the legacy live checkout/site. Existing CUPS listener on 631 was present
before deployment and remains a separate host-hardening review item. External alerts,
offsite backups and full-provider coverage are still pending. 78 local tests passed.

September 28, fresh collection slice: new operator collector calls the existing
adapters sequentially and records each cinema/date outcome in migrated tables.
Errors, uncertain empties and drops over 50% retain earlier rows. Snapshot and run
publication are atomic; overlap, cancellation and stale-publication guards tested.
Explicit propagated 403/429 blocks stop further requests for the run. Live Kinoteka
pilot returned 33 September 29 screenings; a real HTTP API read confirmed their
fresh timestamps and collection metadata. Other cinemas/dates were not live-tested
in this slice. Existing site/VPS unchanged. Seating policy amended to T-5/T/T+5
plus provider evidence timing, deduplicated; no seat worker started.

September 28, database/API slice: imported 3,949 rows / 23 cinemas from local
`dist/showtimes.json` (source generated September 27, 11:11 Warsaw). Real HTTP
pagination returned every source field correctly after UTC millisecond conversion,
zero-duration-to-null conversion and known Iluzjon relative URL resolution.
50 offline tests passed; strict types, lint, secret scan and runtime audit passed;
clean installed wheel ran the bundled migration. Database is ignored local state
at `data/cinema-development.sqlite3`; no cinema traffic or live/VPS deployment.
Temporary verification server stopped. Hosted checks run on the development commit.

September 28, Phase 1 local API slice: loopback-only service, configuration validation,
liveness and privacy-conscious JSON logs implemented. 33 tests passed locally; runtime
dependency audit found no known vulnerabilities. Live main checkout and VPS unchanged.
Next: worker lifecycle skeleton and host audit before service deployment. Hosted CI
result is available on the development branch's commit checks.

| Date | Phase / environment | Completed and evidence | Next step |
|---|---|---|---|
| 2026-09-27 | Planning / local | Reviewed against source, local experiment summary, user-reported VPS smoke and official documentation; security/data/recovery gates added | Phase 0; implementation/server settings/experiment files unchanged |
| 2026-09-27 | Phase 0 / local, uncommitted | File inventory and ignore rules; sanitized evidence notes; optional environment-based TMDB key and missing-key poster guard; baseline 14 offline tests passed | Rotate old TMDB key if live; packaging/lock/CI next. No deployment or experiment-data deletion |
| 2026-09-28 | Phase 0 / codex/server-app, `600d148` | uv lock, package build, CI, source secret scan and runtime advisory checks; 24 local offline tests pass; wheel imports in clean environment; all four GitHub jobs passed in run 36439248607 | Owner credential rotation remains open; next Phase 1 local observable API skeleton. Production checkout clean on main; review CSV/notes and registration-script edits preserved unstaged |
| 2026-09-28 | Live-site maintenance / separate main checkout | Investigated 08:58 task exit 1; original error output unavailable. Diagnostic rerun succeeded. Real scheduled rerun returned 0, published 3,410 screenings from all 23 cinemas with zero health alerts at 11:41 Warsaw time; Pages run 36405125717 succeeded and public JSON matched local output. Added isolated environment, logged/locked publisher, checked Git exits, branch/index guards and routing | Keep development separate; resume Phase 0 packaging/CI. Preserve production checkout and launcher route |

Future entries must distinguish local commit from deployed commit. No credentials/raw sessions in this file. When a policy changes, update its section and record the evidence here.


## October 1: Wisła failure evidence and published seat counters

Investigated Lalka event 114487 (14:30): live response publishes 483 available /499
capacity, but contains 482 unique selectable checkboxes. Strict equality incorrectly
rejects this valid page. The parser now accepts published availability on a partial
selectable list only when the separate SeatCount field agrees with published capacity;
duplicated/disabled controls, missing capacity corroboration and impossible counts
still fail. The exact reason for MSI's one-seat discrepancy is unconfirmed; these
are provider-published availability counts, not proof of ticket purchases.
October 6 follow-up: selectable controls may exceed published availability by at
most two, only with the same independent capacity corroboration; retain discrepancy
diagnostics and use published counts. Larger excesses still fail. Same-origin MSI
redirect chains allow at most four requests. Redirect-limit and SessionExpired
failures get at most one scheduled retry if the original deadline permits it.
Kultura direct-flow retry budget is 40 seconds; handshake providers retain 120.

Schema 0008_seat_diagnostics retains bounded (24,000 characters) sanitized response
text, phase, page path, HTTP status and parsing reason for failed Wisła observations.
Scripts/styles/inputs/textareas are removed: cookies, headers and hidden ASP.NET
state are not retained. Evidence is in seat_observations.diagnostics_json and journal;
status shows phase/reason/path without dumping the whole page. Published-count versus
control-count discrepancies are also retained on successful observations. Historical
failures remain unknown; no inferred counts or retrospective recoveries are fabricated.
Retention follows observation history for now; response captures are bounded per record.

At 11:47 Warsaw, Cinema City scheduled coverage was Arkadia 319/319, Bemowo 21/21,
Sadyba IMAX 1/1, Mokotów 16/16, Promenada 22/22, Północna 23/23 and Janki 18/18,
with no missed checks. New venues still require sustained observation.


Deployment evidence: 12a47da installed on VPS with integrity-checked pre-migration
backup backup-pre-diagnostics-20261001.sqlite3; schema 0008_seat_diagnostics and worker
active. Labelled diagnostic job 3f406b9b0f704d379ee999a56935d722 for Wisła Lalka 114487
completed successfully, saved 483 available /16 unavailable /499 and persisted the
482-control discrepancy in diagnostics_json. Zero overdue jobs after verification.
Local full suite: 191 passed; strict lint, mypy and source secret scan passed.


October 1 follow-up: screening failure/recovery Telegram messages now include the
last failure's specific cause, failed phase, HTTP status, returned page path and
selectable-control count when available. An explicit MSI sales-unavailable message
is surfaced without assuming it means sold out. Old attempts clearly state that no
detailed response evidence was saved. Full bounded sanitized page text remains in
SQLite, not Telegram; raw HTML/session form state is not archived. Existing alert
deduplication and recovery rules stay unchanged. Wisła's next Lalka 14:30 check is
scheduled around 12:30 Warsaw; no additional polling loop is enabled.


Alert update deployment: b620b55 installed on VPS; worker and alert timer active.
Rendered an existing stored Lalka incident with the installed package to verify
that Cause is included and historical missing evidence is explicit. No duplicate
test alert was sent. Local suite 193 passed; focused diagnostic/alert tests, strict
lint, mypy and source secret scan passed. Follow scheduled Wisła checks this afternoon.


October 1: restore Wisła T0 and T+5 observations alongside T-5/T-2 and historical
checks. The Lalka mismatch disproves treating every invalid_data as sales cutoff;
actual closure timing still needs evidence. Future unattempted superseded T0/T+5
jobs for current screening identities are reactivated idempotently; past slots and
attempted/finished history are not rewritten. Strict pre-showtime deadline applies
only to T-2, not the restored checks. Existing serial pacing, request limits and
failure/recovery alerts apply, with sanitized failure text retained. Late purchasing
is a hypothesis to evaluate from observations, not an established fact.


Deployment d79e2ea verified: 26 pending Wisła T0 jobs and 26 T+5 jobs across the
current planning horizon. Lalka 114487 has pending 14:25, 14:28, 14:30 and 14:35
checks (Warsaw time). Worker active, zero overdue jobs. Existing labelled manual
11:54 diagnostic remains separate from the 14:30 scheduled check. Local suite
194 passed; lint, mypy and source secret scan passed.


## October 1: Novekino Atlantic collection

Atlantic enabled explicitly as msi_atlantic, separate cooldown from msi_wisla.
History timings T-24h/-12h/-6h/-3h/-2h/-1h/-30m/-15m plus T-5/T0/T+5.
Fresh verified HTTPS MSI session, approved repertoire booking link, ASP.NET tab
handshake only. Atlantic requires preserving same-origin Referer on seat redirect;
framework hdnServer is included, no seat/payment controls are posted. Wisła retains
its existing redirect/session behaviour. Missing labels on Atlantic are handled
using unique selectable controls plus explicit hidden SeatCount corroborated against
known hall A/B/C/D capacities (158/221/259/156); unknown/mismatched halls fail.
Counts mean availability, not purchased tickets. Failure evidence and explanatory
Telegram alerts use the same durable observation/incident system. Closure timing
is still under observation; unavailable/redirected pages do not imply zero seats.
VPS live readiness: October 2 Lalka 11:45, event 47593, 128 available /30 unavailable
/158 capacity. Regular refresh automatically includes Atlantic today/tomorrow.
Ten venues /20 date scopes at 45s spacing fit the existing 30-minute service timeout.


Atlantic deployment 3da30ca verified: today 6 screenings, tomorrow 13, accepted
seed run 95372df80e99434d804bd25a11d4a123. 186 future scheduled windows queued.
Background worker saved labelled diagnostic for today's Lalka 13:45, event 47590:
154 available /67 unavailable /221 capacity, hall B corroborated. Zero overdue
jobs; worker active. First scheduled checks around 13:00 Warsaw. Full suite 198
passed; strict lint, mypy, source secret scan and all three CI OS/Python jobs plus
security job passed (run 36851814233). Review sustained Atlantic checks and T0/T+5
closure evidence before calling the new venue stable.


Atlantic follow-up: Verity 48057 T-24h failed because repertoire lookup required
purchase typetran=0, while the cinema advertises this event using typetran=1. The
saved response includes Verity Friday 13:00: event was not actually absent. Lookup
now accepts either advertised transaction mode for the validated event and converts
the entry to purchase typetran=0 before the read-only handshake. No seats are selected.
Regression covers both link modes. Previous missing-link alert reflects our lookup
bug, not proof of cancellation, sold-out status or sales closure.


## October 1: classify availability separately from technical errors

New MSI observations use sales_unavailable only for the explicit provider sales
message; listing_absent only when the repertoire omits the event and a direct
booking fallback returns repertoire rather than a map. Neither outcome implies
sold out or establishes the exact cutoff. Parser/handshake mismatches are
 data_validation_error; network/timeouts/HTTP blocks remain separately classified.
Sanitized failure evidence stays in SQLite. Historical outcomes are not rewritten.
Availability observations have their own status section and are excluded from
technical failed-attempt counts, while missing seat snapshots still lower seat-count
coverage. Availability episodes still generate deduplicated notices and remain
visible as attention until a same-screening success or the historical reporting
window rules apply. Explicit unavailable sales never counts as successful recovery.
Telegram headline SEAT AVAILABILITY UNAVAILABLE distinguishes these from SEAT CHECK
FAILED; includes latest T offset and actual attempt timestamp, cause/path/status,
and omits irrelevant zero controls for repertoire/handshake availability pages.

Atlantic repertoire absence now falls back to the validated numeric event's
Default.aspx entry, preserving same-origin Referer and TLS validation. Bound of four
request hops per phase supports its redirects; Wisła keeps the prior two-hop bound.
No seat controls are posted. VPS read-only test of past Lalka 47590 reached
Message.aspx with explicit sales unavailable, rather than stopping at repertoire
absence. Wisła Tedi 114826 likewise explicitly reports sales unavailable. These
current tests validate classification, not retrospective closure timestamps.


Deployment 917fb36 installed and verified: worker and alert timer active, installed
health report renders successfully, and availability notice preview contains
SEAT AVAILABILITY UNAVAILABLE, T+5 offset and explicit provider message without
irrelevant zero control count. Preview was rendered locally on VPS, not sent as a
fabricated live Telegram incident. Local suite 203 passed; lint, mypy and source
secret scan passed. Scheduled collection continues; no historical outcomes changed.


## October 1: SQLite write contention and refresh interruption

14:16 refresh failed acquiring BEGIN IMMEDIATE with SQLITE_BUSY after seven scope
results. The actual competing holder is not identified in logs. Copied VPS DB plan
benchmark: 4.355s for 8,633 jobs; health report 0.112s. Worker CPU quota can extend
planning wall time beyond the original five-second wait. Avoid claiming a proven
holder; redundant planning is a measured contention contributor.

Worker polls latest import ID via autocommit read every minute, rebuilding only
when it changes or after ten minutes (to extend moving horizon). Pending job dispatch
still runs continuously; stable jobs and timings unchanged. SQLite write acquisition
retries SQLITE_BUSY twice, each with existing five-second wait (15 seconds maximum).
Only BEGIN acquisition is retried, before mutations; whole transactions are never
blindly replayed. Non-busy database errors surface immediately. This is bounded lock
waiting, not a new message broker; one writer already serializes SQLite transactions.
Schema 0009_refresh_failure stores planned scope count, safe error type and failed
phase on interrupted runs. Alerts distinguish recorded scopes from planned total,
state whether a snapshot was published, and show database_busy when captured.
Historical runs retain unknown totals/causes; no guessed historical fields added.
A persistent blocker still fails visibly; this does not promise zero future errors.


Deployment d1044f6 verified with pre-migration integrity-checked backup
backup-pre-contention-20261001.sqlite3. Schema 0009_refresh_failure active; worker
and timers restarted, no overdue jobs. Replacement full refresh ed343e7fddc446f587960b57f49806ee
started with planned_scopes=20 and first scope accepted; normal 45-second pacing
means completion is expected around fifteen minutes later, not yet verified here.
Local suite 206 passed, strict lint/mypy/source scan passed. Confirm full publication
and recovery notification after this run completes; do not call it recovered merely
because a new run has started.


## October 1: concurrent provider dispatch with conservative shared pacing

Single managed seat-worker process now dispatches up to three independent tasks:
Cinema City (all seven locations), Kinoteka, and Novekino (Wisła + Atlantic). Each
flow owns an HTTP client. One active lease per dispatch group is enforced inside
SQLite claim transactions, as well as by the executor's active-group tracking.
Shared Novekino group serializes both sites and propagates pacing/block cooldown
across them; Cinema City block still pauses all its locations, not other groups.
Minimum five seconds after completion before next same-group flow; bounds/timeouts
and retries unchanged. Global five-second sleep replaced by provider gating and
one-second dispatch polling. Pending checks have the original actual-time evidence
and existing near-start/historical deadlines; no retroactive backfill or fake recovery.
Final pre-start T-5/T-2 checks precede supplementary post-start and historical work,
with earliest deadline ordering within priority class. Single provider can still
exceed its two-minute burst capacity; measure new coverage before changing windows
or request concurrency. No claim of eliminating all future misses.
Regular planner remains one owner with unchanged-snapshot skip and ten-minute horizon
refresh. Threads perform network work outside short SQLite claim/finish transactions.
Health and alerts continue tracking missed slots, actual attempts and provider cooldowns.


Deployment 21f3554 active; prior wheel retained in
/home/ubuntu/cinema-pilot-rollback-provider-dispatch/. No schema changes.
Live labelled diagnostics saved by new worker: Arkadia Resident Evil 98 available
/42 unavailable /140; Kinoteka W sercu dziczy 177/8/185; Atlantic Lalka 161/60/221.
These confirm dispatch/saving in each group, not a sustained-burst guarantee.
Zero overdue jobs at verification. Local suite 211 passed; lint/mypy/source scan
passed. Full refresh ed343e7fddc446f587960b57f49806ee completed all 20 scopes and
published snapshot f9c10cd2460cb2175b734c28a42b782fba63b7629f6f02f340f366d315a0977e,
confirming recovery from earlier database-lock interruption.
Next review: upcoming burst coverage and delays; improve missed-window notices with
explicit no-request-started evidence and later same-screening observations. Do not
expand chain-internal concurrency or relax pre-start deadlines without evidence.


### 2026-10-02 — Kultura collection rollout

Kultura is explicitly enabled as `msi_kultura`, with a separate dispatch group and
5-second provider spacing. Its booking host now passes normal TLS verification;
no certificate bypass is enabled. Server collection uses the MSI booking repertoire
via the existing Novekino parser, retaining the legacy public-site adapter unchanged.
Both halls are included; desktop/mobile duplicates are removed by event identity.
Historical offsets: T-24h, -12h, -6h, -3h, -2h, -1h, -30m, -15m;
cutoff investigation: T-5m, T0, T+5m. Kultura's cutoff is not yet established,
so post-start unavailability remains evidence to review, not an assumed outage or
sold-out result. Existing sanitized failure diagnostics, retries, incident recovery,
Telegram alerts, schedule reconciliation and database backups apply automatically.
Live verified repertoire: October 2 five screenings, October 3 nine screenings.
Initial Obcy 15:15 probe: 231 available, 3 unavailable, 234 capacity.
Unavailable means provider-unavailable, not proven purchased tickets.
Validation: full existing suite plus Kultura origin/handshake, scheduling and
server repertoire deduplication tests; lint, typing and secret scan.
Next: verify deployed observations and observe a full day before finalizing cutoff.

Deployment verified on VPS: release `302ec45`; worker active with a fresh heartbeat.
Scoped initial refresh completed with 2/2 accepted dates. SQLite contains one
successful diagnostic observation (Obcy: 231/3/234) and 131 scheduled pending
windows at 14:44 Warsaw; the first automatic windows are due around 14:45 today.
All 248 tests passed, lint and mypy passed, secret scan found zero findings.
The next regular full refresh automatically includes all 12 enabled venues
(24 cinema/date scopes). No legacy site deployment or SSH policy changes.


### 2026-10-02 — Elektronik numbered and unnumbered bookings

Explicit provider `bilety24_elektronik` with an independent 5-second dispatch queue.
The existing schedule adapter is reused; server-only deduplication removes duplicate
widget rows by booking URL and start. The legacy public-site adapter is unchanged.
Read-only GET of the approved kinoelektronik.pl booking path; no ticket selection,
cart mutation, checkout calls or TLS bypass. Validate expected screening date/time.
Numbered mode counts active seat objects only, ignores row labels, rejects unknown
states/duplicate IDs, and saves available/unavailable/capacity.
Unnumbered mode requires the event-specific enabled quantity control and booking
page markers. Outcome `availability_only` means a ticket option is displayed;
it does not establish remaining inventory or guarantee a purchase would succeed.
The quantity limit (e.g. 8) is not used as remaining stock. No-map responses alone
are not sold-out. Explicit ticket-unavailable messages are recorded separately;
only explicit sold-out wording is marked `sold_out_confirmed` in diagnostics.
Availability-only jobs appear separately in health and are excluded from seat-count
coverage. A later recognized booking option can resolve a transport incident,
without inventing numeric seat recovery. Failed responses retain sanitized text.
Initial timings: historical -24h/-12h/-6h/-3h/-2h/-1h/-30m/-15m and -5m/0/+5m
for cutoff investigation. Current festival events in the large hall, as well as
small-hall screenings, use unnumbered tickets: support is event-specific.
Verified HER DOCS October 4 at 17:00 (event 986621): 371 available, 24 unavailable,
395 total. Kura small hall October 2 at 18:00 (998200): booking option displayed,
seat inventory unknown. Next: deploy, seed both dates, verify saved observations
and observe cutoff/availability behavior before changing timers.

Deployment verified: VPS release `aa62ff3`, worker heartbeat fresh. Initial scoped
refresh accepted 2/2 dates with four distinct screenings each. At 14:57 Warsaw,
74 future scheduled windows and one saved successful booking-only diagnostic
(Kura small hall) were present. Numbered event 986621 was independently verified
from the VPS at 371/24/395; this manual probe is not a scheduled SQLite snapshot.
All 264 tests passed; health changes additionally rechecked after the linear-count
optimization. Lint, typing and secret scan passed. Enabled collection now covers
13 venues, automatically refreshed as 26 cinema/date scopes by the regular timer.
Next scheduled historical windows begin around 15:00 today. Final cutoff remains
an experiment; unavailable-before-start alone does not prove sold-out status.


Kultura follow-up (October 2): Obcy succeeded at 14:43 but the reused Default.aspx
handshake returned explicit sales-unavailable at T-30/T-15/T-5. At 15:15 the direct
OrderTickets.aspx GET still exposed a valid 230/4/234 seat map from a fresh client.
This invalidates interpreting these alerts as a confirmed sales cutoff. Corrected
Kultura to use direct GET of its numeric event seat page, without the Novekino
Default.aspx handshake or POST. Strict TLS, origin restrictions, map validation,
provider queue and sanitized failure evidence remain enabled. Earlier snapshots
remain missing; only a later scheduled successful observation may resolve the
incident. Regression asserts Kultura makes GET directly and never visits Default.
38 focused tests, lint and typing passed. Continue original cutoff experiment
using the corrected booking flow before deciding on final observation offsets.


### 2026-10-02 — Luna ticket availability

Luna enabled explicitly as `bilety24_luna`; approved host kinoluna.bilety24.pl,
read-only booking GET, normal TLS, event/date/time validation and enabled ticket
quantity controls. Unnumbered bookings produce `availability_only` with NULL
available/unavailable/capacity; order limits are not inventory. Explicit unavailable
messages retain evidence, HTTP failures remain technical errors. No-map alone does
not establish sold-out status. Existing alert recovery and booking-only health
counts apply; booking-only windows excluded from numerical seat coverage.
Offsets: -1440/-360/-60/-5/0/+5 minutes. Last two are temporary cutoff experiments.
Luna and Elektronik share the Bilety24 dispatch group, with 5-second spacing and
one in-flight request. Server-only widget deduplication applies to both venues.
Repertoire smoke check: five distinct screenings October 2, nine October 3.
User example 998448 is October 25, 17:45 and correctly exposes unnumbered tickets;
initial monitoring uses current repertoire screenings instead.
Next: deploy, seed today's and tomorrow's schedules, verify saved booking-only
observation, then gather cutoff evidence before retiring experimental offsets.

Luna deployment verified: release 5f8da64, worker heartbeat under one second.
Initial refresh completed with both dates accepted, counts 5/9. SQLite contains
68 future scheduled windows and a completed diagnostic availability-only
observation for Ktoś całkiem obcy (October 2, 16:15), with all counts NULL.
First pending window: October 2 16:10 Warsaw (T-5). Enabled scope now 14 venues,
28 dates per regular refresh. All 266 tests, lint and typing passed; secret scan
zero findings. The background worker claimed the diagnostic before the manual
CLI could claim it; its stored completion was verified directly in SQLite.


### 2026-10-02 — Helios Blue City API collection

Provider helios, venue 57, fixed cinema UUID 4ca060df-c4f2-4157-8905-bf46527aae58.
Public booking app config and JavaScript expose restapi.helios.pl/api screening
and occupancy GET endpoints. No browser, authentication, orders or holds required.
Validate cinema/event UUIDs, timezone-aware exact screening start, numbered mode,
positive bounded maxOccupancy and consistent seatsLeft/totalOccupied counters.
Available = capacity minus union of occupied and channel-blocked seats; preserve
provider_occupied, provider_seats_left and blocked_not_occupied independently.
Counts do not prove sold tickets; held and blocked seats may be unavailable.
Persist advertised saleTimeTo without assuming that seat data disappears then.
Approved hosts only, normal TLS, no redirects; technical failures retain bounded
sanitized response evidence. Existing retry, recovery, health and backup apply.
Dedicated provider queue, 5-second spacing, 40-second request budget for retries.
Offsets: standard historical checks plus T-5/T0/T+5 for cutoff investigation.
Live Nie patrz w dół 2 October 2 21:00: capacity132, occupied5, extra blocked1,
online available126/unavailable6; advertised sale end21:30. Earlier browser-based
experiment is superseded by this read-only public API flow for production.
Next: deploy and seed both dates; verify durable jobs and a saved observation.

Helios initial seed found an existing legacy parser limitation: tomorrow's HTML
repertoire returned zero rows despite actual screenings. Server-only schedule
collection now uses public screening and date-scoped movie APIs, validating exact
cinema/date and joining movie IDs for titles. Legacy site remains unchanged.
Initial partial seed is retained in audit; rerun both dates with corrected fetch.
271 full-suite tests passed before this schedule bridge; schedule regression and
focused collector tests, lint and typing passed for the bridge.

Helios final VPS verification: release884c229. Corrected refresh complete, 2/2
accepted scopes: 36 today (18 upcoming), 33 tomorrow. SQLite has four successful
scheduled observations already, one successful diagnostic and 470 future pending
windows after planning the latest snapshot. Diagnostic 100 dni: Misja Zeus at
16:00: 53 available/5 unavailable/58 total. Scheduled Resident Evil:135/8/143,
Tedi:133/0/133, W sercu dziczy:52/6/58. Worker heartbeat below one second.
Initial partial seed remains audit history; latest refresh is now complete.
Enabled scope:15 venues,30 cinema/date scopes per full refresh. Regular refresh
still fits the existing30-minute budget; observe runtime as scope grows further.


### 2026-10-02 — Multikino Młociny pilot (only venue0040)

Existing schedule adapter works from VPS using httpx. Public booking application
uses anonymous POST /api/microservice/auth/token, then GET showing-session metadata
and GET /booking/Session/0040/{session}/seats. No order creation, selection,
reservation or checkout calls. Guest tokens remain in per-probe cookie jar, cleared
before/after; auth response bodies are never saved/logged. No challenge bypass.
Validate approved Młociny booking URL, numeric session ID, venue and exact aware
screening start. Public app enums: available0/special3/companion7; sold1/9/11;
reserved4/8/10; notBookable12. Reject unknown states and duplicate coordinates.
Sofas expand their explicit physical-seat group, deduplicated with consistent state.
Persist sold/reserved/blocked counts separately in diagnostics. Main unavailable
includes all three; public sold labels do not establish finalized paid transactions.
Explicit isBookingClosed is sales_unavailable; missing/HTTP errors not sold-out.
Only bounded approved error fields are saved; no arbitrary auth/session JSON.
Dedicated chain queue,5-second spacing,60-second retry budget, existing backoff,
alerts,recovery,health,backups. Historical offsets plusT-5/T0/T+5 cutoff experiment.
Live W sercu dziczy October2 22:00 session111494:76 available/4 unavailable/80,
all four unavailable provider-labelled sold. Rolling Loud22:10 seat map60places.
Only Młociny enabled; other Multikino venues await a full-day operational review.
Next: deploy, seed today/tomorrow and verify durable scheduled observations.

Młociny VPS rollout verified: release35bc180; scoped refresh complete2/2 dates,
24 screeningsOctober2 and48 October3. SQLite contains669 scheduled pending
windows and a successful diagnostic for Lalka, event109056:92 available,
54 unavailable,146capacity, all unavailable provider-labelled sold. Worker active
with fresh heartbeat. First pending automatic windowOctober2 16:00Warsaw.
All280 tests passed; lint, typing and secret scan passed. Enabled scope16venues,
32 cinema/date scopes per regular refresh; other four Multikinos remain disabled.
Review a day's scheduled results and Cloudflare/rate-limit behavior before expansion.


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

Live local verification: Podgladacz matched TMDB11167 using original title, Michael
Powell and four cast overlaps; 1957 source year retained alongside 1960 release
year with explicit conflict. Current upcoming-today review:50 film groups,42
with metadata,8 unresolved,0 missing posters. This is a changing daily sample,
not a guarantee of full catalogue coverage.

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

Cached unexpired provider sources also remain usable if repertoire discovery
fails; Multikino film-ID checks still apply to reuse. Source URLs are deduplicated
with fresh results taking precedence. Latest full suite:365passed; focused cache/
provider and TMDB tests passed after this reuse addition. Existing server typing
and secret scan pass. Further provider-specific readers and VPS deployment remain
explicit follow-up work.


### 2026-10-07 — Full stored 14-day enrichment benchmark

Read-only export of latest VPS snapshot generated14:44:57CEST, datesOctober7-20
inclusive:5623screenings,23venues. Ran provider-first enrichment on all rows in
separate outputs/poster-review-14days; kept the today-only gallery unchanged.
180review cards; one duplicate merged through shared movie-page/TMDB identity,
leaving179conservative movie/event groups.110complete(61.5%),23partial(12.8%),
46unenriched(25.7%). Completeness requires director/runtime/genre/cast; description
optional. Full metadata covers5125screenings(91.1%); partial418; none80. At least
partial metadata covers98.6%of screenings.11groups lack any poster.

Do NOT treat179as verified unique underlying films: event labels such as
Przedpremiera:Primetime, senior-programme prefixes and Lalka|Kinoteka dla Rodzicow
still produce distinct unresolved groups.46misses mostly have few screenings,
with programme labels, concert/short-film events, translated/malformed titles.
Next matching improvement: source-backed programme-title extraction and identity
sharing, preserving original screening labels; no blind substring stripping or
collapsing Lalka(ale to horror) into ordinary Lalka. Separate events with no single
film identity from ordinary film enrichment coverage.

Detailed partial/missing lists in coverage-summary.md, machine-readable evidence
in coverage-summary.json and optional full gallery index.html. Local evaluation
only: no live fetch, schedule, seat-worker or notification configuration changed.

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

### 2026-10-07 — Production film storage and hourly worker

Implemented migration0012_film_metadata: durable/provisional film identities,
source evidence, immutable snapshot/ordinal film links and auditable worker runs.
Separate paced worker processes up to40title groups hourly; network work occurs
outside production transactions, publication writes at most50links per batch.
Accepted metadata fields only; provider-specific runtime/release dates remain
scoped, original schedule/seat data unchanged. Cached source reads, ambiguity and
missing fields remain visible. Enrichment failure/stuck/stale/key configuration
conditions are included in pilot status and existing failure/recovery alerts.

Validation: final full suite369passed, lint, existing server typing and secret
scan passed. New managed backup includes3306metadata links; full integrity and
foreign-key validation passed. Installed package sources match the final wheel.
Deployed and verified on the VPS: first batch3302screening links/39film groups;
cached corrected run3298links/39groups,71source pages total. The service completed
with no technical run failure; source warnings include one City403, two rejected
page matches and nine uncertain TMDB identities. Hourly timer enabled; worker
heartbeat fresh,99.1%seat coverage,no overdue jobs or current service issues.
Maintenance lasted11seconds; rollback package and consistent pre-migration DB
retained. See docs/film-enrichment.md.
Next after live verification: database-backed API film metadata/availability, then
mobile-friendly frontend. Additional matching refinements are not a release gate.

### October 10 — storage repair verification

Final full suite373passed; server typing/lint/secret scan passed. Reviewed snapshot ceiling
512MiB is independent of the retained2GiB cloud stop. Explicit budget error types
replace generic ValueError alerts. A256MiB warning explains database versus disk
capacity separately. Newly verified compacted cloud backup stores about111MiB
including retained history. Local rollback copies deliberately remain protected;
local totals can temporarily rise despite smaller new managed backups.

Post-deployment verification: offsite statusOK, recovery alert resolved and delivered
without delivery error. New shared-format enrichment run completed (45screening
links/36groups). Worker heartbeat<1s,99.3%coverage,no overdue checks. DB153.3MiB
as collection continued; cloud110.6MiB,local backups1231.6MiB including protected
rollback copies,disk free31.0GiB. Separate existing cinema incidents remain outside
this storage repair. Final wheel/source equality verified.

### October 10 — DNS resilience deployed; network interruption recovered

Confirmed intermittent DNS failures affecting Kinoteka/Kultura; Kultura failed
on configured OVH DNS while independent resolvers succeeded. Deployed a persistent
resolved public routing drop-in plus a DNS-only boot unit using 1.1.1.1/9.9.9.9.
No application/retry/scheduling change. A networkd override/reload attempted during
remediation dropped IPv4 for about2.5minutes; recovered through IPv6, removed the
override and restored the original DHCP configuration. Normal IPv4 SSH works.
Nine network-error attempts occurred during the interruption; no missed job deadline
within that interval. Independent external heartbeat subsequently acknowledged HTTP200.

Worker heartbeat fresh; verified HTTPS and read-only production seat probes for
Kinoteka/Kultura succeeded. Historical observations/incidents remain unchanged;
watch subsequent scheduled checks for recovery. DNS boot unit verified; reboot
not performed. Avoid networking reloads for DNS-only work. See docs/seat-pilot.md.
