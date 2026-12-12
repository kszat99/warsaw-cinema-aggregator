"""Anonymous screening tariffs only: no seat selection, holds, orders or checkout."""

import json
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from .booking_identity import job_identity
from .elektronik_probe import SEATS
from .multikino_probe import API as MULTI_API
from .multikino_probe import FREE
from .multikino_probe import parse as validate_multikino
from .seat_providers import CITY_CINEMAS, MULTIKINO_CINEMAS


class PriceSourceError(ValueError):
    """Fixed safe diagnostic supplied by our parser, never raw provider text."""


class PriceAvailabilityError(PriceSourceError):
    def __init__(self, reason: str, outcome: str):
        super().__init__(reason)
        self.outcome = outcome


WARSAW = ZoneInfo("Europe/Warsaw")
MSI = {
    "wisla": "https://wisla.novekino.pl",
    "atlantic": "https://atlantic.novekino.pl",
    "kultura": "https://rezerwacja.kinokultura.pl",
    "tecza": "https://bilety.kinotecza.pl",
}
PROVIDERS = {
    **{k: "msi_" + k for k in MSI},
    "kinoteka": "kinoteka",
    "57": "helios",
    "elektronik": "bilety24",
    "luna": "bilety24",
    "amondo": "amondo",
    "muranow": "muranow",
    "iluzjon": "iluzjon",
    "ujazdowski": "msi_ujazdowski",
    **dict.fromkeys(CITY_CINEMAS, "cinema_city"),
    **dict.fromkeys(MULTIKINO_CINEMAS, "multikino"),
}


def normalized(value: str) -> str:
    return " ".join(
        re.sub(
            r"[^a-z0-9]+",
            " ",
            "".join(
                c
                for c in unicodedata.normalize(
                    "NFKD", value.casefold().replace("ł", "l")
                )
                if not unicodedata.combining(c)
            ),
        ).split()
    )


def eligibility(name: str) -> str:
    """Unknown labels are not adult offers. Discount requirements take precedence."""
    value = normalized(name)
    value = re.sub(r"^normalny(?=[0-9])", "normalny ", value)
    if re.search(
        r"\b(ulgowy|ulgowa|senior|seniorski|student|studencki|dzieci|dziecko|dzieciecy|rodzinny|rodzina|grupowy|grupa|karta|karty|karne[tuy]|voucher|kupon|pakiet|lunatyka|klub|klubowicza)\b",
        value,
    ):
        return "excluded"
    if re.fullmatch(
        r"(?:(?:bilet (?:do kina )?|watch docs |festiwal filmow chinskich "
        r"))?normalny(?: (?:tydzien|weekend|tydz|[0-9]+))*(?: zl)?",
        value,
    ):
        return "adult"
    if value in {
        "bilet kinowy",
        "film dnia",
        "tani poniedzialek",
        "tania sroda",
        "kinowa sroda",
        "superwtorek",
        "bilet zwykly",
    }:
        return "adult"
    return "unknown"


def grosz(value: Any, *, allow_zero: bool = False) -> int:
    if isinstance(value, bool):
        raise PriceSourceError("Invalid monetary value")
    try:
        decimal = Decimal(
            str(value).replace("\u00a0", "").replace(" ", "").replace(",", ".")
        )
        cents = decimal * 100
        if (
            not decimal.is_finite()
            or cents != cents.to_integral_value()
            or not (0 <= cents <= 200000 if allow_zero else 0 < cents <= 200000)
        ):
            raise PriceSourceError("Invalid monetary value")
        return int(cents)
    except InvalidOperation:
        raise PriceSourceError("Invalid monetary value") from None


def offer(
    name: str,
    amount: int,
    *,
    total: int | None = None,
    zone: str | None = None,
    available: bool = False,
    complete: bool = False,
    ticket: int | None = None,
    online_fee: int | None = None,
    estimated: bool = False,
) -> dict[str, Any]:
    zero_confirmed = amount == ticket == 0 and total is not None and online_fee == total
    if (
        type(amount) is not int
        or not (0 <= amount <= 200000 if zero_confirmed else 0 < amount <= 200000)
        or (total is not None and not amount <= total <= 200000)
    ):
        raise PriceSourceError("Invalid monetary value")
    if ticket is not None and (
        type(ticket) is not int
        or not (0 <= ticket <= 200000 if zero_confirmed else 0 < ticket <= 200000)
    ):
        raise PriceSourceError("Invalid ticket amount")
    if online_fee is not None and (
        type(online_fee) is not int
        or online_fee < 0
        or ticket is None
        or total is None
        or ticket + online_fee != total
    ):
        raise PriceSourceError("Ticket and online fee do not reconcile")
    return dict(
        name=name[:150],
        base_grosz=amount,
        total_grosz=total,
        zone=zone,
        available=available,
        complete=complete,
        ticket_grosz=ticket,
        online_fee_grosz=online_fee,
        estimated=estimated,
    )


def canonical(cinema: str, url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.username or parts.password:
        raise PriceSourceError("Unapproved price URL")
    if cinema == "ujazdowski":
        query = parse_qs(parts.query)
        if (
            parts.netloc != "bilety.u-jazdowski.pl"
            or parts.path != "/MSI/Default.aspx"
            or parts.fragment
            or set(query) != {"event_id", "typetran", "returnlink"}
            or len(query["event_id"]) != 1
            or not re.fullmatch(r"[0-9]{1,12}", query["event_id"][0])
            or query["typetran"] != ["0"]
            or len(query["returnlink"]) != 1
            or not re.fullmatch(
                r"~/mvc/pl\?[a-zA-Z0-9=&_-]{1,200}", query["returnlink"][0]
            )
        ):
            raise PriceSourceError("Unapproved Ujazdowski booking URL")
        return url
    if cinema in MSI:
        ids = parse_qs(parts.query).get("event_id", [])
        if (
            parts.netloc != urlsplit(MSI[cinema]).netloc
            or parts.path not in {"/MSI/Default.aspx", "/MSI/OrderTickets.aspx"}
            or len(ids) != 1
            or not re.fullmatch(r"[0-9]{1,12}", ids[0])
        ):
            raise PriceSourceError("Unapproved MSI price URL")
        return (
            MSI[cinema]
            + "/MSI/OrderTickets.aspx?"
            + urlencode(dict(event_id=ids[0], typetran="0"))
        )
    if cinema == "muranow":
        if parts.netloc != "kinomuranow.pl" or not re.fullmatch(
            r"/tickets/[0-9]+/buy", parts.path
        ):
            raise PriceSourceError("Unapproved Muranow price URL")
    elif cinema == "iluzjon":
        if parts.netloc != "www.iluzjon.fn.org.pl" or not parts.path.startswith(
            "/filmy/info/"
        ):
            raise PriceSourceError("Unapproved Iluzjon details URL")
    else:
        venue, _ = job_identity(cinema, url)
        if cinema in MULTIKINO_CINEMAS and venue != cinema:
            raise PriceSourceError("Cross-venue price link")
    return url


class Reader:
    def __init__(self, client: httpx.Client, hosts: set[str]):
        self.client, self.hosts = client, hosts

    def read(
        self,
        url: str,
        *,
        method: str = "GET",
        data: dict[str, str] | None = None,
        headers: dict[str, str] | None = None,
    ) -> httpx.Response:
        for _ in range(5):
            p = urlsplit(url)
            if (
                p.scheme != "https"
                or p.netloc not in self.hosts
                or p.username
                or p.password
            ):
                raise PriceSourceError("Unapproved price redirect")
            r = self.client.request(
                method,
                url,
                data=data,
                headers=headers,
                follow_redirects=False,
                timeout=8,
            )
            if r.status_code in {301, 302, 303, 307, 308}:
                url = str(r.url.join(r.headers["Location"]))
                if r.status_code in {301, 302, 303}:
                    method, data = "GET", None
                continue
            r.raise_for_status()
            if r.status_code != 200 or len(r.content) > 5_000_000:
                raise PriceSourceError("Unexpected price response")
            return r
        raise PriceSourceError("Too many price redirects")


def expected_html(body: str, starts: int) -> bool:
    day = datetime.fromtimestamp(starts / 1000, WARSAW)
    months = (
        "stycznia",
        "lutego",
        "marca",
        "kwietnia",
        "maja",
        "czerwca",
        "lipca",
        "sierpnia",
        "września",
        "października",
        "listopada",
        "grudnia",
    )
    return day.strftime("%H:%M") in body and (
        day.strftime("%d.%m.%Y") in body
        or re.search(rf"\b0?{day.day}\s+{months[day.month - 1]}\s+{day.year}\b", body)
        is not None
    )


def msi_offers(html: str, starts: int) -> list[dict[str, Any]]:
    s = BeautifulSoup(html, "lxml")
    for node in s.select("script,style"):
        node.decompose()
    visible = s.get_text(" ", strip=True)
    if "Sprzedaż biletów dla wybranego wydarzenia jest niedostępna" in visible:
        return []
    if not expected_html(visible, starts):
        raise PriceSourceError("MSI screening time mismatch")
    out = []
    for item in s.select(".legend-ticket-price"):
        name = item.find("span")
        price = item.select_one(".bold")
        if name and price and eligibility(name.get_text()) == "adult":
            amount = re.search(r"([0-9]+(?:[,.][0-9]{2})?)\s*PLN", price.get_text())
            if amount:
                out.append(offer(name.get_text(" ", strip=True), grosz(amount[1])))
    return out


def bilety_offers(html: str, starts: int, event: str) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    visible = soup.get_text(" ", strip=True)
    if any(
        message in visible
        for message in (
            "Sprzedaż internetowa zakończona",
            "Sprzedaż nie jest aktywna",
            "Sprzedaż biletów na to wydarzenie została zakończona",
            "Wszystkie bilety zostały wyprzedane",
        )
    ):
        return []
    if not expected_html(visible, starts):
        raise PriceSourceError("Bilety24 screening time mismatch")
    found = SEATS.search(html)
    out = []
    if found:
        seats = json.loads(found[1])
        if not isinstance(seats, list) or any(
            str(x.get("object_status")) not in {"0", "1"}
            for x in seats
            if x.get("object_type") == "seat" and str(x.get("object_active")) == "1"
        ):
            raise PriceSourceError("Unknown Bilety24 seat status")
        for seat in seats:
            if (
                seat.get("object_type") != "seat"
                or str(seat.get("object_active")) != "1"
                or str(seat.get("object_status")) != "0"
            ):
                continue
            for variant in seat.get("object_price_variants", []):
                name = variant.get("ocw_wariant_nazwa", "")
                if (
                    eligibility(name) == "adult"
                    and variant.get("hide_price") is not True
                ):
                    price = variant.get("ocw_cena")
                    base = variant.get("ocw_cena_bez_prowizji")
                    if type(price) is not int or type(base) is not int:
                        raise PriceSourceError(
                            "Adult tariff lacks ticket/commission amounts"
                        )
                    # Bilety24 explicitly separates ticket and operator commission.
                    out.append(
                        offer(
                            name,
                            base,
                            total=price,
                            ticket=base,
                            online_fee=price - base,
                            zone=variant.get("ss_nazwa_sekcji"),
                            available=True,
                            complete=True,
                        )
                    )
    else:
        for item in soup.select(".b24-unnumbered-ticket"):
            name = item.select_one(".price-name .text")
            price = item.select_one(".price")
            field = item.select_one("input.b24_qty_new")
            if not name or not price or not field or str(field.get("data-id")) != event:
                continue
            if (
                eligibility(name.get_text()) != "adult"
                or field.has_attr("disabled")
                or not str(field.get("max", "")).isdigit()
                or int(str(field["max"])) < 1
            ):
                continue
            amount = re.search(r"([0-9]+[,.][0-9]{2})", price.get_text())
            if amount:
                out.append(offer(name.get_text(), grosz(amount[1]), available=True))
    # Seats repeat their price categories. Store only distinct tariffs.
    # An unrecognised category may be a cheaper public offer: do not claim a
    # proven minimum when eligibility for one of the returned fares is unknown.
    if found and (
        any(
            eligibility(v.get("ocw_wariant_nazwa", "")) == "unknown"
            or v.get("hide_price") is True
            for seat in seats
            for v in seat.get("object_price_variants", [])
        )
        or any(
            not seat.get("object_price_variants")
            for seat in seats
            if seat.get("object_type") == "seat"
            and str(seat.get("object_active")) == "1"
            and str(seat.get("object_status")) == "0"
        )
    ):
        for entry in out:
            entry["complete"] = False
    return list({json.dumps(x, sort_keys=True): x for x in out}.values())


def fetch(row: dict[str, Any], client: httpx.Client) -> list[dict[str, Any]]:
    cinema, url, starts = row["cinema_id"], row["booking_url"], row["starts_at_ms"]
    url = canonical(cinema, url)
    if cinema in CITY_CINEMAS:
        _, event = job_identity(cinema, url)
        origin = "https://tickets.cinema-city.pl"
        response = Reader(client, {"tickets.cinema-city.pl"}).read(
            origin + "/api/presentations/" + event,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "application/json, text/plain, */*",
                "Origin": origin,
                "Referer": origin + "/order/" + event,
                "uuid": str(uuid4()),
            },
        )
        body = response.json()
        if body.get("error"):
            return []
        presentation = body["presentation"]
        if (
            str(presentation.get("id")) != event
            or str(presentation.get("locationId")) != cinema
        ):
            raise PriceSourceError("Cinema City price screening/venue mismatch")
        presentation_start = datetime.fromisoformat(presentation["dateTime"])
        if presentation_start.tzinfo is None:
            presentation_start = presentation_start.replace(tzinfo=WARSAW)
        if int(presentation_start.timestamp() * 1000) != starts:
            raise PriceSourceError("Cinema City price screening time mismatch")
        return cinema_city_offers(presentation)
    if cinema == "ujazdowski":
        reader = Reader(client, {"bilety.u-jazdowski.pl"})
        entry = reader.read(url)
        soup = BeautifulSoup(entry.text, "lxml")
        if not soup.body or soup.body.get("onload") != "Run();":
            raise PriceSourceError("Ujazdowski initial session form changed")
        approved = {
            "__EVENTTARGET",
            "__EVENTARGUMENT",
            "__VIEWSTATE",
            "__VIEWSTATEGENERATOR",
            "__EVENTVALIDATION",
            "ctl00_ToolkitScriptManager1_HiddenField",
            "ctl00$hdnServer",
            "ctl00$cart1$serverShoppingCartEndDateTime",
            "ctl00$cart1$serverShoppingCartLifeTimeInMinutes",
            "width",
            "height",
        }
        fields = {
            str(n["name"]): str(n.get("value", ""))
            for n in soup.select('input[type="hidden"][name]')
            if str(n["name"]) in approved
        }
        if (
            not fields.get("__VIEWSTATE")
            or fields.get("__EVENTTARGET")
            or fields.get("__EVENTARGUMENT")
        ):
            raise PriceSourceError("Ujazdowski session fields absent or unexpected")
        fields.update(width="1440", height="900")
        page = reader.read(
            url,
            method="POST",
            data=fields,
            headers={"Referer": url, "Origin": "https://bilety.u-jazdowski.pl"},
        )
        expected = parse_qs(urlsplit(url).query)["event_id"]
        if (
            page.url.path != "/MSI/OrderTickets.aspx"
            or parse_qs(page.url.query.decode()).get("event_id") != expected
        ):
            raise PriceSourceError("Ujazdowski booking identity mismatch")
        return ujazdowski_offers(page.text, starts)
    if cinema in MSI:
        reader = Reader(client, {urlsplit(MSI[cinema]).netloc})
        if cinema == "atlantic":
            # Reuse the tested framework-state-only handshake; never echo seats.
            from .wisla_probe import probe

            pages = []

            def capture(response: httpx.Response) -> None:
                response.read()
                if response.url.path == "/MSI/OrderTickets.aspx":
                    pages.append(response.text)

            client.event_hooks["response"].append(capture)
            try:
                probe(
                    client,
                    parse_qs(urlsplit(url).query)["event_id"][0],
                    starts,
                    origin=MSI[cinema],
                )
            finally:
                client.event_hooks["response"].remove(capture)
            return msi_offers(pages[-1], starts) if pages else []
        return msi_offers(reader.read(url).text, starts)
    if cinema in {"elektronik", "luna"}:
        r = Reader(client, {urlsplit(url).netloc}).read(url)
        return bilety_offers(r.text, starts, parse_qs(urlsplit(url).query)["id"][0])
    if cinema in {"kinoteka", "57"}:
        venue, event = job_identity(cinema, url)
        host = "restapi.kinoteka.pl" if cinema == "kinoteka" else "restapi.helios.pl"
        base = f"https://{host}/api/cinema/{venue}"
        reader = Reader(client, {host})
        details = reader.read(base + "/screening/" + event).json()
        if (
            details["id"] != event
            or details["cinemaId"] != venue
            or int(
                datetime.fromisoformat(details["screeningTimeFrom"]).timestamp() * 1000
            )
            != starts
        ):
            raise PriceSourceError("REST screening identity mismatch")
        if details.get("generalAdmission") is True:
            choices = reader.read(base + "/screening/" + event + "/ga/tickets").json()
        else:
            screens = reader.read(
                base + "/screen?" + urlencode(dict(screeningId=event))
            ).json()
            screen = next(x for x in screens if x["id"] == details["screenId"])
            seat = next(x["id"] for x in screen["seats"] if x["kind"] in (0, "0"))
            choices = reader.read(
                base
                + "/screening/"
                + event
                + "/tickets?"
                + urlencode(dict(seatIds=seat))
            ).json()
        return [
            rest_offer(x)
            for x in choices
            if eligibility(x["name"]) == "adult" and not x.get("flgUnlimited")
        ]
    if cinema in MULTIKINO_CINEMAS:
        venue, event = job_identity(cinema, url)
        reader = Reader(client, {"www.multikino.pl"})
        reader.read(MULTI_API + "/auth/token", method="POST")
        details = reader.read(
            MULTI_API + f"/showings/cinemas/{venue}/showings/{event}"
        ).json()["result"]
        if (
            str(details["id"]) != event
            or details["venueCode"] != venue
            or int(
                datetime.fromisoformat(details["showTimeWithTimeZone"]).timestamp()
                * 1000
            )
            != starts
        ):
            raise PriceSourceError("Multikino screening identity mismatch")
        root = MULTI_API + f"/booking/Session/{venue}/{event}"
        prices = reader.read(root + "/tickets").json()["result"]
        layout = reader.read(root + "/seats").json()["result"]
        validate_multikino(layout)
        available = {
            s["areaCategoryCode"]
            for r in layout["seatRows"]
            for s in r["columns"]
            if s and s["seatStatus"] in FREE and not s["sofaSeatCount"]
        }
        return [
            multikino_offer(t)
            for g in prices
            if g.get("isDefaultTicketGroup")
            and g.get("isApplicable")
            and g.get("type") == "Default"
            for t in g["tickets"]
            if t.get("isApplicable")
            and not t.get("isPackage")
            and not t.get("cardNumber")
            and t["areaCategoryCode"] in available
            and re.fullmatch(
                r"bilet strefa (?:standard|(?:ultra )?lux(?: (?:super )?promo)?|vip(?: "
                r"(?:super )?promo)?|(?:super )?promo)",
                normalized(t["name"]),
            )
        ]
    if cinema == "amondo":
        _, show = job_identity(cinema, url)
        reader = Reader(client, {"api.biletomat.pl", "biletomat.pl"})
        events = reader.read(
            "https://api.biletomat.pl/marketplace/repertoire?"
            + urlencode(dict(organizerId="1772", showId=show, page=0, size=100))
        ).json()

        def instant(value: str) -> int:
            parsed = datetime.fromisoformat(value)
            return int(
                (parsed if parsed.tzinfo else parsed.replace(tzinfo=WARSAW)).timestamp()
                * 1000
            )

        matches = [
            e
            for e in events
            if str(e["show"]["id"]) == show
            and str(e["organizer"]["id"]) == "1772"
            and instant(e["displayPeriod"]["startsAt"]) == starts
        ]
        if not matches:
            raise PriceAvailabilityError(
                "Exact screening absent from Amondo booking repertoire",
                "listing_absent",
            )
        if len(matches) != 1:
            raise PriceSourceError("Amondo exact screening ambiguous or absent")
        primary = reader.read(
            "https://biletomat.pl/api-ui/salesInfo?"
            + urlencode(dict(events=matches[0]["id"]))
        ).json()[0]["saleInfo"]["primarySale"]
        if not primary["availability"]["available"]:
            return []
        out = [
            offer(t["priceCategoryDisplayName"], grosz(t["price"]), available=True)
            for p in primary["availablePlaces"]
            if p.get("remainingQuantity", 0) > 0
            for t in p["pricing"]
            if eligibility(t["priceCategoryDisplayName"]) == "adult"
            and not t.get("posOnly")
        ]
        return list({json.dumps(x, sort_keys=True): x for x in out}.values())
    if cinema == "muranow":
        html = Reader(client, {"kinomuranow.pl"}).read(url).text
        s = BeautifulSoup(html, "lxml")
        body = s.get_text(" ", strip=True)
        if "Sprzedaż internetowa zakończona" in body or s.find(
            string=re.compile(r"^\s*Brak miejsc\s*$")
        ):
            raise PriceAvailabilityError(
                "Muranow booking page explicitly reports sales ended or no places",
                "sales_unavailable",
            )
        if not expected_html(body, starts):
            raise PriceSourceError("Muranow screening time mismatch")
        match = re.search(r"\bNormalny\s+([0-9]+(?:[,.][0-9]{2})?)\b", body)
        return [offer("Normalny", grosz(match[1]))] if match else []
    if cinema == "iluzjon":
        reader = Reader(client, {"www.iluzjon.fn.org.pl", "bilety.kinoiluzjon.pl"})
        try:
            s = BeautifulSoup(reader.read(url).text, "lxml")
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in {404, 410, 500, 502, 503, 504}:
                raise
            s = BeautifulSoup("", "lxml")
        stamp = datetime.fromtimestamp(starts / 1000, WARSAW).strftime("%Y-%m-%d-%H-%M")
        links = {
            str(a["href"])
            for a in s.select("a[href]")
            if str(a["href"]).startswith("https://bilety.kinoiluzjon.pl/kup-bilet/")
            and str(a["href"]).endswith(stamp)
        }
        if not links:
            # Use links actually published by the cinema's booking repertoire;
            # never construct a guessed purchase URL from a title.
            calendar = reader.read("https://bilety.kinoiluzjon.pl/")
            slug = re.fullmatch(r"/filmy/info/[0-9]+/([^/]+)\.html", urlsplit(url).path)
            if not slug:
                raise PriceSourceError("Iluzjon film identity unavailable")
            links = {
                str(calendar.url.join(str(a["href"])))
                for a in BeautifulSoup(calendar.text, "lxml").select("a[href]")
                if urlsplit(str(calendar.url.join(str(a["href"])))).netloc
                == "bilety.kinoiluzjon.pl"
                and re.fullmatch(
                    r"/(?:index\.php/)?kup-bilet/" + re.escape(slug[1] + "-" + stamp),
                    urlsplit(str(calendar.url.join(str(a["href"])))).path,
                )
            }
        if len(links) != 1:
            raise PriceSourceError("Iluzjon exact booking link absent")
        s = BeautifulSoup(reader.read(links.pop()).text, "lxml")
        body = s.get_text(" ", strip=True)
        match = re.search(
            r"Bilet normalny(?:\s*—[^:]{0,80})?\s+Cena jednostkowa:\s*([0-9]+[,.][0-9]"
            r"{2})",
            body,
        )
        return [offer("Bilet normalny", grosz(match[1]))] if match else []
    return []


def cinema_city_offers(presentation: dict[str, Any]) -> list[dict[str, Any]]:
    """Infer the adult fare from one exact screening, not a fixed venue tariff.

    The maximum includes a 2.20 online fee, verified 2026-12-03 against manual
    bookings and https://www.cinema-city.pl/static/pl/pl/regulamin-zakupu-internet.
    Wednesday reductions are already reflected in the event's returned range.
    Range endpoints do not explicitly identify ticket categories: label estimated.
    """
    levels = presentation.get("priceLevels")
    if (
        presentation.get("showPrice") is not True
        or not isinstance(levels, list)
        or len(levels) != 1
        or presentation.get("isTicketingAllowedDuringSaleWindow") is False
    ):
        return []
    level = levels[0]
    if (
        level.get("ticketGroupId") != 1
        or normalized(level.get("name", "")) != "miejsca dostepne"
    ):
        return []
    low, high = grosz(level["minPrice"]), grosz(level["maxPrice"])
    fee = 220
    if low > high or high <= fee:
        raise PriceSourceError("Cinema City price range is invalid")
    return [
        offer(
            "Normalny",
            high - fee,
            ticket=high - fee,
            total=high,
            online_fee=fee,
            estimated=True,
        )
    ]


def resolve_ticket_amount(cinema: str, raw: dict[str, Any]) -> dict[str, Any]:
    """Apply provider evidence, keeping unknown fees independent.

    Checkout review2026-12-03: Wisła NORMALNY30 is nominal30, shown31.40
    includes1.40 fee; Luna NORMALNY27 is25+2; Kultura22 stays22.
    Luna's one reviewed price point is NOT a blanket2PLN commission rule.
    """
    if raw.get("ticket_grosz") is not None:
        return raw
    amount = raw.get("base_grosz")
    if type(amount) is not int or not 0 < amount <= 200000:
        return raw
    result = dict(raw)
    if cinema == "wisla":
        nominal = re.fullmatch(
            r"normalny\s*([0-9]+(?:[,.][0-9]{1,2})?)", raw["name"].strip(), re.I
        )
        if nominal:
            ticket = grosz(nominal[1])
            if ticket <= amount:
                result.update(
                    ticket_grosz=ticket,
                    total_grosz=amount,
                    online_fee_grosz=amount - ticket,
                )
    elif cinema == "luna":
        if normalized(raw["name"]) == "normalny" and amount == 2700:
            result.update(
                ticket_grosz=2500,
                total_grosz=2700,
                online_fee_grosz=200,
                estimated=True,
                basis="inferred_from_verified_luna_price_point",
            )
    elif cinema in {"atlantic", "tecza", "amondo", "muranow", "iluzjon", "kultura"}:
        # Returned amounts match nominal tariffs. Missing surcharge data must
        # not erase a known ticket price or imply a zero surcharge.
        result.update(ticket_grosz=amount)
        if (
            cinema == "kultura"
            and amount == 2200
            and normalized(raw["name"]) == "normalny tydzien"
        ):
            result.update(total_grosz=2200, online_fee_grosz=0)
    return result


def multikino_offer(ticket: dict[str, Any]) -> dict[str, Any]:
    total, fee = ticket["priceInCents"], ticket.get("feePriceInCents")
    if type(total) is not int or isinstance(fee, bool):
        raise PriceSourceError("Invalid Multikino tariff amounts")
    if fee is None:
        return offer(ticket["name"], total, zone=ticket["name"], available=True)
    if type(fee) is not int or not 0 <= fee < total:
        raise PriceSourceError("Invalid Multikino fee amount")
    return offer(
        ticket["name"],
        total - fee,
        ticket=total - fee,
        total=total,
        online_fee=fee,
        zone=ticket["name"],
        available=True,
    )


def rest_offer(item: dict[str, Any]) -> dict[str, Any]:
    """Keep hall/format supplements in the ticket; separate only internet fees."""
    base = grosz(item["price"], allow_zero=True)
    total = grosz(item["priceWithMandatoryExtraFees"], allow_zero=True)
    if base == total == 0:
        return offer(item["name"], 0, ticket=0, total=0, online_fee=0)
    fees = item.get("extraFees")
    if not isinstance(fees, list) or any(
        type(f.get("isOptional")) is not bool for f in fees
    ):
        return offer(item["name"], base, total=total)
    mandatory = [f for f in fees if not f["isOptional"]]
    amounts = [(f, grosz(f["price"], allow_zero=True)) for f in mandatory]
    if base + sum(amount for _, amount in amounts) != total:
        raise PriceSourceError("Mandatory price supplements do not reconcile")
    online = sum(
        amount
        for f, amount in amounts
        if normalized(f["name"]) in {"oplata internetowa", "doplata internetowa"}
    )
    return offer(
        item["name"], base, total=total, ticket=total - online, online_fee=online
    )


def ujazdowski_offers(html: str, starts: int) -> list[dict[str, Any]]:
    soup = BeautifulSoup(html, "lxml")
    if not expected_html(soup.get_text(" ", strip=True), starts):
        raise PriceSourceError("Ujazdowski screening time mismatch")
    out = []
    for row in soup.select("tr.ticket-table-row"):
        cells = row.find_all("td", recursive=False)
        if len(cells) < 3 or eligibility(cells[0].get_text()) != "adult":
            continue
        selector = row.select_one("select.selectTicket")
        if not selector or selector.has_attr("disabled"):
            continue
        option = selector.find("option", value=re.compile(r"^1\$"))
        amount = re.fullmatch(r"\s*([0-9]+[,.][0-9]{2})\s*zł\s*", cells[1].get_text())
        if option and amount:
            ticket = grosz(amount[1])
            fields = str(option["value"]).split("$")
            if (
                len(fields) != 3
                or grosz(fields[1]) != ticket
                or grosz(fields[2]) != ticket
            ):
                raise PriceSourceError("Ujazdowski single-ticket price mismatch")
            out.append(
                offer(
                    cells[0].get_text(strip=True), ticket, ticket=ticket, available=True
                )
            )
    return out
