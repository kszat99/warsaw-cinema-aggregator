"""Provider movie-page discovery and extraction, independent of booking flows."""

import json
import re
import time
from datetime import datetime, timezone
from urllib.parse import urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup

from .posters import film_title, safe_image, title_key

HOSTS = {
    "kinoteka": "kinoteka.pl",
    "multikino": "www.multikino.pl",
    "cinema_city": "www.cinema-city.pl",
    "tecza": "kinotecza.pl",
}
CATALOGUES = {
    "kinoteka": "https://kinoteka.pl/repertuar/",
    "multikino": "https://www.multikino.pl/sitemap.xml",
    "cinema_city": "https://www.cinema-city.pl/filmy",
    "tecza": "https://kinotecza.pl/repertuar/",
}
FIELDS = (
    "original_title",
    "production_year",
    "director",
    "runtime_minutes",
    "cast",
    "genres",
    "poster_url",
    "country",
    "provider_release_date",
)


def provider_for(screening):
    host = urlsplit(screening.booking_url or "").hostname
    if host in {"tickets.cinema-city.pl", "www.cinema-city.pl"}:
        return "cinema_city"
    if host == "www.multikino.pl":
        return "multikino"
    if screening.cinema_id == "kinoteka":
        return "kinoteka"
    if screening.cinema_id == "tecza":
        return "tecza"
    return None


def approved_url(url, provider):
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    prefix = "/film/" if provider in {"kinoteka", "tecza"} else "/filmy/"
    if (
        p.scheme != "https"
        or p.netloc != HOSTS.get(provider)
        or not p.path.startswith(prefix)
    ):
        return None
    return urlunsplit((p.scheme, p.netloc, p.path, "", ""))


def discover(html, provider):
    soup = BeautifulSoup(
        html, "xml" if provider == "multikino" and "<urlset" in html else "lxml"
    )
    links = {}
    if provider == "multikino":
        for node in soup.find_all("loc"):
            url = approved_url(node.get_text(strip=True), provider)
            if url:
                label = urlsplit(url).path.rsplit("/", 1)[-1].replace("-", " ")
                links.setdefault(title_key(label), set()).add(url)
    selector = (
        ".e-movie__heading-link" if provider == "kinoteka" else
        ".repertuar-wiersz-tytul a[href]" if provider == "tecza" else 'a[href*="/filmy/"]'
    )
    for anchor in soup.select(selector):
        label = anchor.get_text(" ", strip=True) or anchor.get("title") or ""
        url = approved_url(
            urljoin(CATALOGUES[provider], str(anchor.get("href", ""))), provider
        )
        if label and url:
            links.setdefault(title_key(film_title(label)), set()).add(url)
    if provider == "multikino":
        node = soup.select_one("#__NEXT_DATA__")
        data = json.loads(node.get_text()) if node else {}
        for item in walk(data):
            fields = item.get("fields") or {}
            label = fields.get("filmName", {}).get("value")
            url = approved_url(
                urljoin(CATALOGUES[provider], str(item.get("url", ""))), provider
            )
            if label and url:
                links.setdefault(title_key(film_title(label)), set()).add(url)
    return {key: sorted(value) for key, value in links.items()}


def walk(value):
    if isinstance(value, dict):
        yield value
        for child in value.values():
            yield from walk(child)
    elif isinstance(value, list):
        for child in value:
            yield from walk(child)


def parse_provider(html, url, provider):
    if not approved_url(url, provider):
        raise ValueError("Unapproved movie page")
    soup = BeautifulSoup(html, "lxml")
    fields = {}
    title = None
    if provider == "multikino":
        node = soup.select_one("#__NEXT_DATA__")
        data = json.loads(node.get_text()) if node else {}
        films = [
            v
            for v in walk(data)
            if "filmId" in v and "filmName" in v and "duration" in v
        ]
        if len(films) != 1:
            raise ValueError("Unique structured film missing")
        movie = films[0]

        def value(name, key="value"):
            return movie.get(name, {}).get(key)

        title = value("filmName")
        fields = {
            "original_title": value("originalTitle"),
            "director": value("director"),
            "cast": value("cast"),
            "runtime_minutes": value("duration", "numberValue"),
            "poster_url": value("posterImage", "src"),
            "provider_movie_id": value("filmId"),
            "genres": ", ".join(
                g.get("genreName", {}).get("value", "")
                for g in movie.get("genres", {}).get("targetItems", [])
            ),
        }
        release = value("releaseDate", "dateValue")
        if isinstance(release, (int, float)) and 0 < release < 4102444800000:
            fields["provider_release_date"] = (
                datetime.fromtimestamp(release / 1000, timezone.utc).date().isoformat()
            )
    elif provider == "tecza":
        heading = soup.select_one("h1")
        title = heading.get_text(" ", strip=True) if heading else None
        labels = [n.get_text(" ", strip=True) for n in soup.select(".repertuar-tag")]
        fields["runtime_minutes"] = next((m[1] for label in labels if (m := re.fullmatch(r"(\d+) min", label))), None)
        fields["genres"] = ", ".join(t for t in labels if t not in {"NAP", "PL", "DUB", "BO"}
                                     and not re.fullmatch(r"\d+(?: min|\+)", t)) or None
        description = soup.select_one(".repertuar-opis")
        content = description.get_text("\n", strip=True) if description else ""
        credit = re.search(r"(?:^|\n)\s*" + re.escape(film_title(title or "")) +
                           r"\s*,?\s*reż\.\s*([^,\n]+),\s*([^\n]+?)\s+((?:19|20)\d{2}),\s*(\d+)[’']", content)
        if credit:
            fields.update(director=credit[1].strip(), country=credit[2].strip(), production_year=int(credit[3]))
        elif title and re.match(r"^Villeneuve\s*:", title, re.I):
            # Owner-identified director retrospective; corroborated during TMDB matching.
            fields.update(director="Denis Villeneuve", director_scope="retrospective_label")
        poster = soup.select_one("img.repertuar-plakat")
        if poster:
            fields["poster_url"] = poster.get("src")
    else:
        heading = soup.select_one("h1")
        title = heading.get_text(" ", strip=True) if heading else None
        labels = {
            "Oryginalny tytuł": "original_title",
            "Tytuł oryginalny": "original_title",
            "Reżyseria": "director",
            "Reżyser": "director",
            "Obsada": "cast",
            "Gatunek": "genres",
            "Kraj produkcji": "country",
            "Data premiery": "provider_release_date",
            "Czas trwania filmu": "runtime_minutes",
            "Produkcja": "production",
        }
        for node in soup.select("dt"):
            label = node.get_text(" ", strip=True).rstrip(":")
            sibling = node.find_next_sibling("dd")
            if label in labels and sibling:
                fields[labels[label]] = sibling.get_text(" ", strip=True)
        if provider == "cinema_city":
            # Restrict to the movie section before ratings/navigation.
            text = soup.get_text("\n", strip=True).split("Zaloguj się", 1)[0]
            for label, field in labels.items():
                match = re.search(
                    r"(?:^|\n)" + re.escape(label) + r":\s*([^\n]+)", text
                )
                if match:
                    fields[field] = match[1]
            runtime = re.search(r"CZAS TRWANIA FILMU:\s*(\d+)\s*min", text)
            if runtime:
                fields["runtime_minutes"] = runtime[1]
            production = fields.get("production", "")
            year = re.search(r"\b((?:19|20)\d{2})\b", production)
            if year:
                fields["production_year"] = int(year[1])
        poster = soup.select_one(
            '.p-movie-details__hero img, .e-single-movie__poster img, img[alt$=" poster"]'
        )
        if poster:
            fields["poster_url"] = poster.get("data-src") or poster.get("src")
    if not title:
        raise ValueError("Film title missing")
    runtime = fields.get("runtime_minutes")
    match = re.fullmatch(r"(\d{1,4})(?:\s*min\.?)?", str(runtime or ""))
    fields["runtime_minutes"] = (
        int(match[1]) if match and 0 < int(match[1]) <= 1440 else None
    )
    release = fields.get("provider_release_date")
    if release and re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", release):
        fields["provider_release_date"] = (
            datetime.strptime(release, "%d.%m.%Y").date().isoformat()
        )
    # Cinema release dates are NOT production years.
    fields["poster_url"] = (
        safe_image(urljoin(url, fields["poster_url"]))
        if fields.get("poster_url")
        else None
    )
    return {
        **fields,
        "display_title": film_title(title),
        "source_title": title,
        "source_url": url,
        "cinema_id": provider,
        "checked_at": time.time(),
        "parser_version": 1,
        "runtime_scope": "cinema_film_page",
    }


def compatible(left, right):
    if title_key(film_title(left["display_title"])) != title_key(
        film_title(right["display_title"])
    ):
        return False
    for field in ("original_title", "director", "production_year"):
        if (
            left.get(field)
            and right.get(field)
            and title_key(str(left[field])) != title_key(str(right[field]))
        ):
            return False
    return True


def merge_provider(primary, others):
    merged = dict(primary)
    sources = dict(primary.get("field_sources") or {})
    for field in FIELDS:
        if primary.get(field):
            sources.setdefault(field, primary["source_url"])
        elif field not in {"runtime_minutes", "provider_release_date"}:
            # Different cuts and local release dates belong to their own provider.
            eligible = [m for m in others if m.get(field) and compatible(primary, m)]
            values = {str(m[field]) for m in eligible}
            if len(values) == 1:
                merged[field] = eligible[0][field]
                sources[field] = eligible[0]["source_url"]
    merged["field_sources"] = sources
    return merged
