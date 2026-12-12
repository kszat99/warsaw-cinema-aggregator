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
let refreshing = false;
let pendingProgramme = null;
const ratingsFetchedAt = new Map();
const readingDetails = () => $("film-dialog").open || document.querySelector('#results details[open]');

function applyPending() {
    if (!pendingProgramme || readingDetails()) return;
    const next = pendingProgramme;
    pendingProgramme = null;
    applyProgramme(next);
}

async function api(path, query = {}) {
    const response = await fetch(`/api/v1/${path}?${new URLSearchParams(query)}`, {cache:'no-store'});
    if (!response.ok) throw new Error(`Public API: ${response.status}`);
    return response.json();
}

async function liveProgramme(cachedRatings = {}) {
    let page = await api('movies', {limit:50});
    const snapshot = page.snapshot;
    if (!snapshot) throw new Error('No published programme');
    const dates = await api('dates', {snapshot_id:snapshot.id});
    const catalogue = await api('cinemas');
    const discovery = await api('discovery');
    const first = dateKey.format(new Date());
    const end = new Date(`${first}T12:00:00Z`);
    end.setUTCDate(end.getUTCDate()+6);
    const last = dateKey.format(end);
    const movies = [];
    let pages = 0;
    while (true) {
        for (const movie of page.movies) {
            movie.screenings = movie.screenings.filter(s => {
                const date = dateKey.format(new Date(s.starts_at));
                return first <= date && date <= last;
            });
            if (movie.screenings.length) movies.push(movie);
        }
        if (page.next_offset == null) break;
        if (++pages > 100) throw new Error('Programme pagination exceeded bound');
        page = await api('movies', {limit:50,offset:page.next_offset,
            snapshot_id:snapshot.id,grouping_revision:page.grouping_revision});
    }
    return {as_of:dates.as_of, snapshot, dates:dates.dates.filter(d => first <= d.date && d.date <= last),
        cinemas:catalogue.cinemas, discovery:discovery.lists, movies, ratings:cachedRatings};
}

async function freshRatings(identity) {
    if (!liveMode || !Number.isInteger(identity) || Date.now()-(ratingsFetchedAt.get(identity) ?? 0)<300_000) return;
    try {
        const result = await api(`films/${identity}/ratings`);
        data.ratings[identity] = result.ratings;
        ratingsFetchedAt.set(identity, Date.now());
    } catch { /* Keep the last stored ratings if this film is not registered yet. */ }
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
    return [film?.production_year, runtime, film?.genres]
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
    const booking = safeUrl(screening.booking_url);
    // Older saved previews used an online total as the headline amount.
    const price = screening.ticket_price && Object.hasOwn(screening.ticket_price, "online_fee_grosz")
        ? screening.ticket_price : null;
    const priceLabel = price?.amount_grosz != null && !price.stale
        ? `${price.kind === "from" ? "Od" : price.kind === "estimated" ? "Normalny: ok." : "Normalny:"} ${money.format(price.amount_grosz / 100)}`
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
            ${price?.checked_at ? `<p class="checked-at">Cena sprawdzona ${stamp.format(new Date(price.checked_at))}</p>` : ""}
            ${state.checked ? `<p class="checked-at">Odczyt ${stamp.format(new Date(state.checked))}</p>` : ""}
            ${state.previous ? "<p>Nowszy odczyt jest niedostępny.</p>" : ""}
            ${booking ? `<a class="booking" href="${text(booking)}" target="_blank" rel="noopener noreferrer">${screening.booking_link_kind === "direct" ? "Przejdź do rezerwacji" : "Otwórz stronę kina"} ↗</a>` : ""}
        </div>
    </details>`;
}

function filmCard(movie, screenings) {
    const venues = Map.groupBy(screenings, screening => screening.cinema_name);
    const extra = facts(movie.film, movie.title);
    const meta = summary(movie.film, screenings);
    return `<article class="film-item">
        <div class="film-top">
            <button type="button" class="film-open poster-open" data-movie="${data.movies.indexOf(movie)}" aria-label="${text(`Informacje o filmie: ${movie.title}`)}">${poster(movie.poster_url, movie.title)}</button>
            <div><h3><button type="button" class="film-open title-open" data-movie="${data.movies.indexOf(movie)}">${text(movie.title)}</button></h3>
                ${meta ? `<p class="film-meta">${meta}</p>` : ""}
                ${ratingSummary(movie.film)}
                ${movie.version === "ukrainian" ? '<span class="version">Wersja ukraińska</span>' : ""}
                ${extra ? `<details class="film-details"><summary>Informacje o filmie</summary>${extra}</details>` : ""}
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
    const uncertain = data.dates.some(date => (day === "all" || date.date === day)
        && date.cinemas.some(cinema => selectedCinemas.has(cinema.cinema_id)
            && !["verified", "elapsed_retained"].includes(cinema.verification)));
    $("data-note").hidden = !uncertain;
    $("data-note").textContent = uncertain ? "Część repertuaru nie ma aktualnego potwierdzenia." : "";
    $("results").replaceChildren();
    rendered = 0;
    if (!count) {
        $("results").innerHTML = `<div class="empty"><strong>Brak pasujących seansów</strong>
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

function changeDay(value) {
    day = value;
    $("date-select").value = day;
    $("dates").querySelectorAll("button").forEach(button => button.setAttribute("aria-pressed", String(button.value === day)));
    renderResults();
}

function renderDates() {
    const isCurrent = data.dates[0].date === dateKey.format(new Date());
    const labels = data.dates.map(({ date }, index) => ({
        value: date,
        label: isCurrent && index < 2 ? `${index === 0 ? "Dziś" : "Jutro"} · ${labelDate.format(new Date(date))}`
            : labelDate.format(new Date(date)),
    }));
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
    return item.display_release_date
        ? `${item.release_scope === "poland" ? "Polska" : "Data międzynarodowa"} · ${releaseDate.format(new Date(item.display_release_date))}` : "";
}

async function openFilm(index) {
    const { item, kind } = shelfItems[index];
    await freshRatings(item.tmdb_id);
    const meta = summary(item.film, data.movies.filter(movie => matchesIdentity(movie, item)).flatMap(movie => movie.screenings));
    const details = facts(item.film ?? { original_title: item.original_title, tmdb_id: item.tmdb_id }, item.title);
    const hasScreenings = data.movies.some(movie => matchesIdentity(movie, item)
        && movie.screenings.some(screening => !hasStarted(screening)));
    const release = releaseLabel(item);
    showDialog(item.title, `<div class="dialog-film">${poster(item.poster_url, item.title)}<div>
        ${meta ? `<p class="film-meta">${meta}</p>` : ""}
        ${release ? `<p class="film-meta">${release}</p>` : ""}
        ${details}
        ${kind === 'popular' && item.unavailable_seats != null ? `<p class="ranking-value">${number.format(item.unavailable_seats)} niedostępnych miejsc · ostatnie 7 dni</p>` : ''}
        </div></div>
        <div class="dialog-actions">${hasScreenings ? `<button type="button" data-find="${index}">Pokaż seanse filmu</button>` : ""}
        <a href="${text(alertUrl)}" target="_blank" rel="noopener noreferrer">Ustaw powiadomienie e-mail ↗</a></div>
        ${kind === "upcoming" ? '<button class="text-button" type="button" data-back>Wróć do zapowiedzi</button>' : ""}`);
}

async function openProgrammeFilm(index) {
    const movie = data.movies[index];
    if (!movie) return;
    await freshRatings(movie.film?.tmdb_id);
    showDialog(movie.title, `<div class="dialog-film">${poster(movie.poster_url, movie.title)}<div>
        <p class="film-meta">${summary(movie.film, movie.screenings)}</p>${facts(movie.film, movie.title)}
        </div></div><div class="dialog-actions"><button type="button" data-programme-find="${index}">Pokaż seanse filmu</button>
        <a href="${text(alertUrl)}" target="_blank" rel="noopener noreferrer">Powiadomienie e-mail</a></div>`);
}

function bindControls() {
    $("refresh-data").disabled = false;
    $("refresh-data").addEventListener('click', () => refreshProgramme(true));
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
            details.innerHTML = '<summary>Informacje o filmie</summary>' + facts(movie.film, movie.title);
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
        changeDay(data.dates[0].date);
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
    if (matchMedia("(max-width: 640px)").matches) document.querySelector(".filter-panel").open = false;
}

async function init() {
    try {
        const response = await fetch("snapshot.json", { cache: "no-store" });
        const fallback = response.ok ? await response.json() : null;
        const hasFallback = Boolean(fallback?.dates.length);
        refreshing = true;
        if (hasFallback) {
            applyProgramme(fallback, true);
            bindControls();
            $("refresh-data").disabled = true;
            $("preview-note").innerHTML = `<strong>Łączenie z serwerem</strong><span>Ostatni zapis: ${stamp.format(new Date(data.as_of))}</span>`;
        }
        try {
            const next = await liveProgramme(fallback?.ratings ?? {});
            liveMode = true;
            if (hasFallback && readingDetails()) pendingProgramme = next;
            else applyProgramme(next, !hasFallback);
            if (!hasFallback) bindControls();
        } catch (error) {
            if (!hasFallback) throw error;
            $("preview-note").innerHTML = `<strong>Zapis offline</strong><span>Dane z ${stamp.format(new Date(data.as_of))}</span>`;
        }
        refreshing = false;
        $("refresh-data").disabled = false;
        setInterval(refreshProgramme, 300_000);
    } catch (error) {
        console.error(error);
        $("preview-note").textContent = "Prototyp · brak zapisanej migawki";
        $("count").textContent = "Nie udało się wczytać repertuaru.";
        $("results").innerHTML = '<div class="empty"><p>Uruchom podgląd przez lokalny serwer z plikiem snapshot.json.</p><button id="retry" type="button">Odśwież stronę</button></div>';
        $("retry").addEventListener("click", () => location.reload());
    }
}

function applyProgramme(next, initial = false) {
    pendingProgramme = null;
    const allSelected = !selectedCinemas || selectedCinemas.size === cinemas.length;
    data = next;
    const dates = new Set(data.dates.map(d => d.date));
    cinemas = data.cinemas.sort((a,b) => collator.compare(a.name,b.name));
    selectedCinemas = allSelected ? new Set(cinemas.map(c => c.id))
        : new Set([...selectedCinemas].filter(id => cinemas.some(c => c.id === id)));
    data.movies.sort((a,b) => collator.compare(a.title,b.title));
    for (const movie of data.movies) {
        movie.search = normalize([movie.title,movie.film?.original_title,...movie.title_variants].join(' '));
        movie.screenings = movie.screenings.map(s => ({...s,start:new Date(s.starts_at),day:dateKey.format(new Date(s.starts_at))}))
            .filter(s => dates.has(s.day)).sort((a,b) => a.start-b.start);
    }
    renderShelves(); renderDates(); renderCinemas();
    changeDay(initial || (day !== 'all' && !dates.has(day)) ? data.dates[0].date : day);
    $("preview-note").innerHTML = `<strong>${liveMode ? 'Dane z serwera' : 'Zapis offline'} · ${data.dates.length} dni</strong><span>${liveMode ? 'Odczyt' : 'Zapis'} ${stamp.format(new Date(data.as_of))}${liveMode ? ' · aktualizacja co 5 min' : ''}</span>`;
}

async function refreshProgramme(force = false) {
    if (refreshing || (!force && (document.hidden || readingDetails()))) return;
    refreshing = true;
    $("refresh-data").disabled = true;
    $("refresh-data").textContent = 'Odczyt danych…';
    try {
        const next = await liveProgramme(data.ratings);
        liveMode = true;
        applyProgramme(next);
    } catch {
        $("preview-note").innerHTML = `<strong>Brak nowego odczytu</strong><span>Ostatnie dane: ${stamp.format(new Date(data.as_of))}</span>`;
    } finally {
        refreshing = false;
        $("refresh-data").disabled = false;
        $("refresh-data").textContent = 'Odśwież dane';
    }
}

init();
