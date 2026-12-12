# Screening ticket prices



Implemented December 3,2026. Schema0023 adds a latest-value quote and durable job

per exact cinema/booking identity/start,provider request budgets,and a worker

heartbeat. Existing screening snapshots and seat histories retain their formats.

Public screenings and grouped movies gain a ticket_price object. The prototype

renders it beside each screening; the original GitHub Pages build is unchanged.



## Collection and load



The cinema-ticket-prices timer follows the latest committed programme,including

new fourteen-day horizon publications. It inserts only approved booking identities

for all24 researched venues. Cinema City uses an explicit estimated adult-price
fallback (see December3 update below), not a proven cheapest-ticket category. The initial queue

contains approximately 3,000 screenings. The next two days have priority; farther

prices backfill gradually. Price failures do not delay schedule publication.



Each poll claims at most one job per price provider with a durable minimum 60-second

gap. Up to three different providers run concurrently; overlapping polls use flock.

Every network request has an 8-second timeout. Provider I/O happens outside SQLite

transactions. Quote persistence uses short writes. No polling occurs on visitor

page loads. Authenticated anonymous Multikino guest sessions are temporary; no

seats,orders or payment operations are submitted. REST seat IDs are read-only

inputs to tariff GETs,not selected/held seats.



Helios refreshes after 6 hours because lead-time changes are published. Other

upcoming quotes refresh daily within two days of the start,and every three days

farther away. Price validity uses the same limits and becomes unknown when expired.

Confirmed availability can support a from-price for at most 15 minutes; afterwards

it becomes a normal-tariff quote. Completed screenings display no current price.

Older quote/job records are removed after 30 days; this is latest-price storage,

not an unlimited event-price history.



## Eligibility and display



Target: one adult without membership,discount eligibility,voucher,coupon,group

purchase or multi-ticket bundle. Known general-public promotions such as Film Dnia

qualify. Restriction labels take precedence over normal. Unknown offer names

never become an unrestricted bargain by default.



- kind=from: priced available single seats,complete understood category evidence,

  and a verified ticket amount excluding the online fee. Numbered Bilety24 maps currently provide this.

- kind=normal: a confirmed unrestricted adult tariff,without claiming a proven

  market minimum. REST tickets currently sample a seat's tariff,not all hall zones.

- kind=unknown: no collected/eligible price,unsupported flow,expired quote or

  explicit unavailability. Unknown never becomes zero.



Money is stored in integer grosz. Main amount_grosz is the verified ticket price,
excluding internet booking fees. online_fee_grosz is a separate add-on;
online_total_grosz retains the online total. fees_included stays false for the
main price. Required hall/format supplements stay in the ticket amount: a Helios
34.90 base + 10.00 Dream + 1.50 internet quote displays 44.90 + 1.50 online.
REST extraFees must reconcile exactly; Bilety24 uses its explicit commission split.
A raw online tariff with no verified split stays unknown rather than being
misrepresented as a box-office price. This also applies to older cached quotes
until they are recollected. No fee is assumed to be zero when it is unknown.
Category name, zone and observation time accompany the price.

Multikino reads the seat map

and excludes occupied zones,sofas,card offers and packages; fee-field arithmetic

has not been verified,so it conservatively publishes a marked normal/base quote,

not a proven cheapest all-in from-price. This limitation is intentional.



MSI uses the actual price element,not numbers embedded in names such as NORMALNY26.

Bilety24 numbered maps expose ticket price and operator commission separately.

Amondo headline minimum includes concessions and is never used instead of named

adult categories. Special shows and holidays follow booking prices,not hardcoded

weekday rules. Unavailable price lookup is not proof of a sold-out screening.



## Reliability and operation



Failed refreshes retain the last good tariff while it is valid,but cannot keep a

cheapest-from assertion. Per-film retries back off from 30 minutes to 24 hours.

Repeated transport errors open a bounded provider circuit;403/429 pauses for at

least 24 hours and honours Retry-After. Parser failures do not stop unrelated venues.

The worker heartbeat,provider pauses and repeated parser failures appear in

cinema-pilot-health/status and the existing alert channel,with booking links and

fixed failure reasons. Pending backfill/unsupported offers are not outage alerts.



Service is gated by /var/lib/cinema-pilot/ticket-prices-enabled. Inspect:



```sh

sudo systemctl status cinema-ticket-prices.timer cinema-ticket-prices.service

sudo journalctl -u cinema-ticket-prices.service -n 30 --no-pager

sudo cinema-pilot-health

```



The guarded updater includes the new service/timer among units it drains before

schema/package updates. No in-progress schedule fetch is terminated for deployment.



Validation: full 659-test suite passed,then the final additional Multikino test

passed in the 30-test price suite. Strict typing over 82 server files,configured

lint and JavaScript syntax checks passed. Production-copy migration preserved

screenings,seat jobs,seat observations,ratings and descriptions;integrity passed.

Live rehearsals sampled all price-provider groups,and Tęcza's corrected direct

booking flow returned Normalny Tydzień25.00. See the December 3 operations evidence.





Deployment verification December 3 at 13:05 Warsaw: schema 0023 active,price timer

and API/seat services active,installed wheel matched local sources. The normal

price worker saved 51 valid screening quotes across its first polls,including two

Elektronik quotes. Price health was ok with no active provider pauses or repeated

parser failures. One historical Muranów failure came from an explicit online

sales cutoff; subsequent code treats that message as unavailable,not invalid.

The migration rehearsal copy was removed after verification. Legacy public-site

publication and seat scheduling remain independent. Cache/backfill numbers change

as screenings start and new polls finish; these are observation-time examples.



API resource check: concurrent full-prototype and tariff verification requests
exceeded the old256MiB API-only cgroup limit once. systemd restarted the API;
schedule/seat workers were not stopped. The host still had about3GiB available.
The persisted API MemoryMax is now512MiB. A repeat concurrent movie-page request
(4.8MB,5.68s) and screening request(0.29MB,0.41s) both succeeded;measured peak was
246MiB and the restart counter did not increase. This is measured small-concurrency
validation,not an unlimited load guarantee.

Full-prototype refresh also completed under the new cap:peak261MiB,no additional
restarts. Browser verification showed all three actual API-backed states:Od22.00
for Elektronik,Normalny25.00 with a fee-uncertainty footnote for Tęcza,and Sprawdź
cenę for an uncollected Amondo screening. The local snapshot was refreshed and
asset version changed so browsers load the new code. Post-update backup completed.


## December 3 manual verification and remaining readers

User checked exact linked bookings: Arkadia 35.90, Bemowo 34.90, Mokotów 35.90,
Promenada 35.90, Północna 34.90, Janki 35.90, Sadyba IMAX 44.90 PLN.
Each had a separate 2.20 PLN online service fee. Ujazdowski normal 20.00;
reduced 18.00 and viewer-card 14.00/12.00 do not qualify. Family Normalny is
excluded despite containing the word Normalny. These are sample observations,
not permanent venue prices. See price-user-confirmations.json for booking identities.

Cinema City presentation 1843308 returned locationId 1096, Białołęka,
ul. Światowida 17: Galeria Północna, not Bemowo. The user saw a different UI heading;
its cause is unconfirmed. The seat collector now verifies presentation.locationId
against the scheduled cinema before requesting any seat map. venueId is a hall ID
and must never substitute for locationId.

Manual checks establish category semantics, not an automated category endpoint.
Cinema City still supplies only unlabelled ranges to our verified reader;
Ujazdowski now has a verified initial-form session transition and exact screening/price validation; Cinema City remains unknown.
Other readers still collect their raw adult tariffs, but without an explicit
fee split those quotes no longer become a headline ticket-only price. Follow-up:
verify fee components for MSI, unnumbered Bilety24, Multikino, Amondo, Muranów
and Iluzjon before restoring their ticket-only display.


Ujazdowski follow-up: preserving the original returnlink, same-session hidden
framework fields, nonzero viewport dimensions and browser page headers reproduced
the 18:30/13076 ticket table. Only initial framework state is POSTed; ticket
quantity controls and cart/payment actions are never submitted. A one-ticket
option must match the displayed normal amount and exact screening time. The
observed 20.00 is the ticket price; additional online fees remain unknown, not zero.
Missing/non-booking detail-page links stay unknown. Its separate 60-second
provider budget follows the existing paced queue, no browser automation required.


Deployment verification: reviewed compatible wheel installed without schema change;
20.37-second guarded maintenance window, history counts preserved and services/timers
restored. Automatic queue persisted Ujazdowski20.00, Kinoteka30.00+1.50 and
Helios32.90+1.50. Five existing numbered Bilety24 quotes already contained explicit
base/commission amounts and were upgraded losslessly without additional requests.
The worker was replanned to include Ujazdowski. Original seat/screening history and
legacy GitHub Pages publishing remain unchanged.


## December 3 — Cinema City range-based adult-price estimates

The user approved interpreting a screening's highest returned price as its normal
adult tariff. The implemented fallback validates event, cinema and start time,
then reads exactly one priceLevels item for ticketGroupId1/Miejsca dostępne and
showPrice=true. Main ticket=maxPrice-220grosz; online_fee_grosz=220 is separate.
It returns kind=estimated, reason=inferred_adult_from_screening_range. Prototype
says Normalny: ok. and explains the inference in expanded details. It never claims
cheapest-price proof. Hidden prices, multiple/unrecognized price groups and closed
sale responses stay unknown; identity mismatch is rejected. Exact category-label
extraction remains a possible later improvement, no longer a blocker to City prices.

Evidence: all seven user-reviewed examples matched this arithmetic. Read-only
Dec9 presentation checks additionally returned:
- Arkadia1848059, ordinary2D:23.10–23.10 =>20.90+2.20online.
- Arkadia1852303,4DX:49.10–53.10 =>50.90+2.20online.
- Sadyba1852067,IMAX:43.10–47.10 =>44.90+2.20online.
These are observations for the given events, not permanent stored venue tariffs.

Primary references checked2026-12-03:
- https://www.cinema-city.pl/static/pl/pl/kinowa-sroda
- https://www.cinema-city.pl/static/pl/pl/regulamin-zakupu-internet
- Arkadia-linked official tariff: https://www.cinema-city.pl/magnoliaPublic/dam/jcr:e06cbb8c-ee38-423b-8418-800d21f59907
Kinowa Środa starts20.90, excludes holiday Wednesdays and IMAX/4DX/ScreenX;
special events may differ. The exact event range already reflects Wednesday
pricing, so the collector does not hardcode a weekday rate or holiday calendar.
The current official internet fee is2.20; future policy changes require reviewing
this inference. Other mandatory extras such as new3Dglasses are not inferred.

All seven venues share a60-second persisted price-provider budget, one lightweight
presentation GET per screening, no seat/cart requests. Daily near-date refresh and
14-day gradual backfill follow the existing queue. First14production observations
succeeded without provider errors at verification. Tests69passed; typing and lint
passed. API/worker/timer active after guarded deployment; no schema change.


Remaining-provider discovery (research only): see
[ticket-fee-discovery-2026-12-03.md](ticket-fee-discovery-2026-12-03.md).
Fresh samples and published tariffs support separating known ticket amounts from
unknown online add-ons for multiple sources. Three targeted manual verifications
remain: Wisła, unnumbered Luna/Bilety24 and Kultura. No new parser changes were
deployed during that discovery pass; their existing display gate is still active.


## Verified provider-fee update deployed

User checkout confirmations resolved the requested Wisła/Luna/Kultura samples.
See ticket-fee-discovery-2026-12-03.md for the bounded mapping rules. Known nominal
amounts now display even when an online surcharge is unknown. Multikino uses the
actual returned fee; legacy rows without that field await normal refresh. Luna's
verified27=>25+2 price point is venue/category-specific and labelled estimated
for other bookings; no universal2PLN fee is assumed for other totals/Bilety24 venues.
Kultura's confirmed weekday22 quote has zero extra fee; other categories keep
unknown surcharge unless separately established. Wisła derives its per-offer fee
from the strict nominal NORMALNY-number label and actual returned total.

Guarded update26.12seconds; historical counts unchanged.689tests passed; typing,
lint and JavaScript syntax passed.557existing quote records were reclassified
with compare-and-swap writes in batches of25, no network requests and original
lookup timestamps retained. The API preview confirms the three reviewed splits.
Managed backup succeeded after deployment; collector timers and API remain active.


## December 4 reliability repairs

Kinoteka general-admission screenings use the read-only `/ga/tickets` route;
numbered screenings keep the existing seat-based route. Explicit WATCH DOCS adult
tariffs are accepted, concessions excluded. Explicitly verified zero-price offers
are supported; missing amounts never imply free entry.

Iluzjon can fall back from a broken film detail page to the official booking
repertoire. Only an actual published booking link matching the film-page slug and
exact screening timestamp is accepted. Access-denied/rate-limit responses do not
trigger this fallback.

Price queue refreshes due earlier screenings before later first-time lookups.
Existing request budgets are unchanged. Individual HTTP400/404 responses do not
pause an entire provider. A transient circuit requires at least three distinct
failed events within15minutes and no successful control in that interval;
HTTP403/429 still pauses immediately and respects Retry-After.

Price alerts include affected booking URLs/reasons and distinguish optional price
collection from schedule/seat collection. Historical failed attempts are not
rewritten as successful; only actual subsequent fetches update a quote.


## December 9 freshness and availability repairs

Price display expiry and queue refresh now share an absolute freshness boundary.
Ordinary quotes expire after at most three days, tightened to one day as the
screening approaches; the boundary itself is included in this calculation. Helios
keeps its six-hour expiry. Successful lookups schedule refresh one hour before
expiry. Each poll also reconciles older successful quotes in batches of25 writes.
In-flight leases, failed-job backoff, provider cooldowns and the one-minute shared
provider request budget remain protected. Stale data are not relabelled fresh.

Health/status include next24h scheduled/displayable/expired quote counts. Three
verified quotes expired for over30minutes trigger a freshness warning even if
the worker is active. Missing fee splits and deliberately unavailable bookings
remain unknown rather than being counted as expired actionable quotes.

Muranów explicit no-places/sales-ended pages are classified sales_unavailable.
Amondo missing exact booking event is listing_absent; multiple matching events
remain invalid_data. These states hide old quotes and use the normal paced check
interval, never another date's price, zero seats, or an invented sold-out count.
