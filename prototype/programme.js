"use strict";

const $ = id => document.getElementById(id);
const text = value => String(value ?? "").replace(/[&<>"']/g, character => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);
const safeUrl = (value, protocols = ["https:", "http:"]) => {
    try {
        const url = new URL(value);
        return protocols.includes(url.protocol) && !url.username && !url.password ? url.href : "";
    } catch {
        return "";
    }
};
const normalize = value => String(value ?? "").toLocaleLowerCase("pl").normalize("NFD")
    .replace(/\p{M}/gu, "").replaceAll("ł", "l").replace(/[^a-z0-9]+/g, " ").trim();
const dateKey = new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Warsaw" });
const time = new Intl.DateTimeFormat("pl", { timeZone: "Europe/Warsaw", hour: "2-digit", minute: "2-digit" });
const stamp = new Intl.DateTimeFormat("pl", { timeZone: "Europe/Warsaw", dateStyle: "medium", timeStyle: "short" });
const labelDate = new Intl.DateTimeFormat("pl", { timeZone: "UTC", weekday: "short", day: "numeric", month: "short" });
const releaseDate = new Intl.DateTimeFormat("pl", { timeZone: "UTC", dateStyle: "long" });
const number = new Intl.NumberFormat("pl");
const money = new Intl.NumberFormat("pl", { style: "currency", currency: "PLN" });
const collator = new Intl.Collator("pl", { numeric: true });
const pageSize = 16;
const shelfLabels = {
    popular: ["Na topie", "7 dni"],
    arrivals: ["Nowe w repertuarze", "Ostatnio dodane"],
    upcoming: ["Zapowiedzi", "Premiery kinowe w ciągu 90 dni"],
};
const alertUrl = document.querySelector(".alert-link").href;
let data;
let day;
let cinemas;
let selectedCinemas;
let selectedFilm = null;
let filtered = [];
let rendered = 0;
const shelfItems = [];
const hasStarted = screening => screening.start <= new Date();
let liveMode = false;

let pendingProgramme = null;
const ratingsFetchedAt = new Map();
const readingDetails = () => $("film-dialog").open || document.querySelector('#results details[open]');

function applyPending() {
    if (readingDetails()) return;
    if (!pendingProgramme) {
        applyDiscovery();
        return;
    }
    applyProgramme(pendingProgramme);
}

async function api(path, query = {}) {
    const response = await fetch(`/api/v1/${path}?${new URLSearchParams(query)}`, {cache:'no-store'});
    if (!response.ok) throw new Error(`Public API: ${response.status}`);
    return response.json();
}

function validRatings(values) {
    return Array.isArray(values) ? values.filter(r => r && Number.isFinite(r.score)
        && [5,10].includes(r.scale_max) && ["tmdb","letterboxd","filmweb"].includes(r.source)) : [];
}

async function freshRatings(identity) {
    if (!liveMode || !Number.isInteger(identity) || Date.now()-(ratingsFetchedAt.get(identity) ?? 0)<300_000) return;
    try {
        const result = await api(`films/${identity}/ratings`);
        if (!Array.isArray(result.ratings)) return;
        data.ratings[identity] = validRatings(result.ratings);
        updateBadges(identity);
        ratingsFetchedAt.set(identity, Date.now());
        return true;
    } catch { /* Keep the last stored ratings if this film is not registered yet. */ }
}

function updateBadges(identity) {
    for (const card of $("results").querySelectorAll(".film-item")) {
        const movie = data.movies[Number(card.querySelector("[data-movie]").dataset.movie)];
        if (!identity || movie.film?.tmdb_id === identity) card.querySelector(".scores").innerHTML = ratingSummary(movie.film);
    }
}

function ratingSummary(film) {
    const ratings = (data.ratings?.[film?.tmdb_id] ?? []).filter(r => r.score != null);
    return ratings.length ? `<div class="rating-badges" aria-label="Oceny filmu">${ratings.map(r =>
        `<span class="rating-badge ${text(r.source)}" title="${text(`${number.format(r.votes ?? 0)} ocen${r.stale ? ' · starszy odczyt' : ''}`)}"><span aria-hidden="true">★</span> ${text({letterboxd:'Letterboxd',filmweb:'Filmweb',tmdb:'TMDB'}[r.source])} <strong>${number.format(Number(r.score.toFixed(1)))}/${r.scale_max}</strong></span>`
    ).join('')}</div>` : '';
}

function poster(url, title) {
    const src = safeUrl(url, ["https:"]);
    const initials = title.trim().split(/\s+/).slice(0, 2).map(word => word[0]).join("");
    return `<span class="poster" aria-hidden="true">${text(initials)}${src
        ? `<img src="${text(src)}" alt="" loading="lazy" decoding="async">` : ""}</span>`;
}

function facts(film, title) {
    if (!film) return "";
    const fields = [
        ["Tytuł oryginalny", film.original_title !== title && film.original_title],
        ["Rok produkcji", film.production_year],
        ["Rok premiery (TMDB)", film.release_year],
        ["Reżyseria", film.director],
        ["Obsada", film.cast],
    ].filter(([, value]) => value);
    const ratings = (data.ratings?.[film.tmdb_id] ?? []).filter(rating => rating.score != null);
    const description = (data.ratings?.[film.tmdb_id] ?? [])
        .find(rating => rating.source === "filmweb")?.description;
    const synopsis = description?.language === "pl" && description.text
        ? `<p class="film-synopsis" lang="pl">${text(description.text)}
            <a class="synopsis-source" href="${text(safeUrl(description.source_url, ["https:"]))}" target="_blank" rel="noopener noreferrer">Filmweb ↗</a></p>` : "";
    const ratingLinks = ratings.map(rating => {
        const name = { tmdb: "TMDB", letterboxd: "Letterboxd", filmweb: "Filmweb" }[rating.source] ?? rating.source;
        const label = `★ ${name} ${number.format(Number(rating.score.toFixed(1)))}/${rating.scale_max}`;
        const url = safeUrl(rating.source_url);
        return `<li>${url ? `<a href="${text(url)}" target="_blank" rel="noopener noreferrer">${label}</a>` : label}
            ${rating.votes == null ? "" : ` <span>${number.format(rating.votes)} ocen${rating.stale ? ' · starszy odczyt' : ''}</span>`}</li>`;
    }).join("");
    const histogram = ratings.find(rating => rating.source === "letterboxd"
        && rating.histogram?.kind === "external_embed");
    let embed = safeUrl(histogram?.histogram.url, ["https:"]);
    const filmUrl = safeUrl(histogram?.source_url, ["https:"]);
    if (filmUrl && new URL(filmUrl).hostname === "letterboxd.com"
        && /^\/film\/[^/]+\/$/.test(new URL(filmUrl).pathname)) {
        embed = `https://embed.letterboxd.com${new URL(filmUrl).pathname}embed-histogram/`;
    }
    const trustedEmbed = embed && new URL(embed).hostname === "embed.letterboxd.com"
        && /^\/(tmdb\/\d+|film\/[^/]+)\/embed-histogram\/$/.test(new URL(embed).pathname);
    const filmweb = ratings.find(rating => rating.source === "filmweb"
        && rating.histogram?.kind === "buckets");
    const buckets = filmweb?.histogram.buckets;
    const validBuckets = Array.isArray(buckets) && buckets.length === 10
        && buckets.every(value => Number.isInteger(value) && value >= 0)
        && buckets.reduce((sum, value) => sum + value, 0) === filmweb.votes;
    const filmwebChart = validBuckets ? `<figure class="filmweb-histogram">
        <figcaption>Filmweb · rozkład ocen</figcaption><div class="rating-bars" role="img"
        aria-label="${text(buckets.map((value, i) => `${i + 1}/10: ${number.format(value)} ocen`).join(', '))}">
        ${buckets.map((value, i) => `<span class="rating-bar-column" title="${i + 1}/10: ${number.format(value)} ocen">
            <span class="rating-bar" style="height:${Math.round(value / Math.max(1, ...buckets) * 90)}px"></span>
            <span>${i + 1}</span></span>`).join('')}</div></figure>` : "";
    return `${synopsis}${fields.length ? `<dl class="film-facts">${fields.map(([label, value]) =>
        `<dt>${label}</dt><dd>${text(value)}</dd>`).join("")}</dl>` : ""}
        ${ratingLinks ? `<ul class="rating-list" aria-label="Oceny">${ratingLinks}</ul>` : ""}
        ${trustedEmbed ? `<div class="rating-histogram"><iframe data-embed="${text(embed)}"
            title="${text(`Rozkład ocen Letterboxd · ${title}`)}" height="185"
            referrerpolicy="no-referrer"></iframe>
            <a class="histogram-link" href="${text(safeUrl(histogram.source_url))}" target="_blank" rel="noopener noreferrer">Letterboxd ↗</a></div>` : ""}${filmwebChart}`;
}

function loadHistograms(container) {
    container.querySelectorAll("iframe[data-embed]").forEach(frame => {
        if (!frame.hasAttribute("src")) frame.src = frame.dataset.embed;
    });
}

function summary(film, screenings = []) {
    const runtimes = [...new Set(screenings.map(s => s.runtime_minutes).filter(Boolean))];
    const runtime = film?.runtime_minutes ? `${film.runtime_minutes} min`
        : runtimes.length === 1 ? `Seans: ${runtimes[0]} min` : '';
    const kind = {short:"Krótki metraż", marathon:"Maraton", collection:"Zestaw filmów",
        stage:"Opera / teatr", concert:"Koncert", festival:"Festiwal", special:"Pokaz specjalny"}[film?.event_type];
    const year = film?.production_year ?? (film?.release_year ? `premiera ${film.release_year}` : "");
    return [kind, year, runtime, film?.genres]
        .filter(Boolean).map(text).join(" · ");
}

function availability(screening) {
    const value = screening.availability;
    const latest = value?.latest_valid;
    const counts = value?.last_counts;
    const previous = ["update_failed", "update_overdue"].includes(value?.freshness?.reason);
    let short = "Sprawdź w kinie";
    let detail = short;
    let muted = false;
    const status = {
        closed_confirmed: "Sprzedaż zakończona",
        sold_out_confirmed: "Wyprzedane",
        sales_unavailable: "Sprzedaż niedostępna",
    }[value?.booking_status];
    if (status) {
        short = detail = status;
        muted = true;
    } else if (counts?.available != null) {
        short = counts.available === 0 ? "Brak miejsc" : `${counts.available} wolnych`;
        detail = counts.available === 0
            ? "Brak wolnych miejsc przy ostatnim sprawdzeniu."
            : `Ostatnie sprawdzenie: ${counts.available}${counts.capacity == null ? "" : ` z ${counts.capacity}`} wolnych miejsc.`;
        if (previous) short += " · starsze dane";
        muted = counts.available === 0;
    } else if (latest?.remaining_tickets != null) {
        short = `Bilety: ${latest.remaining_tickets} przy sprawdzeniu`;
        detail = `Kino pokazało ${latest.remaining_tickets} dostępnych biletów przy ostatnim sprawdzeniu.`;
    } else if (latest?.kind === "booking_only" && value.booking_status === "open_observed") {
        short = "Kino pokazało bilety";
        detail = "Kino pokazało opcję zakupu bez liczby miejsc.";
    }
    if (hasStarted(screening)) {
        short = "Rozpoczęty";
        muted = true;
    }
    if (screening.schedule_status === "removed") {
        short = "Usunięty z repertuaru";
        muted = true;
    }
    return { short, detail, muted, previous, checked: latest?.finished_at ?? counts?.finished_at };
}

function showtime(screening) {
    const state = availability(screening);
    const hour = time.format(screening.start);
    const booking = screening.schedule_status === "removed" ? "" : safeUrl(screening.booking_url);
    // Older saved previews used an online total as the headline amount.
    const quote = screening.ticket_price;
    const price = quote && !quote.stale && Object.hasOwn(quote, "online_fee_grosz") ? quote : null;
    const priceLabel = price?.amount_grosz != null && !price.stale
        ? price.amount_grosz === 0 ? "Wstęp wolny" : `${price.kind === "from" ? "Od" : price.kind === "estimated" ? "Normalny: ok." : "Normalny:"} ${money.format(price.amount_grosz / 100)}`
        : "Sprawdź cenę";
    const language = {
        dub: "dubbing", dubbing: "dubbing", nap: "napisy", sub: "napisy", subtitles: "napisy",
        pl: "PL", ua: "UA", uk: "UA", eng: "EN", en: "EN", lektor: "lektor",
    }[screening.language] ?? (screening.language === "org" ? "" : screening.language);
    const tags = [...new Set([language, ...(screening.tags ?? [])].filter(Boolean))].join(" · ");
    return `<details class="showtime${state.muted ? " muted" : ""}">
        <summary><strong><time datetime="${text(screening.starts_at)}">${hour}</time></strong>
        ${tags ? `<small>${text(tags)}</small>` : ""}<span>${text(state.short)}</span><small class="ticket-price">${text(priceLabel)}</small></summary>
        <div class="showtime-info">
            <p><strong>${text(screening.title_raw)} · ${hour}</strong>${screening.runtime_minutes ? ` · ${screening.runtime_minutes} min` : ""}</p>
            <p>${text(state.detail)}</p>
            <p>${text(priceLabel)}${price?.offer && normalize(price.offer) !== "normalny" ? ` · ${text(price.offer)}` : ""}</p>
            ${price?.kind === "estimated" ? `<p>${price.reason === "inferred_from_verified_luna_price_point" ? "Podział ceny według sprawdzonej oferty normalnej 25 zł + 2 zł online." : "Cena oszacowana z przedziału cen tego seansu."}</p>` : ""}
            ${price?.amount_grosz != null ? (price.online_fee_grosz > 0 ? `<p>+ ${text(money.format(price.online_fee_grosz / 100))} opłaty za zakup online</p>` : price.online_fee_grosz == null ? "<p>Opłata za zakup online: sprawdź na stronie kina.</p>" : "") : ""}
            ${Number.isFinite(Date.parse(price?.checked_at)) ? `<p class="checked-at">Cena sprawdzona ${stamp.format(new Date(price.checked_at))}</p>` : ""}
            ${Number.isFinite(Date.parse(state.checked)) ? `<p class="checked-at">Odczyt ${stamp.format(new Date(state.checked))}</p>` : ""}
            ${state.previous ? "<p>Nowszy odczyt jest niedostępny.</p>" : ""}
            ${booking ? `<a class="booking" href="${text(booking)}" target="_blank" rel="noopener noreferrer">${screening.booking_link_kind === "direct" ? "Przejdź do rezerwacji" : "Otwórz stronę kina"} ↗</a>` : ""}
        </div>
    </details>`;
}

function filmCard(movie, screenings) {
    const venues = Map.groupBy(screenings, screening => screening.cinema_name);
    const extra = facts(movie.film, movie.title);
    const meta = summary(movie.film, screenings);
    return `<article class="film-item" data-id="${text(movie.id)}">
        <div class="film-top">
            <button type="button" class="film-open poster-open" data-movie="${data.movies.indexOf(movie)}" aria-label="${text(`Informacje o filmie: ${movie.title}`)}">${poster(movie.poster_url, movie.title)}</button>
            <div><h3><button type="button" class="film-open title-open" data-movie="${data.movies.indexOf(movie)}">${text(movie.title)}</button></h3>
                ${meta ? `<p class="film-meta">${meta}</p>` : ""}
                <div class="scores">${ratingSummary(movie.film)}</div>
                ${movie.version === "ukrainian" ? '<span class="version">Wersja ukraińska</span>' : ""}
                ${extra ? `<details class="film-details"><summary>Informacje o filmie</summary><div class="inline-facts">${extra}</div></details>` : ""}
            </div>
        </div>
        ${[...venues].sort(([a], [b]) => collator.compare(a, b)).map(([venue, entries]) =>
            `<section class="venue"><h4>${text(venue)}</h4><div class="times">${[...Map.groupBy(entries, entry => entry.day)]
                .map(([date, rows]) => `${day === "all" ? `<p class="other-date">${labelDate.format(new Date(date))}</p>` : ""}
                    ${rows.map(showtime).join("")}`).join("")}</div></section>`).join("")}
    </article>`;
}

function appendPage(focus = false) {
    const next = filtered.slice(rendered, rendered + pageSize);
    $("results").insertAdjacentHTML("beforeend", next.map(({ movie, screenings }) => filmCard(movie, screenings)).join(""));
    if (focus && next.length) {
        const heading = $("results").children[rendered].querySelector("h3");
        heading.tabIndex = -1;
        heading.focus();
    }
    rendered += next.length;
    $("more").hidden = rendered >= filtered.length;
}

function renderResults() {
    if (loadedDay !== day) return;
    const terms = normalize($("film-search").value).split(" ").filter(Boolean);
    filtered = data.movies.flatMap(movie => {
        if (selectedFilm ? !matchesIdentity(movie, selectedFilm) : !terms.every(term => movie.search.includes(term))) return [];
        const screenings = movie.screenings.filter(screening =>
            (day === "all" || screening.day === day)
            && selectedCinemas.has(screening.cinema_id)
            && (!$("hide-started").checked || !hasStarted(screening)));
        return screenings.length ? [{ movie, screenings }] : [];
    });
    const count = filtered.reduce((sum, item) => sum + item.screenings.length, 0);
    $("count").textContent = `Filmy: ${number.format(filtered.length)} · Seanse: ${number.format(count)}`;
    $("cinema-count").textContent = selectedCinemas.size === cinemas.length
        ? "Wszystkie kina" : `${selectedCinemas.size} z ${cinemas.length}`;
    const uncertain = data.dates.filter(d => day === "all" || d.date === day).flatMap(d => {
        const names = d.cinemas.filter(c => selectedCinemas.has(c.cinema_id)
            && !["verified", "elapsed_retained"].includes(c.verification))
            .map(c => cinemas.find(v => v.id === c.cinema_id)?.name ?? c.cinema_id);
        return names.length ? [labelDate.format(new Date(d.date)) + " · " + names.join(", ")] : [];
    });
    $("data-note").hidden = !uncertain.length;
    $("data-note").textContent = uncertain.length ? "Niepotwierdzony repertuar: " + uncertain.join(" / ") : "";
    $("results").replaceChildren();
    rendered = 0;
    if (!count) {
        $("results").innerHTML = `<div class="empty"><strong>${uncertain.length ? "Brak potwierdzenia dla części kin" : "Brak pasujących seansów"}</strong>
            <p>${selectedCinemas.size ? "Spróbuj zmienić datę lub tytuł." : "Wybierz co najmniej jedno kino."}</p></div>`;
    }
    appendPage();
}

function renderCinemas() {
    const q = normalize($("cinema-search").value);
    const matches = cinemas.filter(cinema => normalize(cinema.name).includes(q));
    $("cinemas").innerHTML = matches.length ? matches.map(cinema =>
        `<label class="filter-option"><input type="checkbox" value="${text(cinema.id)}" ${selectedCinemas.has(cinema.id) ? "checked" : ""}> ${text(cinema.name)}</label>`).join("")
        : '<p class="film-meta">Nie znaleziono kina.</p>';
}

function changeDay(value, redirected = false) {
    day = value;
    markDay();
    refreshProgramme(false, redirected);
}

function markDay() {
    $("date-select").value = day;
    $("dates").querySelectorAll("button").forEach(button => button.setAttribute("aria-pressed", String(button.value === day)));
}

function renderDates() {
    const tomorrow = new Date(today());
    tomorrow.setUTCDate(tomorrow.getUTCDate()+1);
    const labels = data.dates.map(({ date }) => ({
        value: date,
        label: date === today() || date === dateKey.format(tomorrow) ? `${date === today() ? "Dziś" : "Jutro"} · ${labelDate.format(new Date(date))}`
            : labelDate.format(new Date(date)),
    }));
    if (!labels.length && day !== "all") labels.push({value:day, label:labelDate.format(new Date(day))});
    const all = { value: "all", label: "Wszystkie daty" };
    $("dates").innerHTML = [...labels.slice(0, 4), all].map(({ value, label }) =>
        `<button type="button" value="${text(value)}" aria-pressed="false">${text(label)}</button>`).join("");
    $("date-select").innerHTML = [...labels, all].map(({ value, label }) =>
        `<option value="${text(value)}">${text(label)}</option>`).join("");
}

function renderShelves() {
    shelfItems.length = 0;
    $("discovery").innerHTML = ["popular", "arrivals"].map(kind => {
        const shelf = data.discovery.find(list => list.kind === kind);
        const [title, subtitle] = shelfLabels[kind];
        const note = subtitle;
        const cards = (shelf?.items ?? []).map((item, index) => {
            const id = shelfItems.push({ item, kind }) - 1;
            return `<button type="button" class="shelf-card" data-item="${id}" aria-label="${text(`${index + 1}. ${item.title}`)}">
                ${poster(item.poster_url, item.title)}<span class="shelf-title">${text(item.title)}</span></button>`;
        }).join("");
        return `<section class="shelf" aria-labelledby="shelf-${kind}">
            <div class="shelf-head"><div><h2 id="shelf-${kind}">${title}</h2><p class="shelf-note">${note}</p></div>
            ${cards ? `<div class="shelf-controls"><button type="button" data-step="-1" aria-label="Poprzednie filmy: ${title}">‹</button>
                <button type="button" data-step="1" aria-label="Następne filmy: ${title}">›</button></div>` : ""}
            </div>${cards ? `<div class="shelf-track">${cards}</div>` : '<p class="shelf-note">Brak filmów na liście.</p>'}</section>`;
    }).join("");
    for (const item of data.discovery.find(list => list.kind === "upcoming")?.items ?? []) {
        shelfItems.push({ item, kind: "upcoming" });
    }
    $("discovery").querySelectorAll(".shelf-track").forEach(track => {
        const [previous, next] = track.parentElement.querySelectorAll("[data-step]");
        const update = () => {
            previous.disabled = track.scrollLeft < 2;
            next.disabled = track.scrollLeft + track.clientWidth >= track.scrollWidth - 2;
        };
        track.addEventListener("scroll", update, { passive: true });
        new ResizeObserver(update).observe(track);
    });
}

function matchesIdentity(movie, item) {
    if (item.film_id && movie.film?.id === item.film_id) return true;
    if (item.tmdb_id) return movie.film?.tmdb_id === item.tmdb_id;
    return !item.film_id && normalize(movie.title) === normalize(item.title);
}

function showDialog(title, html) {
    $("dialog-title").textContent = title;
    $("dialog-body").innerHTML = html;
    if (!$("film-dialog").open) $("film-dialog").showModal();
    loadHistograms($("dialog-body"));
    $("film-dialog").querySelector("form button").focus();
}

function openUpcoming() {
    const shelf = data?.discovery.find(list => list.kind === "upcoming");
    const [title, subtitle] = shelfLabels.upcoming;
    const entries = shelfItems.flatMap(({ item, kind }, index) => {
        if (kind !== "upcoming") return [];
        return `<div class="upcoming-card">${poster(item.poster_url, item.title)}
            <div><button type="button" data-item="${index}">${text(item.title)}</button>
                <p class="film-meta">${releaseLabel(item)}</p></div></div>`;
    }).join("");
    showDialog(title, `<p class="dialog-copy">${subtitle}${["stale", "update_failed"].includes(shelf?.status) ? " · starsze dane" : ""}</p>
        ${entries || '<p>Brak dostępnych zapowiedzi.</p>'}`);
}

function releaseLabel(item) {
    return Number.isFinite(Date.parse(item.display_release_date))
        ? `${item.release_scope === "poland" ? "Polska" : "Data międzynarodowa"} · ${releaseDate.format(new Date(item.display_release_date))}` : "";
}

function openFilm(index) {
    const { item, kind } = shelfItems[index];
    const meta = summary(item.film, data.movies.filter(movie => matchesIdentity(movie, item)).flatMap(movie => movie.screenings));
    const details = facts(item.film ?? { original_title: item.original_title, tmdb_id: item.tmdb_id }, item.title);
    const hasScreenings = loadedDay !== "all" || data.movies.some(movie => matchesIdentity(movie, item)
        && movie.screenings.some(screening => !hasStarted(screening)));
    const release = releaseLabel(item);
    showDialog(item.title, `<div class="dialog-film">${poster(item.poster_url, item.title)}<div>
        ${meta ? `<p class="film-meta">${meta}</p>` : ""}
        ${release ? `<p class="film-meta">${release}</p>` : ""}
        <div id="dialog-facts">${details}</div>
        ${kind === 'popular' && item.unavailable_seats != null ? `<p class="ranking-value">${number.format(item.unavailable_seats)} niedostępnych miejsc · ostatnie 7 dni</p>` : ''}
        </div></div>
        <div class="dialog-actions">${hasScreenings ? `<button type="button" data-find="${index}">Pokaż seanse filmu</button>` : ""}
        <a href="${text(alertUrl)}" target="_blank" rel="noopener noreferrer">Ustaw powiadomienie e-mail ↗</a></div>
        ${kind === "upcoming" ? '<button class="text-button" type="button" data-back>Wróć do zapowiedzi</button>' : ""}`);
    updateDialog(item.film ?? {original_title:item.original_title, tmdb_id:item.tmdb_id}, item.title);
}

function updateDialog(film, title) {
    const target = $("dialog-facts");
    freshRatings(film?.tmdb_id).then(changed => {
        if (!changed || !target.isConnected || !$("film-dialog").open) return;
        target.innerHTML = facts(film, title);
        loadHistograms(target);
    });
}

function openProgrammeFilm(index) {
    const movie = data.movies[index];
    if (!movie) return;
    showDialog(movie.title, `<div class="dialog-film">${poster(movie.poster_url, movie.title)}<div>
        <p class="film-meta">${summary(movie.film, movie.screenings)}</p><div id="dialog-facts">${facts(movie.film, movie.title)}</div>
        </div></div><div class="dialog-actions"><button type="button" data-programme-find="${index}">Pokaż seanse filmu</button>
        <a href="${text(alertUrl)}" target="_blank" rel="noopener noreferrer">Powiadomienie e-mail</a></div>`);
    updateDialog(movie.film, movie.title);
}

function bindControls() {
    if (matchMedia("(max-width: 640px)").matches) document.querySelector(".filter-panel").open = false;
    $("results").addEventListener("click", event => {
        const button = event.target.closest("button[data-movie]");
        if (button) openProgrammeFilm(Number(button.dataset.movie));
    });
    $("results").addEventListener("toggle", async event => {
        if (event.target.matches(".film-details") && event.target.open) {
            const details = event.target;
            const button = details.closest('.film-item').querySelector('[data-movie]');
            const movie = data.movies[Number(button.dataset.movie)];
            await freshRatings(movie.film?.tmdb_id);
            if (!details.isConnected || !details.open) return;
            details.querySelector(".inline-facts").innerHTML = facts(movie.film, movie.title);
            loadHistograms(details);
        }
        applyPending();
    }, true);
    $("film-dialog").addEventListener("close", () => {
        $("dialog-body").querySelectorAll("iframe").forEach(frame => frame.removeAttribute("src"));
        applyPending();
    });
    $("dates").addEventListener("click", event => {
        const button = event.target.closest("button");
        if (button) changeDay(button.value);
    });
    $("date-select").addEventListener("change", event => changeDay(event.target.value));
    $("film-search").addEventListener("input", () => {
        selectedFilm = null;
        renderResults();
    });
    $("cinema-search").addEventListener("input", renderCinemas);
    $("hide-started").addEventListener("change", renderResults);
    $("cinemas").addEventListener("change", event => {
        const input = event.target;
        if (input.checked) selectedCinemas.add(input.value);
        else selectedCinemas.delete(input.value);
        renderResults();
    });
    const selectAll = () => {
        selectedCinemas = new Set(cinemas.map(cinema => cinema.id));
        renderCinemas();
    };
    $("all-cinemas").addEventListener("click", () => { selectAll(); renderResults(); });
    $("no-cinemas").addEventListener("click", () => { selectedCinemas.clear(); renderCinemas(); renderResults(); });
    $("reset").addEventListener("click", () => {
        selectedFilm = null;
        $("film-search").value = "";
        $("cinema-search").value = "";
        $("hide-started").checked = true;
        selectAll();
        changeDay(data.dates[0]?.date ?? today());
    });
    $("more").addEventListener("click", () => appendPage(true));
    $("discovery").addEventListener("click", event => {
        const button = event.target.closest("button");
        if (button?.dataset.item != null) openFilm(Number(button.dataset.item));
        if (button?.dataset.step) {
            const track = button.closest(".shelf").querySelector(".shelf-track");
            track.scrollBy({
                left: track.clientWidth * Number(button.dataset.step),
                behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
            });
        }
    });
    $("upcoming").addEventListener("click", openUpcoming);
    $("dialog-body").addEventListener("click", event => {
        const button = event.target.closest("button");
        if (button?.dataset.item != null) openFilm(Number(button.dataset.item));
        if (button?.hasAttribute("data-back")) openUpcoming();
        if (button?.dataset.programmeFind != null) {
            const movie = data.movies[Number(button.dataset.programmeFind)];
            selectedFilm = {film_id: movie.film?.id, tmdb_id: movie.film?.tmdb_id, title: movie.title};
            $("film-search").value = movie.title;
            selectAll();
            changeDay("all");
            $("film-dialog").close();
            $("programme-heading").tabIndex = -1;
            $("programme-heading").focus();
        }
        if (button?.dataset.find != null) {
            selectedFilm = shelfItems[Number(button.dataset.find)].item;
            $("film-search").value = selectedFilm.title;
            $("cinema-search").value = "";
            $("hide-started").checked = true;
            selectAll();
            changeDay("all");
            $("film-dialog").close();
            $("programme-heading").tabIndex = -1;
            $("programme-heading").focus();
        }
    });
    document.addEventListener("error", event => {
        if (event.target.matches?.(".poster img")) event.target.remove();
    }, true);
}

const today = () => dateKey.format(new Date());
let observedDate = today();
let generation = 0;
let loadedDay;
let discovery;
const ratings = {};

async function readProgramme(url, cache) {
    const response = await fetch(url, {cache});
    if (!response.ok) throw new Error("Programme unavailable");
    const result = await response.json();
    if (!Number.isFinite(Date.parse(result.as_of)) || !Array.isArray(result.dates)
        || !Array.isArray(result.movies) || !Array.isArray(result.cinemas)
        || !result.cinemas.every(c => c.id && c.name)
        || !result.dates.every(d => /^\d{4}-\d{2}-\d{2}$/.test(d.date) && Number.isFinite(Date.parse(d.date))
            && Array.isArray(d.cinemas) && d.cinemas.every(c => c?.cinema_id))) {
        throw new Error("Invalid programme");
    }
    const first = today();
    const end = new Date(first);
    end.setUTCDate(end.getUTCDate()+6);
    result.dates = result.dates.filter(d => d.date >= first && d.date <= dateKey.format(end))
        .sort((a,b) => a.date.localeCompare(b.date));
    const dates = new Set(result.dates.map(d => d.date));
    for (const movie of result.movies) {
        if (typeof movie.title !== "string") throw new Error("Missing title");
        if (!movie.screenings.every(s => s?.cinema_id && s.cinema_name && Number.isFinite(Date.parse(s.starts_at))
            && (!s.tags || Array.isArray(s.tags)))) throw new Error("Invalid screening");
        movie.search = normalize([movie.title, movie.film?.original_title, ...(movie.title_variants ?? [])].join(" "));
        movie.screenings = movie.screenings.map(s => ({...s,start:new Date(s.starts_at),day:dateKey.format(new Date(s.starts_at))}))
            .filter(s => dates.has(s.day)).sort((a,b) => a.start-b.start);
    }
    return result;
}

function applyProgramme({next, live, selected}) {
    pendingProgramme = null;
    const active = document.activeElement;
    const parent = active.closest("#dates, #cinemas, #results, #discovery");
    const article = active.closest("article");
    const focusIndex = article ? [...article.querySelectorAll("button,summary")].indexOf(active) : -1;
    const x = scrollX, y = scrollY;
    const limit = loadedDay === selected ? rendered : 0;
    const allSelected = !selectedCinemas || selectedCinemas.size === cinemas.length;
    const shelves = data && $("discovery").contains(active) ? data.discovery : discovery ?? data?.discovery ?? [];
    const redraw = data?.discovery !== shelves;
    if (!data) bindControls();
    data = {...next, discovery:shelves, ratings};
    liveMode = live;
    loadedDay = day = selected;
    cinemas = data.cinemas.sort((a,b) => collator.compare(a.name,b.name));
    selectedCinemas = allSelected ? new Set(cinemas.map(c => c.id))
        : new Set([...selectedCinemas].filter(id => cinemas.some(c => c.id === id)));
    data.movies.sort((a,b) => collator.compare(a.title,b.title));
    if (redraw) renderShelves();
    renderDates();
    renderCinemas();
    markDay();
    renderResults();
    while (rendered < limit && rendered < filtered.length) appendPage();
    if (parent && !active.isConnected) {
        const replacement = article
            ? [...parent.querySelectorAll("article")].find(a => a.dataset.id === article.dataset.id)
                ?.querySelectorAll("button,summary")[focusIndex]
            : [...parent.querySelectorAll("button,input")].find(el => el.value === active.value
                && el.getAttribute("aria-label") === active.getAttribute("aria-label"));
        (replacement ?? $("film-search")).focus({preventScroll:true});
    }
    window.scrollTo(x,y);
    $("preview-note").textContent = (live ? "Dane z serwera · " : "Zapis offline · ")
        + stamp.format(new Date(data.as_of)) + (live ? " · aktualizacja co 5 min" : "");
}

function present(next, live, selected) {
    const update = {next, live, selected};
    if (readingDetails()) pendingProgramme = update;
    else applyProgramme(update);
}

function initialDay(next, selected) {
    if (selected === "all" || !next.dates.length || readingDetails()) return selected;
    const current = next.dates.find(d => d.date === selected);
    if (!current) return next.dates[0].date;
    if (selected !== today() || !$("hide-started").checked
        || current.cinemas.some(c => !["verified", "elapsed_retained"].includes(c.verification))
        || next.movies.some(m => m.screenings.some(s => s.day === selected && !hasStarted(s)))) return selected;
    return next.dates.find(d => d.date > selected && d.stored_screenings > 0)?.date ?? selected;
}

async function refreshProgramme(force = false, redirected = false) {
    const request = ++generation;
    pendingProgramme = null;
    const selected = day;
    const query = "?date=" + encodeURIComponent(selected);
    $("refresh-data").disabled = true;
    $("refresh-data").textContent = "Odczyt danych…";
    if (loadedDay !== selected) {
        loadedDay = undefined;
        $("count").textContent = "Wczytywanie repertuaru…";
        $("results").replaceChildren();
        $("more").hidden = $("data-note").hidden = true;
    }
    let received = false;
    let savedExpired = false;
    const saved = loadedDay === selected ? Promise.resolve(null) : readProgramme("snapshot.json"+query, "no-store").then(next => {
        if (request !== generation) return;
        savedExpired = !next.dates.length;
        if (savedExpired) {
            if (!data) $("preview-note").textContent = "Zapis wygasł · łączenie z serwerem…";
            return;
        }
        for (const [key, values] of Object.entries(next.ratings ?? {})) {
            if (!ratingsFetchedAt.has(Number(key))) ratings[key] = validRatings(values);
        }
        if (!discovery && validShelves(next.discovery)) discovery = next.discovery;
        if (received) {
            if (data) updateBadges();
            applyDiscovery();
            return;
        }
        if (loadedDay !== selected && (selected === "all" || next.dates.some(d => d.date === selected))) {
            present(next, false, selected);
        }
        return next;
    }).catch(() => null);
    try {
        const next = await readProgramme("/preview/programme"+query, force ? "reload" : "default");
        if (request !== generation) return;
        received = true;
        if (!redirected && request === 1 && !$("film-search").value) {
            const preferred = initialDay(next, selected);
            if (preferred !== selected) return changeDay(preferred, true);
        }
        present(next, true, selected);
    } catch {
        const fallback = await saved;
        if (request !== generation) return;
        if (!redirected && fallback && (request === 1 || !data)) {
            const preferred = initialDay(fallback, selected);
            if (preferred !== selected) return changeDay(preferred, true);
        }
        if (loadedDay === selected) {
            $("preview-note").textContent = (liveMode ? "Brak nowego odczytu · " : "Zapis offline · ")
                + stamp.format(new Date(data.as_of));
        } else {
            $("preview-note").textContent = savedExpired ? "Zapis wygasł · brak połączenia" : "Brak połączenia z serwerem";
            $("count").textContent = "Nie udało się wczytać repertuaru. Odśwież dane.";
        }
    } finally {
        if (request === generation) {
            $("refresh-data").disabled = false;
            $("refresh-data").textContent = "Odśwież dane";
        }
    }
}

function validShelves(lists) {
    return Array.isArray(lists) && lists.every(s => Array.isArray(s.items)
        && s.items.every(item => typeof item.title === "string"));
}

function applyDiscovery() {
    if (data && discovery && data.discovery !== discovery && !readingDetails()
        && !$("discovery").contains(document.activeElement)) {
        data.discovery = discovery;
        renderShelves();
    }
}

async function refreshDiscovery() {
    try {
        const {lists} = await api("discovery");
        if (!validShelves(lists)) return;
        discovery = lists;
        applyDiscovery();
    } catch { /* Optional lists may be unavailable. */ }
}

function checkDate() {
    if (document.hidden || readingDetails() || today() === observedDate) return;
    observedDate = today();
    changeDay(day === "all" || day >= observedDate ? day : observedDate);
}

day = observedDate;
$("refresh-data").addEventListener("click", () => { refreshProgramme(true); refreshDiscovery(); });
refreshProgramme();
refreshDiscovery();
document.addEventListener("visibilitychange", checkDate);
setInterval(checkDate, 15_000);
setInterval(() => {
    if (!document.hidden && !readingDetails() && !$("refresh-data").disabled) {
        refreshProgramme(true);
        refreshDiscovery();
    }
}, 300_000);
