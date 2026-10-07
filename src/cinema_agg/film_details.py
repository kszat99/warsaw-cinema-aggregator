"""Cached, read-only cinema film metadata for the independent poster review."""

import asyncio
import json
import re
import time
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup

from .posters import film_title, safe_image, title_key

HOSTS = {"muranow": "kinomuranow.pl", "iluzjon": "www.iluzjon.fn.org.pl"}


def detail_url(url, cinema):
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    prefix = "/film/" if cinema == "muranow" else "/filmy/info/"
    if (
        p.scheme != "https"
        or p.netloc != HOSTS.get(cinema)
        or not p.path.startswith(prefix)
        or p.username
        or p.password
    ):
        return None
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def clean(value):
    return " ".join(value.split()).strip()


def parse_details(html, url, cinema):
    if not detail_url(url, cinema):
        raise ValueError("Unapproved film detail URL")
    soup = BeautifulSoup(html, "lxml")
    heading = soup.select_one("h1" if cinema == "muranow" else "h2")
    if not heading:
        raise ValueError("Film heading missing")
    title = clean(heading.get_text(" ", strip=True))
    # Explicit programme names retain their full label on the screening record.
    quoted = re.match(r'^["„](.+?)["”]\s+(?:pokaz|w ramach)\b', title, re.I)
    display = quoted[1] if quoted else title
    fields = {}
    if cinema == "muranow":
        for name, selector in {
            "original_title": "field-movie-original-title",
            "production_year": "field-movie-production-year",
            "director": "field-movie-director",
            "runtime_minutes": "field-movie-duration",
            "cast": "field-movie-cast",
        }.items():
            node = soup.select_one(".field--name-" + selector)
            fields[name] = (
                clean(
                    " ".join(
                        n.get_text(" ", strip=True) for n in node.select(".field__item")
                    )
                )
                if node
                else ""
            )
        body = soup.select_one(".field--name-body")
        posters = [
            i
            for i in soup.select("img.image-style-wide")
            if re.search(r"plakat|poster", str(i.get("src", "")), re.I)
        ]
    else:
        labels = {
            "Tytuł oryg.": "original_title",
            "Rok produkcji": "production_year",
            "Reżyseria": "director",
            "Czas trwania": "runtime_minutes",
            "Obsada": "cast",
        }
        for node in soup.find_all("dt"):
            name = labels.get(node.get_text(strip=True).rstrip(":"))
            value = node.find_next_sibling("dd")
            if name and value:
                fields[name] = clean(value.get_text(" ", strip=True))
        body = next((p.parent for p in soup.select("p.wp-block-paragraph")), None)
        posters = soup.select(".plakat img")
    year = re.fullmatch(r"(?:18|19|20)\d{2}", fields.get("production_year", ""))
    runtime = re.fullmatch(r"(\d{1,4})\s*min\.?", fields.get("runtime_minutes", ""))
    # Only the explicit poster field or filename; never gallery stills/banners.
    base = "https://www.iluzjon.fn.org.pl/" if cinema == "iluzjon" else url
    image = (
        safe_image(urljoin(base, str(posters[0].get("src", ""))))
        if len(posters) == 1
        else None
    )
    paragraphs = []
    if body:
        for bad in body.select("script,style,form"):
            bad.decompose()
        paragraphs = [clean(p.get_text(" ", strip=True)) for p in body.find_all("p")]
        # Programme introductions and press quotes are not plot descriptions.
        marker = next(
            (i for i, p in enumerate(paragraphs) if p.casefold() == "o filmie:"), None
        )
        if marker is not None:
            paragraphs = paragraphs[marker + 1 :]
        paragraphs = [
            p
            for p in paragraphs
            if len(p) > 60
            and not any(
                t in p.casefold()
                for t in (
                    "zaprasza",
                    "spotkania filozoficzne to",
                    "opis dystrybucyjny",
                    "głosy prasy",
                    "berlinale",
                    "nominowany do oscara",
                    "wizualnie olśniewająca",
                    "po raz pierwszy na kinowym ekranie",
                    "trafi do kin",
                )
            )
        ]
    # A brief attributed source excerpt, not an invented or AI-written synopsis.
    words = (paragraphs[0] if paragraphs else "").split()
    excerpt = " ".join(words[:24]) + ("…" if len(words) > 24 else "")
    return {
        "display_title": display,
        "source_title": title,
        "original_title": fields.get("original_title") or None,
        "production_year": int(year[0]) if year else None,
        "director": fields.get("director") or None,
        "runtime_minutes": int(runtime[1])
        if runtime and 0 < int(runtime[1]) <= 1440
        else None,
        "cast": fields.get("cast") or None,
        "poster_url": image,
        "synopsis_excerpt": excerpt or None,
        "synopsis_kind": "attributed_source_excerpt",
        "source_url": url,
        "cinema_id": cinema,
        "checked_at": time.time(),
        "parser_version": 2,
    }


class FilmDetailService:
    def __init__(self, cache_path):
        self.cache_path = Path(cache_path)
        try:
            self.cache = json.loads(self.cache_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.cache = {}
        if not isinstance(self.cache, dict):
            self.cache = {}
        self.errors = []

    def save(self):
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self.cache, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    async def read(self, client, url, cinema, repertoire=False):
        # Manual approved-host redirects only; do not follow links into booking/auth.
        for _ in range(3):
            if repertoire:
                if url != "https://kinomuranow.pl/repertuar":
                    raise ValueError("Unapproved repertoire URL")
            elif not detail_url(url, cinema):
                raise ValueError("Unapproved film URL")
            response = await client.get(url, follow_redirects=False)
            if response.status_code in {301, 302, 303, 307, 308}:
                url = urljoin(url, response.headers.get("Location", ""))
                continue
            response.raise_for_status()
            if response.status_code != 200 or len(response.content) > 2_000_000:
                raise ValueError("Unexpected or oversized film page")
            await asyncio.sleep(1)
            return response.text, url
        raise ValueError("Film page redirect limit")

    async def enrich(self, screenings):
        result = {}
        failed_urls = set()
        async with httpx.AsyncClient(timeout=15) as client:
            links = {}
            if any(s.cinema_id == "muranow" for s in screenings):
                cached = self.cache.get("repertoire", {})
                if time.time() - cached.get("checked_at", 0) < 3600:
                    links = cached.get("links", {})
                else:
                    try:
                        text, _ = await self.read(
                            client, "https://kinomuranow.pl/repertuar", "muranow", True
                        )
                        soup = BeautifulSoup(text, "lxml")
                        for item in soup.select(".movie-calendar-info"):
                            heading = item.select_one(".movie-calendar-info__title")
                            link = item.select_one("a.c-button-tickets--movie-link")
                            if heading and link:
                                url = detail_url(
                                    urljoin(
                                        "https://kinomuranow.pl",
                                        str(link.get("href", "")),
                                    ),
                                    "muranow",
                                )
                                if url:
                                    key = title_key(
                                        film_title(heading.get_text(" ", strip=True))
                                    )
                                    links.setdefault(key, [])
                                    if url not in links[key]:
                                        links[key].append(url)
                        self.cache["repertoire"] = {
                            "checked_at": time.time(),
                            "links": links,
                        }
                    except (httpx.HTTPError, ValueError) as error:
                        self.errors.append(
                            {
                                "cinema": "muranow",
                                "stage": "discovery",
                                "error_type": type(error).__name__,
                            }
                        )
            for screening in screenings:
                cinema = screening.cinema_id
                if cinema not in HOSTS:
                    continue
                urls = (
                    links.get(title_key(film_title(screening.title_raw)), [])
                    if cinema == "muranow"
                    else [detail_url(screening.booking_url or "", cinema)]
                )
                urls = [u for u in urls if u]
                if len(urls) != 1:
                    continue  # Ambiguous film-page identity requires review.
                url = urls[0]
                if url in failed_urls:
                    continue
                metadata = self.cache.get(url)
                if (
                    not metadata
                    or metadata.get("parser_version") != 2
                    or time.time() - metadata.get("checked_at", 0) > 7 * 86400
                ):
                    try:
                        text, final_url = await self.read(client, url, cinema)
                        metadata = parse_details(text, final_url, cinema)
                        self.cache[url] = metadata
                    except (httpx.HTTPError, ValueError) as error:
                        failed_urls.add(url)
                        self.errors.append(
                            {
                                "cinema": cinema,
                                "stage": "film_detail",
                                "source_url": url,
                                "error_type": type(error).__name__,
                            }
                        )
                        continue
                # Source page must name the expected film/programme explicitly.
                expected = title_key(film_title(screening.title_raw))
                if expected not in {
                    title_key(film_title(metadata["source_title"])),
                    title_key(metadata["display_title"]),
                }:
                    continue
                supplied = re.search(r"\((19\d{2}|20\d{2})\)", screening.title_raw)
                if (
                    supplied
                    and metadata.get("production_year")
                    and int(supplied[1]) != metadata["production_year"]
                ):
                    self.errors.append(
                        {
                            "cinema": cinema,
                            "stage": "identity",
                            "source_url": url,
                            "error_type": "ProductionYearConflict",
                        }
                    )
                    continue
                result[f"{cinema}|{screening.title_raw}"] = metadata
        self.save()
        return result
