const $ = (s) => document.querySelector(s),
  $$ = (s) => [...document.querySelectorAll(s)];
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const norm = (v) =>
  String(v ?? "")
    .toLowerCase()
    .replaceAll("ł", "l")
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "");
function safe(v) {
  try {
    const u = new URL(v);
    if (["http:", "https:"].includes(u.protocol) && !u.username && !u.password)
      return esc(u.href);
  } catch {}
  return "";
}
const zone = { timeZone: "Europe/Warsaw" };
const dateFmt = new Intl.DateTimeFormat("sv-SE", zone),
  clockFmt = new Intl.DateTimeFormat("pl-PL", {
    ...zone,
    hour: "2-digit",
    minute: "2-digit",
  });
const day = (t) => dateFmt.format(new Date(t)),
  clock = (t) => clockFmt.format(new Date(t));
const stamp = (t) =>
  t
    ? day(t).slice(5).split("-").reverse().join(".") + " " + clock(t)
    : "brak pomiaru";
const money = (v) =>
  Number.isFinite(v)
    ? (v / 100).toLocaleString("pl", {
        minimumFractionDigits: v % 100 ? 2 : 0,
      }) + " zł"
    : "—";
const short = (n) =>
  n
    .replace("Cinema City ", "CC ")
    .replace("Galeria ", "")
    .replace(" (Białołęka)", "")
    .replace(" (only IMAX)", "")
    .replace("Novekino ", "")
    .replace("Kinomuranów", "Muranów");
const formats = ["IMAX", "4DX", "ScreenX", "3D", "Atmos", "Infinity Vision"];
let data,
  live,
  sort = "time",
  expanded = false,
  days = new Set(),
  venues = new Set(),
  genres = new Set(),
  types = new Set();
let cinemas,
  films,
  byId,
  limits = [],
  mounted = new Map(),
  shown = 12,
  results = [],
  openId;
const embed = new IntersectionObserver(
  (entries) =>
    entries.forEach(({ target: t, isIntersecting }) => {
      if (!isIntersecting) return;
      embed.unobserve(t);
      const obj = document.createElement("object");
      obj.type = "text/html";
      obj.data = t.dataset.embed;
      obj.append(...t.childNodes);
      t.append(obj);
    }),
  { rootMargin: "250px" },
);
function setup(w) {
  const first = !data;
  data = w;
  cinemas = new Map(w.cinemas.map((c) => [c.id, short(c.name)]));
  if (first) venues = new Set(cinemas.keys());
  const today = day(Date.now());
  days = new Set(
    [...days].filter((d) => d >= today && w.dates.some((x) => x.date === d)),
  );
  if (!days.size)
    days.add(w.dates.find((x) => x.date >= today)?.date || w.dates[0].date);
  byId = new Map();
  films = w.movies.map((m) => {
    const f = m.film || {},
      title = m.title.replace(/\s*\[napisy PL\]$/i, "");
    const rows = m.screenings.map((s) => {
      const tags = (s.tags || []).join("/").toUpperCase().split("/");
      const fmt = formats.filter((x) =>
        tags.includes(x.toUpperCase().replaceAll(" ", "")),
      );
      const lang =
        (s.ukrainian ? "UA · " : "") +
        (tags.includes("DUB")
          ? "dubbing"
          : tags.includes("NAP")
            ? "napisy"
            : {
                nap: "napisy",
                dub: "dubbing",
                org: "oryginał",
                voiceover: "lektor",
              }[s.language] ||
              s.language ||
              "");
      const t = Date.parse(s.starts_at),
        date = day(t),
        time = clock(t);
      const row = {
        ...s,
        title,
        lang,
        fmt,
        t,
        date,
        time,
        minutes: +time.slice(0, 2) * 60 + +time.slice(3),
        price: s.ticket_price?.amount_grosz ?? null,
        ticket_price: s.ticket_price || {},
      };
      byId.set(row.id, row);
      return row;
    });
    const ratings = (f.ratings || []).filter((r) =>
      ["letterboxd", "filmweb"].includes(r.source),
    );
    const score = Math.max(
      -1,
      ...ratings
        .filter((r) => Number.isFinite(r.score) && !r.stale)
        .map((r) => (Number(r.score.toFixed(2)) * 10) / r.scale_max),
    );
    return {
      ...m,
      film: f,
      title,
      rows,
      ratings,
      score,
      search: norm([title, f.original_title, f.director, f.cast].join(" ")),
    };
  });
  if (first) controls();
  mounted.clear();
  embed.disconnect();
  $("#list").replaceChildren();
  calendar();
}
function calendar() {
  $("nav").innerHTML = data.dates
    .map(
      ({ date: d }) =>
        `<button data-date="${d}" aria-pressed="${days.has(d)}"><span>${["niedz.", "pon.", "wt.", "śr.", "czw.", "pt.", "sob."][new Date(d).getUTCDay()]}</span>${d.slice(5).split("-").reverse().join(".")}</button>`,
    )
    .join("");
  $("#allDays").classList.toggle("on", days.size === data.dates.length);
}
function check(k, label, set, n = "") {
  return `<label><input type="checkbox" value="${esc(k)}" ${set.has(k) ? "checked" : ""}>${esc(label)}<small>${n}</small></label>`;
}
function groups() {
  const cat = ["Cinema City", "Multikino", "NoveKino", "Pozostałe kina"];
  $("#groups").innerHTML = cat
    .map((name, i) => {
      const items = [...cinemas]
        .filter(
          ([k, v]) =>
            (v.startsWith("CC ")
              ? 0
              : v.startsWith("Multikino")
                ? 1
                : ["atlantic", "wisla"].includes(k)
                  ? 2
                  : 3) === i,
        )
        .sort((a, b) => a[1].localeCompare(b[1], "pl"));
      if (!items.length) return "";
      return (
        "<div><h4>" +
        check("group", name, new Set()) +
        "</h4>" +
        items
          .map(([k, v]) =>
            check(
              k,
              v.replace(/^(CC |Multikino |Kino )/, "") +
                (k === "1060" ? " IMAX" : ""),
              venues,
            ),
          )
          .join("") +
        "</div>"
      );
    })
    .join("");
  for (const g of $$("#groups>div")) {
    const [all, ...boxes] = g.querySelectorAll("input");
    all.checked = boxes.every((b) => b.checked);
    all.indeterminate = !all.checked && boxes.some((b) => b.checked);
  }
  $("#allCinemas").textContent =
    venues.size === cinemas.size ? "Odznacz wszystkie" : "Zaznacz wszystkie";
}
function genreList() {
  const hist = new Map();
  for (const m of films)
    for (const g of m.film.genre_keys || [])
      hist.set(g, (hist.get(g) || 0) + 1);
  $("#genres").innerHTML = [...hist]
    .sort((a, b) => b[1] - a[1])
    .filter(([k], i) => expanded || i < 10 || genres.has(k))
    .map(([k, n]) => check(k, k[0].toUpperCase() + k.slice(1), genres, n))
    .join("");
  $("#more").textContent = expanded ? "Pokaż mniej −" : "Pokaż więcej +";
}
function controls() {
  const years = films.map((m) => m.film.film_year).filter(Number.isFinite);
  limits = [
    ["Minimalna ocena", 0, 10, 0.1],
    ["Godzina", 0, 1439, 1],
    [
      "Cena biletu",
      0,
      Math.max(
        100,
        Math.ceil(
          Math.max(...Array.from(byId.values(), (s) => s.price || 0)) / 100,
        ),
      ),
      1,
    ],
    ["Rok filmu", Math.min(...years), Math.max(...years), 1],
  ];
  $("#ranges").innerHTML = limits
    .map(
      ([label, min, max, step], i) =>
        `<h4>${label}<output></output></h4><div class="range">${[min, max]
          .slice(0, i ? 2 : 1)
          .map(
            (v, j) =>
              `<input type="range" min="${min}" max="${max}" step="${step}" value="${v}" aria-label="${label} ${j ? "do" : "od"}">`,
          )
          .join(
            "",
          )}</div>${i ? "" : "<small>Letterboxd × 2 lub Filmweb</small>"}`,
    )
    .join("");
  $("#formats").innerHTML = formats.map((k) => check(k, k, new Set())).join("");
  groups();
  genreList();
}
function ranges() {
  return $$(".range").map((el, i) => {
    const [lo, hi] = el.querySelectorAll("input");
    const a = +lo.value,
      b = hi ? +hi.value : +lo.max;
    const fmt = (v) =>
      i === 1
        ? [Math.floor(v / 60), v % 60]
            .map((k) => String(k).padStart(2, "0"))
            .join(":")
        : String(v).replace(".", ",");
    el.previousElementSibling.querySelector("output").textContent =
      fmt(a) + (hi ? " – " + fmt(b) : " / 10") + (i === 2 ? " zł" : "");
    const pct = (v) => (100 * (v - lo.min)) / (lo.max - lo.min) + "%";
    el.style.setProperty("--l", hi ? pct(a) : "0%");
    el.style.setProperty("--r", pct(hi ? b : a));
    return [a, b, a != lo.min || b != lo.max];
  });
}
function seats(s) {
  const v = (live?.screenings[s.id] || s).availability,
    c = v.last_counts;
  if (c?.capacity)
    return {
      text: c.available + " / " + c.capacity,
      ratio: c.available / c.capacity,
      at: c.finished_at,
    };
  return {
    text:
      s.cinema_id === "muranow"
        ? "Bez numeracji"
        : v.latest_valid?.remaining_tickets != null
          ? v.latest_valid.remaining_tickets + " wolnych"
          : "Brak danych",
    ratio: -1,
    at: v.latest_valid?.finished_at,
  };
}
function sortRows(rows) {
  return rows.sort(
    (a, b) =>
      (sort === "price"
        ? (a.price ?? Infinity) - (b.price ?? Infinity)
        : sort === "room"
          ? seats(b).ratio - seats(a).ratio
          : 0) || a.t - b.t,
  );
}
function filter(reset = true) {
  if (!data) return;
  const [[score], [start, end], [min, max, price], [y, z, year]] = ranges(),
    now = Date.now();
  const terms = norm($("#search").value).trim().split(/\s+/);
  results = [];
  for (const m of films) {
    if (
      !terms.every((t) => m.search.includes(t)) ||
      (score && m.score < score) ||
      (year && !(m.film.film_year >= y && m.film.film_year <= z)) ||
      (genres.size && !m.film.genre_keys?.some((g) => genres.has(g)))
    )
      continue;
    const rows = m.rows.filter(
      (s) =>
        s.t > now &&
        days.has(s.date) &&
        venues.has(s.cinema_id) &&
        s.minutes >= start &&
        s.minutes <= end &&
        (!price ||
          (s.price != null && s.price >= min * 100 && s.price <= max * 100)) &&
        (!types.size || s.fmt.some((t) => types.has(t))) &&
        (live?.screenings[s.id] || s).schedule_status !== "removed",
    );
    if (rows.length)
      results.push({
        m,
        next: Math.min(...rows.map((s) => s.t)),
        rows: sortRows(rows),
      });
  }
  results.sort(
    (a, b) => a.next - b.next || a.m.title.localeCompare(b.m.title, "pl"),
  );
  if (reset) shown = 12;
  $("#status").textContent = results.length
    ? "Filmy: " +
      results.length +
      "　·　Seanse: " +
      results.reduce((n, x) => n + x.rows.length, 0)
    : "Brak seansów. Zmień datę lub filtry.";
  if (!results.length && $("#search").value.trim()) {
    const alert = $("#notify").cloneNode(true);
    alert.removeAttribute("id");
    alert.href +=
      "?usp=pp_url&entry.148891391=" +
      encodeURIComponent($("#search").value.trim());
    alert.textContent = " Ustaw powiadomienie o filmie ↗";
    $("#status").append(alert);
  }
  draw(reset);
}

function scores(m) {
  return ["letterboxd", "filmweb"]
    .map((key) => {
      const r = m.ratings.find((x) => x.source === key);
      if (!r) return "";
      const lb = key === "letterboxd",
        b = r.histogram?.buckets,
        link = safe(r.source_url);
      let chart = "";
      if (lb) {
        const path = /^https:\/\/letterboxd\.com\/film\/[a-z0-9-]+\/$/.test(
          link,
        )
          ? new URL(link).pathname
          : m.film.tmdb_id
            ? "/tmdb/" + Number(m.film.tmdb_id) + "/"
            : null;
        if (path && r.score)
          chart = `<div class="embed" data-embed="https://embed.letterboxd.com${path}embed-histogram/?noTitle=true"><a href="${link}" target="_blank" rel="noopener">Rozkład ocen ↗</a></div>`;
      } else if (b?.length === 10 && Math.max(...b) > 0) {
        chart =
          '<div class="bars">' +
          b
            .map(
              (v, i) =>
                `<i title="${i + 1}/10 · ${v} ocen" style="height:${Math.max(1, (43 * v) / Math.max(...b))}px"></i>`,
            )
            .join("") +
          '</div><div class="ends">1<span>10</span></div>';
      }
      return `<div class="${key}"><a ${link ? 'href="' + link + '" target="_blank" rel="noopener"' : ""}>${lb ? "Letterboxd" : "Filmweb"}</a> <b>${r.score?.toFixed(2).replace(".", ",") ?? "—"}</b><span> / ${lb ? 5 : 10}</span><small>${r.votes != null ? r.votes.toLocaleString("pl") + " ocen" : "Brak ocen"}${r.stale ? " · archiwalne" : ""}</small>${chart}</div>`;
    })
    .join("");
}
function card(m) {
  const el = document.createElement("article"),
    f = m.film;
  const runtime = f.runtime_minutes || m.rows[0].duration_min;
  const meta = [
    f.original_title !== m.title ? f.original_title : null,
    f.film_year,
    f.genres,
    runtime ? runtime + " min" : "",
  ]
    .filter(Boolean)
    .join(" · ");
  const url = safe(m.poster_url);
  el.innerHTML = `<div class="poster">${url ? '<img loading="lazy" alt="" src="' + url + '">' : ""}</div>
 <div class="meta"><h2>${esc(m.title)}</h2><div class="sub">${esc(meta)}</div>
 ${f.director ? "<div>Reż. <b>" + esc(f.director) + "</b></div>" : ""}
 ${f.cast ? "<div>Obsada <b>" + esc(String(f.cast).split(",").slice(0, 3).join(",")) + "</b></div>" : ""}
 ${f.synopsis ? `<p>${esc(f.synopsis)}</p><button class="read-more" hidden aria-expanded="false">Zobacz więcej</button>` : ""}<section>${scores(m)}</section></div>
 <div class="times"><div class="labels"><span>Godz.</span><span>Kino</span><span>Wersja</span><span>Wolne</span><span>Cena</span></div>
 <div class="rail-wrap"><div class="track" hidden aria-hidden="true"><i></i></div>
 <div class="rail" tabindex="0" aria-label="Seanse: ${esc(m.title)}"></div></div>
 <footer><a target="_blank" rel="noopener" href="${$("#notify").href}?usp=pp_url&entry.148891391=${esc(encodeURIComponent(m.title))}">Powiadom o nowych seansach ↗</a></footer></div>`;
  attachScrollbar(el.querySelector(".rail"));
  const toggle = el.querySelector(".read-more");
  if (toggle) {
    const description = toggle.previousElementSibling;
    new ResizeObserver(() => {
      if (!description.classList.contains("full"))
        toggle.hidden =
          description.scrollHeight <= description.clientHeight + 1;
    }).observe(description);
    toggle.onclick = () => {
      const full = description.classList.toggle("full");
      toggle.setAttribute("aria-expanded", full);
      toggle.textContent = full ? "Zwiń opis" : "Zobacz więcej";
    };
  }
  const img = el.querySelector("img");
  if (img) img.onerror = () => img.remove();
  el.querySelectorAll(".embed").forEach((e) => embed.observe(e));
  return el;
}
function attachScrollbar(rail) {
  const track = rail.previousElementSibling;
  const thumb = track.firstElementChild;
  let travel, range, offset;
  function sync() {
    const height = rail.clientHeight;
    range = rail.scrollHeight - height;
    track.hidden = !height || range <= 0;
    if (track.hidden) return;
    const size = Math.max(26, (height * height) / rail.scrollHeight);
    travel = height - size;
    thumb.style.height = size + "px";
    thumb.style.transform =
      "translateY(" + (travel * rail.scrollTop) / range + "px)";
  }
  function drag(e) {
    if (track.hasPointerCapture(e.pointerId) && travel > 0)
      rail.scrollTop =
        ((e.clientY - track.getBoundingClientRect().top - offset) * range) /
        travel;
  }
  track.onpointerdown = (e) => {
    if (e.button !== 0) return;
    track.setPointerCapture(e.pointerId);
    offset =
      e.target === thumb
        ? e.clientY - thumb.getBoundingClientRect().top
        : thumb.offsetHeight / 2;
    drag(e);
  };
  track.onpointermove = drag;
  track.addEventListener(
    "wheel",
    (e) => {
      const before = rail.scrollTop;
      rail.scrollTop +=
        e.deltaY *
        (e.deltaMode === 1 ? 40 : e.deltaMode === 2 ? rail.clientHeight : 1);
      if (before !== rail.scrollTop) e.preventDefault();
    },
    { passive: false },
  );
  rail.onscroll = sync;
  new ResizeObserver(sync).observe(rail);
  new MutationObserver(sync).observe(rail, { childList: true });
}
function slot(s) {
  const c = seats(s),
    color =
      c.ratio < 0
        ? ""
        : c.ratio > 0.75
          ? "free"
          : c.ratio > 0.5
            ? "mid"
            : "low";
  return `<button class="slot" data-id="${esc(s.id)}"><time class="${s.t - Date.now() < 2100000 ? "soon" : ""}">${days.size > 1 ? "<small>" + stamp(s.starts_at).slice(0, 5) + "</small>" : ""}${s.time}</time><b>${esc(cinemas.get(s.cinema_id))} ${s.fmt.length ? "<mark>" + s.fmt.join(" ") + "</mark>" : ""}</b><span>${esc(s.lang)}</span><span class="${color}" title="Wolne miejsca · ${stamp(c.at)}">${c.text}</span><strong title="${s.ticket_price.kind === "estimated" ? "Cena szacunkowa" : "Cena biletu"}">${money(s.price)}</strong></button>`;
}
function draw(reset, appendOnly = false) {
  const keep = new Map(),
    list = $("#list");
  for (const [index, { m, rows }] of results.slice(0, shown).entries()) {
    const el = mounted.get(m) || card(m);
    keep.set(m, el);
    if (list.children[index] !== el)
      list.insertBefore(el, list.children[index] || null);
    if (appendOnly && mounted.has(m)) continue;
    const rail = el.querySelector(".rail");
    const scroll = rail.scrollTop,
      focus = rail.contains(document.activeElement)
        ? document.activeElement.dataset.id
        : null;
    const anchor =
      scroll > 0 ? [...rail.children].find((x) => x.offsetTop >= scroll) : null;
    const delta = anchor ? anchor.offsetTop - scroll : 0;
    rail.innerHTML = rows.map(slot).join("");
    if (focus)
      Array.from(rail.children)
        .find((x) => x.dataset.id === focus)
        ?.focus({ preventScroll: true });
    const restored =
      anchor &&
      Array.from(rail.children).find((x) => x.dataset.id === anchor.dataset.id);
    rail.scrollTop = reset ? 0 : restored ? restored.offsetTop - delta : scroll;
  }
  for (const [m, el] of mounted)
    if (!keep.has(m)) {
      el.querySelectorAll(".embed").forEach((e) => embed.unobserve(e));
      el.remove();
    }
  mounted = keep;
  moreFilms.disconnect();
  if (shown < results.length && list.lastElementChild)
    moreFilms.observe(list.lastElementChild);
}
const moreFilms = new IntersectionObserver(
  (entries) => {
    if (
      shown >= results.length ||
      !entries.some(
        (entry) =>
          entry.isIntersecting && entry.target === $("#list").lastElementChild,
      )
    )
      return;
    shown += 12;
    draw(false, true);
  },
  { rootMargin: "0px 0px 700px 0px" },
);
function detail(id) {
  openId = id;
  const s = byId.get(id),
    c = s && seats(s),
    q = s?.ticket_price,
    url = safe(s?.booking_url || s?.booking_fallback_url);
  $("#detail").innerHTML = !s
    ? "<p>Seans już niedostępny.</p>"
    : `<h2>${esc(cinemas.get(s.cinema_id))}</h2><p>${stamp(s.starts_at)} · ${esc(s.lang)} ${s.fmt.join(" ")}</p>
 <h4>Wolne miejsca</h4>${c.text}<small>${c.at ? "Ostatni pomiar: " + stamp(c.at) : ""}</small>
 <h4>Cena biletu</h4>${s.price == null ? "Cena niezweryfikowana" : money(s.price) + (q.kind === "estimated" ? " · szacunkowa" : "")}<small>${q.checked_at ? "Sprawdzono: " + stamp(q.checked_at) : ""}${q.stale ? " · starsze dane" : ""}</small><p>Ostateczna cena i dostępność na stronie kina. Mogą obowiązywać opłaty serwisowe.</p>
 ${url && s.t > Date.now() && (live?.screenings[id] || s).schedule_status !== "removed" ? '<a class="reserve" href="' + url + '" target="_blank" rel="noopener">Przejdź do kina ↗</a>' : "Rezerwacja niedostępna"}`;
}
$("#list").onclick = (e) => {
  const s = e.target.closest(".slot");
  if (s) {
    detail(s.dataset.id);
    $("dialog").showModal();
  }
};
$("#close").onclick = () => $("dialog").close();
$("dialog").onclick = (e) => {
  if (e.target === $("dialog")) e.target.close();
};
$("#search").oninput = () => filter();
$("#groups").onchange = (e) => {
  const t = e.target;
  for (const x of t.value === "group"
    ? t.closest("div").querySelectorAll("input:not([value=group])")
    : [t])
    t.checked ? venues.add(x.value) : venues.delete(x.value);
  groups();
  filter();
};
$("#allCinemas").onclick = () => {
  if (data) {
    venues = venues.size === cinemas.size ? new Set() : new Set(cinemas.keys());
    groups();
    filter();
  }
};
$("#more").onclick = () => {
  if (data) {
    expanded = !expanded;
    genreList();
  }
};
for (const [id, set] of [
  ["#genres", genres],
  ["#formats", types],
])
  $(id).onchange = ({ target: t }) => {
    t.checked ? set.add(t.value) : set.delete(t.value);
    filter();
  };
$("#ranges").oninput = (e) => {
  const [l, h] = e.target.parentElement.children;
  if (h && +l.value > +h.value)
    e.target.value = e.target === l ? h.value : l.value;
  filter();
};
$("#ranges").onclick = (e) => {
  if (!e.target.matches(".range")) return;
  const [lo, hi] = e.target.children;
  const rect = e.target.getBoundingClientRect();
  const value =
    +lo.min + ((lo.max - lo.min) * (e.clientX - rect.left)) / rect.width;
  const handle =
    hi && Math.abs(value - hi.value) < Math.abs(value - lo.value) ? hi : lo;
  handle.value = value;
  handle.dispatchEvent(new Event("input", { bubbles: true }));
};
$("#clear").onclick = () => {
  if (data) {
    $("#search").value = "";
    genres.clear();
    types.clear();
    expanded = false;
    controls();
    filter();
  }
};
$("nav").onclick = (e) => {
  const d = e.target.closest("button")?.dataset.date;
  if (!d) return;
  if (days.size === data.dates.length) days.clear();
  if (days.has(d) && days.size > 1) days.delete(d);
  else days.add(d);
  calendar();
  filter();
};
$("#allDays").onclick = () => {
  if (data) {
    days = new Set(
      days.size === data.dates.length
        ? [
            data.dates.find((x) => x.date >= day(Date.now()))?.date ||
              data.dates[0].date,
          ]
        : data.dates.map((x) => x.date),
    );
    calendar();
    filter();
  }
};
$("#sort").onclick = (e) => {
  if (e.target.dataset.sort) {
    sort = e.target.dataset.sort;
    $$("[data-sort]").forEach((x) => x.classList.toggle("on", x === e.target));
    filter();
  }
};
async function read(name) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 12000);
  try {
    const r = await fetch("./v1/" + name + ".json", {
      cache: "no-store",
      signal: controller.signal,
    });
    if (!r.ok) throw Error(name + " HTTP " + r.status);
    return [
      await r.json(),
      r.headers.get("X-Preview-Saved") === "1" ||
        r.headers.get("X-Stage-Fallback") === "1",
    ];
  } finally {
    clearTimeout(timeout);
  }
}
let refreshTimer,
  rendered = false;
async function refresh() {
  clearTimeout(refreshTimer);
  $("#retry").hidden = true;
  try {
    const initial = !rendered;
    let fallback = false;
    if (initial) {
      $("#status").textContent = "Pobieranie repertuaru…";
      const [w, old] = await read("programme");
      fallback = old;
      live = null;
      setup(w);
      filter(false);
      rendered = true;
      $("#stamp").textContent = "Zapisane dane · " + stamp(data.as_of);
    }
    const [v, saved] = await read("availability").catch(() => [null, true]);
    fallback ||= saved;
    if ((!initial || v) && v?.revision !== data.revision) {
      const [w, old] = await read("programme");
      fallback ||= old;
      if (w.revision !== data?.revision) setup(w);
    }
    live = v?.screenings && v.revision === data.revision ? v : null;
    if (
      [...days].every((d) => d < day(Date.now())) &&
      data.dates.some((x) => x.date === day(Date.now()))
    ) {
      days = new Set([day(Date.now())]);
      calendar();
    }
    const stampEl = $("#stamp");
    stampEl.textContent =
      (fallback ||
      !live ||
      live.snapshot ||
      Date.now() - Date.parse(live.as_of) > 180000
        ? "Zapisane dane · "
        : "Miejsca · ") + stamp(live?.as_of || data.as_of);
    stampEl.title = "Repertuar: " + stamp(data.as_of);
    filter(false);
    if ($("dialog").open) detail(openId);
  } catch (error) {
    console.error("Repertuar", error);
    if (!rendered) {
      data = null;
      $("#status").textContent =
        error.name === "AbortError"
          ? "Serwer nie odpowiedział w ciągu 12 sekund."
          : "Nie udało się wczytać repertuaru.";
      $("#retry").hidden = false;
    } else
      $("#stamp").textContent =
        "Zapisane dane · " + stamp(live?.as_of || data.as_of);
  } finally {
    refreshTimer = setTimeout(refresh, live?.snapshot ? 180000 : 45000);
  }
}
for (const b of $$("#mobile button"))
  b.onclick = () => {
    for (const panel of $$("aside"))
      panel.classList.toggle(
        "open",
        panel.id === b.dataset.panel && !panel.classList.contains("open"),
      );
    for (const btn of $$("#mobile button"))
      btn.setAttribute(
        "aria-expanded",
        $("#" + btn.dataset.panel).classList.contains("open"),
      );
  };
clearTimeout(window.startupTimer);
$("#retry").onclick = refresh;
refresh();
