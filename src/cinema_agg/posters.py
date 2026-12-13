"""Conservative poster selection and an offline, inspectable review artifact."""

import html
import json
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from .film_store import without_descriptions

from .normalize import clean_title_search_candidates


def safe_image(value):
    if not isinstance(value, str):
        return None
    try:
        parts = urlsplit(value)
        hostname = parts.hostname
    except ValueError:
        return None
    if parts.scheme not in ("https", "http") or not hostname or parts.username or parts.password:
        return None
    if any(word in parts.path.lower() for word in ("placeholder", "no-poster", "noimage")):
        return None
    return value


def title_key(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    return " ".join(re.findall(r"\w+", "".join(c for c in value if not unicodedata.combining(c))))


def choose_match(results, titles, year=None):
    """Require an exact title and a unique movie, optionally constrained by known year."""
    keys = {title_key(t) for t in titles}
    matches = {}
    for result in results:
        if not result.get("poster_path") or not result.get("id"):
            continue
        if not any(title_key(result.get(field, "")) in keys for field in ("title", "original_title")):
            continue
        if year and not str(result.get("release_date", "")).startswith(str(year)):
            continue
        matches[result["id"]] = result
    return next(iter(matches.values())) if len(matches) == 1 else None


class PosterService:
    def __init__(self, api_key, cache_path=Path("dist/poster_cache.json")):
        self.api_key = api_key
        self.cache_path = cache_path
        try:
            data = without_descriptions(json.loads(cache_path.read_text(encoding="utf-8")))
            self.cache = data.get("entries", {}) if data.get("version") == 2 else {}
        except (OSError, ValueError, AttributeError):
            self.cache = {}

    def save_cache(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps({"version": 2, "entries": self.cache}, ensure_ascii=False, indent=2), encoding="utf-8")

    async def resolve(self, title_raw, original_title=None):
        titles = clean_title_search_candidates(title_raw)
        if original_title and original_title not in titles:
            titles.append(original_title)
        year_match = re.search(r"\((19\d{2}|20\d{2})\)", title_raw)
        year = year_match.group(1) if year_match else None
        key = json.dumps([titles, year], ensure_ascii=False)
        cached = self.cache.get(key)
        if isinstance(cached, dict) and not cached.get("url") and cached.get("candidate_tmdb_id"):
            confirmed = next((c for c in cached.get("candidates", [])
                              if c.get("id") == cached["candidate_tmdb_id"] and c.get("exact_title")), None)
            if confirmed:
                cached.update(url=confirmed["url"], source="tmdb",
                              reason="Unique exact title match; year not supplied",
                              tmdb_id=confirmed["id"], matched_title=confirmed["title"],
                              release_date=confirmed["release_date"])
        if (isinstance(cached, dict) and time.time() - cached.get("checked_at", 0) < 7 * 86400
                and ("candidates" in cached or cached.get("url") or not self.api_key)):
            return cached
        decision = {"url": None, "source": "placeholder", "reason": "No confident match", "checked_at": time.time()}
        if not self.api_key:
            return {**decision, "reason": "TMDB key unavailable; provider image missing"}
        results = []
        try:
            async with httpx.AsyncClient(timeout=10) as client:
                for title in titles[:3]:
                    params = {"api_key": self.api_key, "query": title, "language": "pl-PL", "include_adult": "false"}
                    if year:
                        params["primary_release_year"] = year
                    response = await client.get("https://api.themoviedb.org/3/search/movie", params=params)
                    response.raise_for_status()
                    results.extend(response.json().get("results", []))
                if year and original_title and not results:
                    # Expose a conflicting candidate for review; keep year strict.
                    response = await client.get("https://api.themoviedb.org/3/search/movie", params={"api_key": self.api_key, "query": original_title, "language": "pl-PL", "include_adult": "false"})
                    response.raise_for_status()
                    results.extend(response.json().get("results", []))
            match = choose_match(results, titles, year)
            candidates = {}
            keys = {title_key(t) for t in titles}
            for result in results:
                poster = result.get("poster_path", "") or ""
                identity = result.get("id")
                if not isinstance(identity, int) or identity <= 0:
                    continue
                if not re.fullmatch(r"/[A-Za-z0-9_.-]+", poster):
                    continue
                exact = any(title_key(result.get(field, "") or "") in keys
                            for field in ("title", "original_title"))
                candidates[identity] = {
                    "id": identity, "title": result.get("title", ""),
                    "original_title": result.get("original_title", ""),
                    "release_date": result.get("release_date", "") or "",
                    "exact_title": exact,
                    "url": f"https://image.tmdb.org/t/p/w342{poster}",
                    "tmdb_url": f"https://www.themoviedb.org/movie/{identity}",
                }
            # Exact labels sort first. Only dropped plausible rivals prevent verification.
            decision["truncated"] = sum(c["exact_title"] for c in candidates.values()) > 5
            decision["candidates"] = sorted(candidates.values(), key=lambda c:
                                            (c["exact_title"], c["release_date"]), reverse=True)[:5]
            if not match and year and any(c["exact_title"] and not c["release_date"].startswith(str(year)) for c in candidates.values()):
                decision["reason"] = "Exact title candidate conflicts with supplied production year; review required"
            if match:
                poster = match["poster_path"]
                if re.fullmatch(r"/[A-Za-z0-9_.-]+", poster):
                    decision.update(url=f"https://image.tmdb.org/t/p/w342{poster}", source="tmdb", reason="Unique exact title match" + (" and supplied year" if year else "; production year unverified"), tmdb_id=match["id"], matched_title=match.get("title"), release_date=match.get("release_date"))
        except (httpx.HTTPError, ValueError, TypeError):
            return {**decision, "reason": "TMDB lookup failed; retry on next run"}
        self.cache[key] = decision
        return decision


def film_title(title: str) -> str:
    """Strip known exhibition labels, preserving substantive title/subtitle words."""
    title = html.unescape(title)
    title = re.sub(r"^(?:Villeneuve|Tilda Filmgoing|Poranek dla dzieci)\s*:\s*", "", title, flags=re.I)
    title = re.sub(r"\s*[-–]\s*wersja rozszerzona(?:\s+Infinity Vision)?\s*$", "", title, flags=re.I)
    title = re.sub(r"\s*\[(?:english friendly|pokaz z prelekcją)\]\s*$", "", title, flags=re.I)
    title = re.sub(r"\(\s*(?:19\d{2}|20\d{2}|Kultura|Rejs|Mała Sala|Duża Sala|Sala [A-D])\s*\)", "", title, flags=re.I)
    title = re.sub(r"\s*\|\s*(?:Młode Horyzonty|DKF|Kino Seniora|Polityczny Klub Filmowy).*$", "", title, flags=re.I)
    title = re.sub(r"(?:\s+|\s*[-–]\s*)(?:ukraiński dubbing|dubbing|napisy|lektor|IMAX|3D|2D|UA)\s*$", "", title, flags=re.I)
    return title.strip()


# Reviewed aliases for this repertoire, not general transliteration/fuzzy matching.
FILM_ALIASES = {
    ("57", "veriti"): ("Verity. Coraz większy mrok", "2026"),
    ("57", "resident evil oselia zla"): ("Resident Evil", None),
    ("amondo", "człowiek słon"): ("The Elephant Man", "1980"),
    ("amondo", "do utraty tchu"): ("Breathless", "1960"),
}


def film_identity(screening, details=None):
    if details and details.get("production_year") and details.get("original_title") and details.get("director"):
        return details["display_title"], str(details["production_year"])
    title = film_title(screening.title_raw)
    year_match = re.search(r"\((19\d{2}|20\d{2})\)", screening.title_raw)
    year = year_match.group(1) if year_match else None
    alias = FILM_ALIASES.get((screening.cinema_id, title_key(title)))
    if alias and (not year or not alias[1] or year == alias[1]):
        return alias
    return title, year


async def enrich_posters(screenings, service, overrides=None, film_details=None):
    """Resolve a poster once per conservative title/year group, across venues."""
    overrides = overrides or {}
    film_details = film_details or {}
    def details_for(screening):
        return film_details.get(f"{screening.cinema_id}|{screening.title_raw}", {})
    ordinals = {id(screening): index for index, screening in enumerate(screenings)}
    grouped = {}
    years_by_title = {}
    for screening in screenings:
        display_title, year = film_identity(screening, details_for(screening))
        title = title_key(display_title)
        years_by_title.setdefault(title, set())
        if year:
            years_by_title[title].add(year)
        grouped.setdefault((title, year), []).append(screening)
    groups = {}
    for (title, year), members in grouped.items():
        known = years_by_title[title]
        # Missing years can join a sole known year; conflicting years stay separate.
        resolved_year = year or (next(iter(known)) if len(known) == 1 else None)
        groups.setdefault((title, resolved_year), []).extend(members)
    review = []
    for (title, year), members in groups.items():
        metadata = list({details_for(s)["source_url"]: details_for(s) for s in members if details_for(s)}.values())
        primary = metadata[0] if metadata else {}
        if primary:
            from .provider_films import merge_provider
            primary = merge_provider(primary, metadata)
        detail_posters = [safe_image(m.get("poster_url")) for m in metadata if safe_image(m.get("poster_url"))]
        candidates = {}
        corrections = []
        for screening in members:
            override = safe_image(overrides.get(f"{screening.cinema_id}|{screening.title_raw}"))
            if override and override not in corrections:
                corrections.append(override)
            image = safe_image(details_for(screening).get("poster_url")) or safe_image(screening.poster_url)
            if image:
                source = candidates.setdefault(image, set())
                source.add(screening.cinema_name)
        # Prefer the provider image corroborated by most distinct venues; stable tie-break.
        alternatives = [{"url": image, "cinemas": sorted(names)} for image, names in sorted(candidates.items(), key=lambda item: (-len(item[1]), item[0]))]
        if corrections or alternatives or detail_posters:
            url = corrections[0] if corrections else (detail_posters[0] if detail_posters else alternatives[0]["url"])
            decision = {"url": url, "source": "override" if corrections else "cinema", "reason": "Reviewed correction shared across matching screenings" if corrections else "Cinema-provided image shared across matching screenings; visual verification recommended"}
        else:
            display = film_identity(members[0], details_for(members[0]))[0]
            lookup_title = display + (f" ({year})" if year else "")
            decision = await service.resolve(lookup_title, original_title=primary["original_title"]) if primary.get("original_title") else await service.resolve(lookup_title)
        for screening in members:
            screening.poster_url = decision["url"]
        names = sorted({s.cinema_name for s in members})
        links = list({(s.cinema_name, s.booking_url): {"cinema": s.cinema_name, "url": s.booking_url, "starts_at": s.starts_at.isoformat(), "title_raw": s.title_raw} for s in members if s.booking_url}.values())
        review.append({"screening_ordinals": [ordinals[id(s)] for s in members], "film_key": json.dumps([title, year]), "title": film_identity(members[0], details_for(members[0]))[0], "year": year, "cinema": ", ".join(names), "cinema_id": members[0].cinema_id, "cinemas": names, "screening_count": len(members), "booking_url": members[0].booking_url, "booking_links": links, "alternatives": alternatives, "film_metadata": primary, "metadata_sources": metadata, "identity_note": "Exact cleaned title; verify identity visually" if not year else "Exact cleaned title and supplied year", **decision})
    return review


def write_review(rows, directory, scope_note=None):
    rows = without_descriptions(rows)
    directory.mkdir(parents=True, exist_ok=True)
    directory.joinpath("posters.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = []
    seen = set()
    for row in rows:
        key = row.get("film_key") or (row["cinema_id"], row["title"], row["url"])
        if key in seen:
            continue
        seen.add(key)
        esc = lambda value: html.escape(str(value or ""), quote=True)
        image = f'<img loading="lazy" referrerpolicy="no-referrer" src="{esc(row["url"])}">' if row["url"] else '<div class="missing">No confident poster</div>'
        link = row.get("booking_url")
        booking = f'<a rel="noreferrer" href="{esc(link)}">Check cinema booking page</a>' if safe_image(link) else ''
        alternatives = ''.join(f'<p>{esc(", ".join(candidate["cinemas"]))}</p><img loading="lazy" referrerpolicy="no-referrer" src="{esc(candidate["url"])}">' for candidate in row.get("alternatives", []))
        details = f'<details><summary>Poster sources and alternatives ({len(row.get("alternatives", []))})</summary>{alternatives}</details>' if alternatives else ''
        suggestions = ''
        if not row['url']:
            for candidate in row.get('candidates', []):
                match_label = 'Exact title; identity unverified' if candidate['exact_title'] else 'Approximate search result; identity unverified'
                suggestions += f'<section><h3>{esc(candidate["title"])} ({esc(candidate["release_date"][:4] or "year unknown")})</h3><p>{esc(candidate["original_title"])} — {match_label}</p><img loading="lazy" referrerpolicy="no-referrer" src="{esc(candidate["url"])}"><a href="{esc(candidate["tmdb_url"])}" rel="noreferrer">View on TMDB · ID {candidate["id"]}</a></section>'
            if suggestions:
                suggestions = '<h3>Potential candidates — not selected</h3><p>Exact titles first, newest first within each category.</p>' + suggestions
            else:
                suggestions = '<p>No candidate images returned.</p>'
        links = ''.join(f'<li><a href="{esc(link["url"])}" rel="noreferrer">{esc(link["cinema"])} · {esc(link.get("starts_at", ""))} · {esc(link.get("title_raw", ""))}</a></li>' for link in row.get('booking_links', []) if safe_image(link['url']))
        if links:
            booking = '<details><summary>Booking links for included screenings</summary><ul>' + links + '</ul></details>'
        metadata = row.get('film_metadata', {})
        if not metadata and row.get('metadata_reason'):
            details += '<p>Film metadata: ' + esc(row['metadata_reason']) + '</p>'
        required = {'director': 'director', 'runtime_minutes': 'runtime', 'genres': 'genre', 'cast': 'cast'}
        absent = [caption for field, caption in required.items() if not metadata.get(field)]
        metadata_state = 'missing' if not any(metadata.get(field) for field in required) else ('incomplete' if absent else 'complete')
        facts = []
        for key, caption in [('production_year', 'Production year'), ('release_year', 'Original film release year (TMDB)'), ('original_title', 'Original title'), ('director', 'Director'), ('cast', 'Lead cast'), ('genres', 'Genres'), ('runtime_minutes', 'Base-film runtime (minutes)' if metadata.get('runtime_scope') == 'base_film' else 'Runtime (minutes)')]:
            if metadata.get(key):
                facts.append(f'<dt>{caption}</dt><dd>{esc(metadata[key])}</dd>')
        if metadata.get('conflicts'):
            facts.append('<dt>Source disagreement</dt><dd>Cinema year differs from the verified film release year; both are retained.</dd>')
        enrichment = '<dl>' + ''.join(facts) + '</dl>' if facts else ''
        if absent:
            enrichment += '<p><strong>Missing metadata:</strong> ' + esc(', '.join(absent)) + '</p>'
        if metadata.get('runtime_scope') == 'base_film' and any('wersja rozszerzona' in b.get('title_raw', '').casefold() for b in row.get('booking_links', [])):
            enrichment += '<p>Extended edition: metadata describes the underlying film. Extended-cut runtime is not verified.</p>'
        for source in row.get('metadata_sources', []):
            if safe_image(source.get('source_url')):
                enrichment += f'<p><a rel="noreferrer" href="{esc(source["source_url"])}">Film details · {esc(source["cinema_id"])}</a></p>'
        cards.append(f'<article data-missing="{str(not bool(row["url"])).lower()}" data-metadata="{metadata_state}" data-conflict="{str(bool(metadata.get("conflicts"))).lower()}">{image}<h2>{esc(row["title"])}</h2><p>{esc(row["cinema"])}</p><p>{esc(row["source"])}: {esc(row["reason"])}</p>{enrichment}{booking}{details}{suggestions}</article>')
    page = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Poster review</title><style>body{font:16px system-ui;background:#eee;margin:24px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px}article{background:white;padding:16px}img,.missing{width:100%;height:300px;object-fit:contain}h2{font-size:20px}</style><h1>Poster review</h1><p>One card per film group. Posters are shared across matching screenings; conflicting supplied years stay separate. Cinema images are preferred; Unique exact-title TMDB matches are accepted; ambiguous results remain suggestions. Images load from their source when you open this file.</p><input id="filter" placeholder="Search title or cinema" aria-label="Search review" style="padding:12px;margin-bottom:20px;width:80%"><label style="display:block;margin-bottom:20px"><input type="checkbox" id="missing-only"> Only entries without a confident poster</label><label for="metadata-filter">Movie metadata: </label><select id="metadata-filter"><option value="all">All films</option><option value="missing">No movie metadata</option><option value="gaps">Missing or incomplete metadata</option><option value="incomplete">Incomplete metadata only</option><option value="complete">Complete metadata</option><option value="conflict">Source disagreements</option></select><p id="result-count" role="status" aria-live="polite"></p><main>' + ''.join(cards) + '</main><script>const search=document.getElementById("filter"),missing=document.getElementById("missing-only"),metadataFilter=document.getElementById("metadata-filter"),counter=document.getElementById("result-count");function applyFilters(){const q=search.value.toLocaleLowerCase(),mode=metadataFilter.value,cards=[...document.querySelectorAll("article")];let visible=0;cards.forEach(card=>{const state=card.dataset.metadata;const matches=mode==="all"||(mode==="gaps"&&state!=="complete")||(mode==="conflict"&&card.dataset.conflict==="true")||state===mode;card.hidden=!(card.textContent.toLocaleLowerCase().includes(q)&&(!missing.checked||card.dataset.missing==="true")&&matches);if(!card.hidden)visible++;});counter.textContent=visible+" of "+cards.length+" films shown";}search.addEventListener("input",applyFilters);missing.addEventListener("change",applyFilters);metadataFilter.addEventListener("change",applyFilters);applyFilters();</script>'
    page += '<footer><p>Candidate metadata and images: <a href="https://www.themoviedb.org/">TMDB</a>. This review uses the TMDB API but is not endorsed or certified by TMDB.</p></footer>'
    if scope_note:
        page = page.replace('<h1>Poster review</h1>', '<h1>Poster review</h1><p>' + html.escape(scope_note) + '</p>')
    directory.joinpath("index.html").write_text(page, encoding="utf-8")
