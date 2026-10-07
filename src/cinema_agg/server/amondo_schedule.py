"""Server-only Amondo repertoire parser, including explicitly sold-out events."""

import re
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from cinema_agg.normalize import normalize_title

from .amondo_probe import booking_identity
from .contracts import LegacyScreening as Screening


def parse_screenings(html: str, target: date) -> list[Screening]:
    tabs = BeautifulSoup(html, "html.parser").find("div", class_="fw-tabs")
    if tabs is None:
        raise ValueError("Amondo date panels missing")
    dates = tabs.find("ul")
    if dates is None:
        raise ValueError("Amondo date labels missing")
    rows = []
    for label, panel in zip(
        dates.find_all("li"), tabs.find_all("div", recursive=False), strict=False
    ):
        if not re.search(
            r"\b" + re.escape(target.strftime("%d.%m.")), label.get_text()
        ):
            continue
        for heading in panel.find_all(["h2", "h3"]):
            container = heading.parent
            if container is None:
                continue
            title = heading.get_text(" ", strip=True)
            booking = None
            for link in container.find_all("a", href=True):
                url = str(link["href"])
                try:
                    booking_identity(url)
                except ValueError:
                    continue
                booking = url
                break
            sold_out = (
                "BILETY NA POKAZ ZOSTAŁY WYPRZEDANE"
                in container.get_text(" ", strip=True).upper()
            )
            if booking is None and not sold_out:
                continue
            for time in container.select(".time-wrap .time"):
                match = re.search(r"\b(\d{1,2}):(\d{2})\b", time.get_text())
                if match is None:
                    continue
                start = datetime.combine(
                    target, datetime.min.time(), ZoneInfo("Europe/Warsaw")
                ).replace(hour=int(match[1]), minute=int(match[2]))
                rows.append(
                    Screening(
                        cinema_id="amondo",
                        cinema_name="Kino Amondo",
                        title_raw=title,
                        title_norm=normalize_title(title),
                        starts_at=start,
                        scraped_at=datetime.now(UTC),
                        booking_url=booking,
                        tags=["provider_sold_out"] if sold_out else [],
                    )
                )
    return list({(r.title_raw, r.starts_at, r.booking_url): r for r in rows}.values())


async def fetch_screenings(client: httpx.AsyncClient, target: date) -> list[Screening]:
    response = await client.get("https://kinoamondo.pl/repertuar/")
    response.raise_for_status()
    if len(response.content) > 2_000_000:
        raise ValueError("Oversized Amondo repertoire")
    return parse_screenings(response.text, target)
