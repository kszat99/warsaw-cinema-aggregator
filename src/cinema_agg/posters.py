"""Conservative poster selection and an offline, inspectable review artifact."""

import html
import json
import re
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlsplit

import httpx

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


def title_key(value):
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
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            self.cache = data.get("entries", {}) if data.get("version") == 2 else {}
        except (OSError, ValueError, AttributeError):
            self.cache = {}

    def save_cache(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps({"version": 2, "entries": self.cache}, ensure_ascii=False, indent=2), encoding="utf-8")

    async def resolve(self, title_raw):
        titles = clean_title_search_candidates(title_raw)
        year_match = re.search(r"\((19\d{2}|20\d{2})\)", title_raw)
        year = year_match.group(1) if year_match else None
        key = json.dumps([titles, year], ensure_ascii=False)
        cached = self.cache.get(key)
        if isinstance(cached, dict) and time.time() - cached.get("checked_at", 0) < 7 * 86400:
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
            match = choose_match(results, titles, year)
            if match and year:
                poster = match["poster_path"]
                if re.fullmatch(r"/[A-Za-z0-9_.-]+", poster):
                    decision.update(url=f"https://image.tmdb.org/t/p/w342{poster}", source="tmdb", reason="Unique exact title match" + (" and supplied year" if year else "; production year unverified"), tmdb_id=match["id"], matched_title=match.get("title"), release_date=match.get("release_date"))
            elif match:
                decision.update(reason="Exact title candidate found, but no production year to verify identity", candidate_tmdb_id=match["id"])
        except (httpx.HTTPError, ValueError, TypeError):
            return {**decision, "reason": "TMDB lookup failed; retry on next run"}
        self.cache[key] = decision
        return decision


async def enrich_posters(screenings, service, overrides=None):
    """Keep per-screening provider association; never share images by title alone."""
    overrides = overrides or {}
    resolved = {}
    review = []
    for screening in screenings:
        override_key = f"{screening.cinema_id}|{screening.title_raw}"
        override = safe_image(overrides.get(override_key))
        provider = safe_image(screening.poster_url)
        if override or provider:
            decision = {"url": override or provider, "source": "override" if override else "cinema", "reason": "Explicit reviewed correction" if override else "Image supplied by cinema adapter; visual review recommended"}
        else:
            if screening.title_raw not in resolved:
                resolved[screening.title_raw] = await service.resolve(screening.title_raw)
            decision = resolved[screening.title_raw]
        screening.poster_url = decision["url"]
        review.append({"cinema": screening.cinema_name, "cinema_id": screening.cinema_id, "title": screening.title_raw, "starts_at": screening.starts_at.isoformat(), "booking_url": screening.booking_url, **decision})
    return review


def write_review(rows, directory):
    directory.mkdir(parents=True, exist_ok=True)
    directory.joinpath("posters.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    cards = []
    seen = set()
    for row in rows:
        key = (row["cinema_id"], row["title"], row["url"])
        if key in seen:
            continue
        seen.add(key)
        esc = lambda value: html.escape(str(value or ""), quote=True)
        image = f'<img loading="lazy" referrerpolicy="no-referrer" src="{esc(row["url"])}">' if row["url"] else '<div class="missing">No confident poster</div>'
        link = row.get("booking_url")
        booking = f'<a rel="noreferrer" href="{esc(link)}">Check cinema booking page</a>' if safe_image(link) else ''
        cards.append(f'<article data-missing="{str(not bool(row["url"])).lower()}">{image}<h2>{esc(row["title"])}</h2><p>{esc(row["cinema"])}</p><p>{esc(row["source"])}: {esc(row["reason"])}</p>{booking}</article>')
    page = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>Poster review</title><style>body{font:16px system-ui;background:#eee;margin:24px}main{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:20px}article{background:white;padding:16px}img,.missing{width:100%;height:300px;object-fit:contain}h2{font-size:20px}</style><h1>Poster review</h1><p>One card per cinema/title/image. Cinema images are preferred; TMDB fallback requires a supplied production year. Images load from their source when you open this file.</p><input id="filter" placeholder="Search title or cinema" aria-label="Search review" style="padding:12px;margin-bottom:20px;width:80%"><label style="display:block;margin-bottom:20px"><input type="checkbox" id="missing-only"> Only entries without a confident poster</label><main>' + ''.join(cards) + '</main><script>const search=document.getElementById("filter"),missing=document.getElementById("missing-only");function applyFilters(){const q=search.value.toLocaleLowerCase();document.querySelectorAll("article").forEach(card=>card.hidden=!(card.textContent.toLocaleLowerCase().includes(q)&&(!missing.checked||card.dataset.missing==="true")));}search.addEventListener("input",applyFilters);missing.addEventListener("change",applyFilters);</script>'
    directory.joinpath("index.html").write_text(page, encoding="utf-8")
