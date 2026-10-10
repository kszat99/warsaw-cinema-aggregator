"""Pure booking-identity validation shared by collectors and public read models."""

import re
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from .seat_providers import CITY_CINEMAS, MULTIKINO_CINEMAS

ORIGIN = "https://wisla.novekino.pl"
ATLANTIC_ORIGIN = "https://atlantic.novekino.pl"
KULTURA_ORIGIN = "https://rezerwacja.kinokultura.pl"
MSI_ORIGINS = {ORIGIN, ATLANTIC_ORIGIN, KULTURA_ORIGIN}
BILETY24_ORIGINS = {
    "elektronik": "https://kinoelektronik.pl",
    "luna": "https://kinoluna.bilety24.pl",
}
HELIOS_CINEMA = "4ca060df-c4f2-4157-8905-bf46527aae58"


def amondo_identity(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    if (
        parts.scheme != "https"
        or parts.netloc not in {"biletomat.pl", "kicket.com"}
        or parts.path.rstrip("/") != "/embeddables/repertoire"
        or set(query) != {"organizerId", "showId"}
        or query.get("organizerId") != ["1772"]
        or len(query.get("showId", [])) != 1
        or not query["showId"][0].isdigit()
    ):
        raise ValueError("Unapproved Amondo booking identity")
    return "1772", query["showId"][0]


def presentation_id(url: str) -> str:
    parts = urlsplit(url)
    match = re.fullmatch(r"/(?:api/)?order/(\d+)", parts.path)
    if parts.scheme != "https" or parts.netloc != "tickets.cinema-city.pl" or not match:
        raise ValueError("Unapproved booking URL")
    query = parse_qs(parts.query, keep_blank_values=True)
    if parts.fragment or (query and query not in ({"lang": ["pl"]}, {"lang": ["en"]})):
        raise ValueError("Unexpected booking parameters")
    return match[1]


def elektronik_identity(url: str, cinema: str = "elektronik") -> tuple[str, str]:
    parts = urlsplit(url)
    ids = parse_qs(parts.query).get("id", [])
    if (
        cinema not in BILETY24_ORIGINS
        or parts.scheme != "https"
        or parts.netloc != urlsplit(BILETY24_ORIGINS[cinema]).netloc
        or parts.path != "/kup-bilety/"
        or len(ids) != 1
        or not re.fullmatch(r"[0-9]{1,12}", ids[0])
    ):
        raise ValueError("Unapproved Elektronik booking identity")
    return cinema, ids[0]


def helios_identity(url: str) -> tuple[str, str]:
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.netloc != "bilety.helios.pl"
        or parse_qs(p.query).get("cinemaId") != [HELIOS_CINEMA]
        or not p.path.startswith("/screen/")
    ):
        raise ValueError("Unapproved Helios booking identity")
    return HELIOS_CINEMA, str(UUID(p.path.removeprefix("/screen/")))


def multikino_identity(url: str) -> tuple[str, str]:
    p = urlsplit(url)
    match = re.fullmatch(
        r"/rezerwacja-biletow/podsumowanie/([0-9]{4})/HO[0-9]{8}/([0-9]{1,12})", p.path
    )
    if p.scheme != "https" or p.netloc != "www.multikino.pl" or not match:
        raise ValueError("Unapproved Multikino booking identity")
    if match[1] not in MULTIKINO_CINEMAS:
        raise ValueError("Multikino venue not enabled")
    return match[1], match[2]


def event_identity(url: str, origin: str = ORIGIN) -> str:
    parts = urlsplit(url)
    query = parse_qs(parts.query)
    ids = query.get("event_id", [])
    if (
        origin not in MSI_ORIGINS
        or parts.scheme != "https"
        or parts.netloc != urlsplit(origin).netloc
        or parts.path not in {"/MSI/OrderTickets.aspx", "/MSI/Default.aspx"}
        or len(ids) != 1
        or not re.fullmatch(r"[0-9]{1,12}", ids[0])
    ):
        raise ValueError("Unapproved Wisla booking identity")
    return ids[0]


def booking_identity(url: str) -> tuple[str, str]:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "bilety.kinoteka.pl":
        raise ValueError("Unapproved booking origin")
    query = parts.query or parts.fragment.partition("?")[2]
    values = parse_qs(query)
    if len(values.get("cinemaId", [])) != 1 or len(values.get("screeningId", [])) != 1:
        raise ValueError("Missing or ambiguous provider identity")
    return str(UUID(values["cinemaId"][0])), str(UUID(values["screeningId"][0]))


def job_identity(cinema_id: str, url: str) -> tuple[str, str]:
    if cinema_id in {"wisla", "atlantic", "kultura"}:
        return cinema_id, event_identity(
            url,
            {"wisla": ORIGIN, "atlantic": ATLANTIC_ORIGIN, "kultura": KULTURA_ORIGIN}[
                cinema_id
            ],
        )
    if cinema_id in CITY_CINEMAS:
        return cinema_id, presentation_id(url)
    if cinema_id in MULTIKINO_CINEMAS:
        return multikino_identity(url)
    if cinema_id == "57":
        return helios_identity(url)
    if cinema_id in {"elektronik", "luna"}:
        return elektronik_identity(url, cinema_id)
    if cinema_id == "amondo":
        return amondo_identity(url)
    if cinema_id == "kinoteka":
        return booking_identity(url)
    raise ValueError("Cinema not enabled")
