# Live preview review · December 13, 2026

## What a visitor sees

The [local preview](../prototype/README.md) opens on Warsaw today and advances to the next listed day if today's confirmed shows have finished. A dated local copy can appear while a live request is in flight. Changing days requests that day alone. All dates and film-wide searches request the week. The preview groups each response against one publication and grouping revision. A failed refresh keeps the last view and its timestamp. The public site and VPS code are unchanged.

Two local Chromium runs on Windows used the loopback SSH bridge. Times start at navigation and end when the first booking link exists in the results. External artwork and embeds were blocked in the benchmark. These are individual samples, with no staging or mobile network simulation.

| Observation | Run 1 | Run 2 |
| --- | ---: | ---: |
| Cold, saved day usable | 416 ms | 206 ms |
| Cold, live day replaces saved day | 6.39 s | 6.87 s |
| Warm, browser-cached live day usable | 117 ms | 117 ms |
| Week live request | 13.97 s | 14.89 s |
| Local search including layout, six edits per run | 1.8–9.5 ms | 2.7–17.9 ms |

Cold data bodies totaled about 479 KB before artwork (235 KB saved day including stored scores, 202 KB live day, 42 KB discovery). The week cost another 646 KB saved and 611 KB live. The 60-second private browser cache eliminates the live programme transfer on a warm visit. Reloading still reads the local fallback. The day contained 146 groups and 752 screenings before hiding started shows.

**Remaining performance work.** Without a saved copy users wait over six seconds for fresh results. Measure direct API time per page and total requests on staging before choosing a server-side day endpoint or cache. Check the two-second cold and one-second warm targets with artwork enabled. Desktop 1440 × 960 and phone 390 × 844 captures used missing artwork. At phone width discovery pushes screening times below the first viewport. Bring programme controls and showtimes forward in Phase D.

## Booking and price checks

The live rendering check matched all 678 upcoming verified screenings in the second run to the stored URL and start time across 15 hosts. This validates the handoff within the preview. External pages, redirects and payment flows were not exercised. Check a representative destination per provider before release, including a changed schedule and a closed sale.

The December 13–19 export at 10:18 CET contained 3,996 screenings. There were 3,844 direct links, 30 detail links, three repertoire links and 119 links classified as unknown. Every direct link had an HTTP(S) URL. The preview labels indirect links as cinema pages. Only 756 rows had observed seat counts. Luna had 13 booking-only observations and Elektronik had two. Future rows outside an observation window cannot establish a provider's tracking capability.

There were 1,657 standard and 1,122 estimated prices, 533 stale and 684 other unknown quotes. There were 2,517 positive online fees, 18 explicit zero fees and 1,461 unspecified fees. The preview suppresses expired quote details. Free admission and unavailable sales were exercised with fixtures because the sample contained neither. Estimated Cinema City and Luna prices remain labelled as estimates.

## Coverage by cinema

The first eight numbers count film groups, including provisional identities. A group can appear at multiple cinemas. Year means production year. Score counts non-stale, non-null TMDB averages. PL counts Polish Filmweb descriptions. The last four numbers count screenings. Standard and estimated refer to stored price classifications. Hosts include indirect destinations.

| Cinema | Groups | Director | Genre | Year | TMDB ID | Score | PL | Poster | Shows | Direct | Standard | Estimated | Hosts |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| All venues, distinct groups | 302 | 152 | 160 | 54 | 119 | 104 | 98 | 281 | 3996 | 3844 | 1657 | 1122 | 15 hosts |
| Kinoteka | 47 | 31 | 31 | 5 | 23 | 20 | 21 | 47 | 181 | 181 | 90 | 0 | bilety.kinoteka.pl |
| Novekino Wisła | 39 | 20 | 21 | 7 | 18 | 15 | 16 | 39 | 83 | 83 | 54 | 0 | wisla.novekino.pl |
| Novekino Atlantic | 17 | 11 | 12 | 4 | 11 | 11 | 9 | 17 | 79 | 79 | 71 | 0 | atlantic.novekino.pl |
| Kino Kultura | 21 | 17 | 17 | 3 | 16 | 14 | 14 | 21 | 40 | 40 | 27 | 0 | rezerwacja.kinokultura.pl |
| Kino Elektronik | 10 | 9 | 7 | 3 | 5 | 5 | 3 | 10 | 18 | 18 | 7 | 0 | kinoelektronik.pl |
| Kino Luna | 29 | 17 | 17 | 8 | 15 | 13 | 12 | 29 | 67 | 65 | 0 | 22 | kinoluna.bilety24.pl |
| Helios Blue City | 26 | 21 | 21 | 4 | 18 | 15 | 15 | 22 | 205 | 205 | 169 | 0 | bilety.helios.pl |
| Multikino Młociny | 34 | 28 | 29 | 4 | 22 | 20 | 19 | 34 | 254 | 254 | 245 | 0 | www.multikino.pl |
| Multikino Złote Tarasy | 30 | 25 | 26 | 2 | 18 | 18 | 15 | 30 | 207 | 207 | 199 | 0 | www.multikino.pl |
| Multikino Targówek | 36 | 30 | 32 | 4 | 23 | 21 | 20 | 36 | 322 | 322 | 314 | 0 | www.multikino.pl |
| Multikino Wola Park | 27 | 23 | 23 | 3 | 18 | 16 | 15 | 27 | 154 | 154 | 149 | 0 | www.multikino.pl |
| Multikino Reduta | 30 | 24 | 24 | 3 | 19 | 17 | 16 | 30 | 176 | 176 | 170 | 0 | www.multikino.pl |
| Kino Amondo | 39 | 32 | 30 | 4 | 27 | 27 | 24 | 32 | 39 | 39 | 39 | 0 | biletomat.pl / kicket.com |
| Cinema City Arkadia | 46 | 39 | 41 | 9 | 34 | 30 | 28 | 46 | 417 | 417 | 0 | 227 | tickets.cinema-city.pl |
| Cinema City Bemowo | 40 | 32 | 34 | 7 | 26 | 23 | 22 | 40 | 290 | 290 | 0 | 158 | tickets.cinema-city.pl |
| Cinema City Sadyba (only IMAX) | 6 | 3 | 3 | 0 | 2 | 2 | 2 | 6 | 29 | 29 | 0 | 8 | tickets.cinema-city.pl |
| Cinema City Galeria Mokotów | 39 | 32 | 33 | 8 | 27 | 26 | 23 | 39 | 379 | 379 | 0 | 208 | tickets.cinema-city.pl |
| Cinema City Promenada | 42 | 34 | 36 | 8 | 29 | 25 | 24 | 42 | 339 | 339 | 0 | 187 | tickets.cinema-city.pl |
| Cinema City Galeria Północna (Białołęka) | 38 | 30 | 32 | 5 | 26 | 23 | 22 | 38 | 295 | 295 | 0 | 160 | tickets.cinema-city.pl |
| Cinema City Janki | 34 | 28 | 29 | 6 | 23 | 21 | 18 | 34 | 272 | 272 | 0 | 152 | tickets.cinema-city.pl |
| Kinomuranów | 34 | 34 | 28 | 33 | 27 | 23 | 21 | 29 | 79 | 0 | 66 | 0 | kinomuranow.pl |
| Kino Iluzjon | 21 | 18 | 16 | 16 | 16 | 15 | 12 | 18 | 33 | 0 | 27 | 0 | www.iluzjon.fn.org.pl |
| Kino Ujazdowski | 6 | 4 | 4 | 2 | 4 | 4 | 2 | 4 | 14 | 0 | 12 | 0 | bilety.u-jazdowski.pl |
| Kino Tęcza | 14 | 10 | 12 | 6 | 5 | 3 | 3 | 14 | 24 | 0 | 18 | 0 | bilety.kinotecza.pl |

## Saved searches and identity review

Only 54 groups expose production year. Adding a required year range would exclude most groups pending enrichment. At Tęcza, 10 of 14 groups have credits but only three have a usable TMDB score. Keep each condition optional and show the unknown count. Use existing scores only. Match the two Coen credits independently. Preserve raw credits and genre text while designing person and genre matching.

Review 183 provisional groups, 21 missing posters and 204 groups without Polish descriptions. Fifteen case-insensitive titles repeat, including seven Dune re-release groups and eleven André Rieu groups. TMDB IDs 51857 and 1003596 appear in three and two groups respectively. Check edition, language and event context before merging anything. A repeated title alone cannot establish identity.
