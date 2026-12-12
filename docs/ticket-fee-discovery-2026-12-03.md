# Ticket / internet-fee discovery — December 3, 2026

Research only: no production price-parser changes or queue policy changes in this
pass. Read current public booking/tariff pages and existing source data; no seats
or tickets were added to carts and no orders/payment requests were submitted.
Captured anonymous page/API evidence remains in the private VPS research folder
`/home/ubuntu/fee-discovery-dec3`. These are sample screenings, not fixed tariffs.

## Findings and implementation follow-up

| System | Evidence | Conclusion / remaining work |
|---|---|---|
| All five Multikinos | Current Młociny ticket API returns `priceInCents=2190` and `feePriceInCents=300` for an available Lux Super Promo ticket; another available Lux ticket is4290/300. Published chain tariffs explicitly decompose online prices into ticket + service fee. | Can split using the returned fee rather than a fixed guessed amount:18.90+3.00 or39.90+3.00 in this sample. Retain the existing eligibility, zone and available-seat checks. No manual check required for the proposed field mapping. Do not promise that an online promotion has an identical box-office fare. |
| Atlantic | Violetta Villas, Dec4 10:00, event49173: normal weekend30.00. Current official tariff image gives Friday–Sunday normal30; Tuesday/Thursday26. | Sample booking amount matches nominal ticket fare. Display ticket amount with internet fee unknown until its exact add-on is established; do not hide the known ticket amount or assume zero fee. |
| Tęcza | Postój, Dec4 14:00, event134: normal weekday25.00. Official tariff posted Nov30 says Mon–Fri25, weekend30, with special/general-public Wednesday offers. | Sample ticket amount confirmed; exact service fee unresolved. Read the actual screening tariff, not a calendar-only fixed price. |
| Amondo | Strefa interesów, Dec4 12:00, event364961: named normal weekend26.00. Official ticket page says weekend normal26 and internet service charge added per ticket. |26.00 is the ticket amount; do not treat it as an inseparable online total. Fee can remain unknown independently. Do not use the21.00 concession headline. |
| Muranów | Najlepsza owsianka na świecie, Dec4 13:30, booking29914: normal28.00. Official tariff says Friday before17:00 normal28, after17:00 normal30. | Sample nominal ticket confirmed; exact internet add-on unverified. Special screenings may have their own tariffs. |
| Iluzjon | Odwilż, Dec4 16:45: normal25.00; returned HTML has a2500 single-ticket price. Official FINA programme material also explicitly quotes25 nominal film tickets. | Ticket amount is readable. A2% service-fee string exists in shared UI translations, but translations alone do not prove that this screening is charged2%. Keep exact fee unknown until active configuration/summary is verified. |
| Wisła | Friday normal ticket label says `NORMALNY 30`, actual price element31.40. Official tariff image says Friday–Sunday normal30. Earlier Thursday sample had label26 and actual26.85. | Needs confirmation of actual base/fee breakdown; a single fixed fee is not supported. Do not merely copy numbers from ticket names or subtract one constant across bookings. |
| Luna / unnumbered Bilety24 | Named normal27.00 returned for Dec4. Official cinema tariff page explicitly says operator commission is added online. Ticket-only / commission fields exist in basket-rendering code, but the inspected initial unnumbered response does not provide the explicit variant base that numbered Elektronik maps expose. | Need a one-ticket summary check or a verified read-only source for the nominal amount. Do not create cart entries automatically merely to discover the fee. The same issue can affect unnumbered Elektronik events. |
| Kultura | Returned normal weekday22.00 for Dec4 events; no explicit base/commission separation in inspected booking response. Public booking regulations linked from the current site do not establish this sample's fee split. | One normal-ticket summary check needed. Do not infer a zero fee from the lack of a fee line on the first page. |

## Manual checks requested (all December 4, Warsaw time)

| Venue / screening | Booking | Returned amount | What to establish |
|---|---|---|---|
| Wisła — Asteriks i Obeliks: Królestwo Nubii,16:20 | https://wisla.novekino.pl/MSI/OrderTickets.aspx?event_id=115795&typetran=0 |31.40; label NORMALNY30 | Is the nominal fare30 and fee1.40, or does the summary say otherwise? Is any fee per ticket or per order? |
| Luna — Tierra Viva,16:30 | https://kinoluna.bilety24.pl/kup-bilety/?id=1029181 |27.00 | Does this already include Bilety24 commission? What nominal fare / separate fee does one normal ticket show? |
| Kultura — Sekrety i kłamstwa,17:45, Rejs | https://rezerwacja.kinokultura.pl/MSI/OrderTickets.aspx?event_id=53916&typetran=0 |22.00 | Does22 remain the ticket amount? Is any fee added later, per ticket or per order? |

Stop before payment or any personal-data requirement. No purchase is needed. If a
temporary seat/ticket hold is created during the user's check, remove it afterwards.

## Primary sources

- Atlantic tariff: https://www.novekino.pl/kina/atlantic/cennik.php
- Atlantic current image: https://www.novekino.pl/kina/atlantic/foto/cennik%20lipiec%202.png
- Wisła tariff: https://www.novekino.pl/kina/wisla/cennik.php
- Wisła current image: https://www.novekino.pl/kina/wisla/foto/CENNIK%20(6).png
- Tęcza: https://kinotecza.pl/cennik/ and https://kinotecza.pl/cennik-biletow/
- Amondo: https://kinoamondo.pl/bilety/
- Muranów: https://kinomuranow.pl/bilety/
- Luna: https://kinoluna.waw.pl/cennik/
- Current Multikino chain tariff with explicit3.00 breakdown (Katowice; supports common field semantics, not Młociny's venue-specific fare): https://www.multikino.pl/-/media/multikino/pricing-pdf/19_10/katowice.pdf?rev=f117883f1cd7485ba55c2e8e0fc575fb
- Młociny older tariff proves inclusive-price convention but has an older2.50 fee, so do not hardcode it: https://www.multikino.pl/-/media/multikino/pricing-pdf/29_05/warszawa-mlociny.pdf?rev=35adb015737c4fd8b4e162abd5f033e2
- Iluzjon live booking: https://bilety.kinoiluzjon.pl/kup-bilet/odwilz-2026-12-04-16-45

Known ticket price and unknown online surcharge must be separate states. A
provider-specific verified ticket field should not be hidden merely because its
online surcharge is missing. This discovery still requires a subsequent parser
update and verification; it has not silently changed the live price display.


## User checkout verification received

The user confirmed the three requested bookings:
- Wisła event115795: NORMALNY30 nominal30.00 + Opłata Internetowa1.40;
  the seat-map hover31.40 includes the fee.
- Luna event1029181: displayed27.00; cart explicitly says tickets25.00,
  service fee2.00.
- Kultura event53916:22.00 at checkout, no separate/additional fee observed.

Implementation uses Wisła's strict numeric normal-ticket label for nominal value
and actual displayed total minus that nominal for each fee. This is venue-specific,
not a global MSI rule and not a fixed fee. Unparseable/contradictory labels stay
unresolved. Luna's reviewed NORMALNY27 price point maps25+2 only for Luna;
other Luna prices and unnumbered Elektronik do not inherit a2PLN assumption.
Other Luna bookings using the same reviewed price point are labelled estimated.
Direct structured base/commission evidence always takes precedence.
Kultura's reviewed Normalny tydzień22 point records fee0; other fare categories
may display a known nominal amount with the online fee left unknown.

Verified nominal tariffs for Atlantic/Tęcza/Amondo/Muranów/Iluzjon are independent
of whether the fee is known. Multikino uses the returned feePriceInCents to split
its inclusive price, without a fixed fee constant. Legacy Multikino quotes lacking
the fee remain unresolved until their ordinary paced refresh returns the field.
Existing cached quotes can be reclassified from their saved evidence without
new website requests; original lookup times are retained.
