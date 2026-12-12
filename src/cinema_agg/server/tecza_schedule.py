"""Server-only monthly Tęcza repertoire: HTML reads, no booking/asset requests."""

import asyncio
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import cast
from urllib.parse import parse_qs, urlencode, urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from cinema_agg.normalize import normalize_title
from cinema_agg.posters import safe_image

from .contracts import LegacyScreening

WARSAW = ZoneInfo("Europe/Warsaw")


def parse(html: str, month: date) -> list[LegacyScreening]:
    soup = BeautifulSoup(html, "lxml")
    heading = soup.select_one("h1")
    if not heading or heading.get_text(strip=True) != "Repertuar":
        raise ValueError("Tęcza repertoire heading missing")
    dates = soup.select("h3")
    if not dates:
        if "Repertuar wkrótce" in soup.get_text(" ", strip=True):
            return []  # Explicitly unpublished, not a confirmed cinema closure.
        raise ValueError("Tęcza date sections missing")
    rows = []
    for label in dates:
        match = re.search(r"\b(\d{2}\.\d{2}\.\d{4})\b", label.get_text())
        if not match:
            continue
        day = datetime.strptime(match[1], "%d.%m.%Y").date()
        if (day.year, day.month) != (month.year, month.month):
            raise ValueError("Tęcza returned another month")
        listing = label.find_next_sibling("ul")
        if listing is None:
            raise ValueError("Tęcza screening list missing")
        for item in listing.select(".repertuar-wiersz"):
            title = item.select_one(".repertuar-wiersz-tytul")
            clock = item.select_one(".repertuar-wiersz-godzina")
            booking = item.select_one("a.repertuar-bilet-btn[href]")
            hall = item.select_one(".repertuar-wiersz-sala")
            unavailable = item.select_one(
                ".repertuar-brak-biletow"
            ) or "repertuar-wiersz--miniony" in item.get_attribute_list("class")
            if not title or not clock or not hall or (not booking and not unavailable):
                raise ValueError("Incomplete Tęcza screening")
            parts = urlsplit(str(booking["href"])) if booking else urlsplit("")
            event = parse_qs(parts.query).get("event_id", [])
            if booking and (
                parts.scheme != "https"
                or parts.netloc != "bilety.kinotecza.pl"
                or parts.path not in {"/MSI/Default.aspx", "/MSI/OrderTickets.aspx"}
                or len(event) != 1
                or not re.fullmatch(r"[0-9]{1,12}", event[0])
            ):
                raise ValueError("Unapproved Tęcza booking link")
            starts = datetime.combine(
                day,
                datetime.strptime(clock.get_text(strip=True), "%H:%M").time(),
                WARSAW,
            )
            tags = [n.get_text(" ", strip=True) for n in item.select(".repertuar-tag")]
            runtime = next(
                (int(m[1]) for t in tags if (m := re.fullmatch(r"(\d+) min", t))), None
            )
            poster = item.select_one("img.repertuar-wiersz-plakat")
            name = title.get_text(" ", strip=True)
            rows.append(
                LegacyScreening(
                    cinema_id="tecza",
                    cinema_name="Kino Tęcza",
                    title_raw=name,
                    title_norm=normalize_title(name),
                    starts_at=starts,
                    scraped_at=datetime.now(UTC),
                    duration_min=runtime,
                    language="napisy"
                    if "NAP" in tags
                    else "dubbing"
                    if "DUB" in tags
                    else "org",
                    tags=["unnumbered"] if "Nienumerowane" in hall.get_text() else [],
                    booking_url=(
                        "https://bilety.kinotecza.pl"
                        + parts.path
                        + "?"
                        + urlencode({"event_id": event[0], "typetran": "0"})
                    )
                    if booking
                    else None,
                    poster_url=cast(Callable[[str], str | None], safe_image)(
                        str(poster["src"])
                    )
                    if poster and poster.get("src")
                    else None,
                )
            )
    if not rows:
        raise ValueError("Tęcza date sections contain no valid screenings")
    return list({(r.starts_at, r.booking_url, r.title_raw): r for r in rows}.values())


class TeczaAdapter:
    def __init__(self, cinema_id: str, cinema_name: str, base_url: str):
        self.months: dict[tuple[int, int], list[LegacyScreening]] = {}
        self.failures: dict[tuple[int, int], tuple[int, Exception]] = {}

    async def fetch_screenings(
        self, target_date: date, client: httpx.AsyncClient
    ) -> list[LegacyScreening]:
        key = (target_date.year, target_date.month)
        if key not in self.months:
            count, error = self.failures.get(key, (0, ValueError("Unfetched month")))
            if count >= 2:
                raise error  # A broken monthly page must not be refetched per date.
            if self.months:
                await asyncio.sleep(
                    45
                )  # Only when another monthly HTTP read is needed.
            try:
                response = await client.get(
                    "https://kinotecza.pl/repertuar/",
                    params={"rep_m": target_date.strftime("%Y-%m")},
                )
                response.raise_for_status()
                if len(response.content) > 2_000_000:
                    raise ValueError("Oversized Tęcza repertoire")
                self.months[key] = parse(response.text, target_date)
            except (httpx.HTTPError, ValueError) as exc:
                self.failures[key] = (count + 1, exc)
                raise
        return [
            r.model_copy(deep=True)
            for r in self.months[key]
            if r.starts_at.date() == target_date
        ]
