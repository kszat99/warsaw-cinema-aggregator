"""Read-only Bilety24 pages: numbered seats or unnumbered booking options."""

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from .seat_providers import transport_details, transport_outcome

ORIGIN = "https://kinoelektronik.pl"
ORIGINS = {"elektronik": ORIGIN, "luna": "https://kinoluna.bilety24.pl"}
SEATS = re.compile(r'\bseats\s*=\s*(\[\s*\{"object_type".*?\])\s*;', re.S)
SALES_ENDED_MESSAGE = "Sprzedaż biletów na to wydarzenie została zakończona"


def booking_identity(url: str, cinema: str = "elektronik") -> tuple[str, str]:
    parts = urlsplit(url)
    ids = parse_qs(parts.query).get("id", [])
    if (
        cinema not in ORIGINS
        or parts.scheme != "https"
        or parts.netloc != urlsplit(ORIGINS[cinema]).netloc
        or parts.path != "/kup-bilety/"
        or len(ids) != 1
        or not re.fullmatch(r"[0-9]{1,12}", ids[0])
    ):
        raise ValueError("Unapproved Elektronik booking identity")
    return cinema, ids[0]


def probe(
    client: httpx.Client, event: str, starts_at_ms: int, *, cinema: str = "elektronik"
) -> dict[str, Any]:
    result: dict[str, Any] = dict(
        available=None, unavailable=None, capacity=None, http_status=None, cooldown_ms=0
    )
    response = None
    client.cookies.clear()
    try:
        if cinema not in ORIGINS:
            raise ValueError("Unapproved Bilety24 cinema")
        url = ORIGINS[cinema] + "/kup-bilety/?id=" + event
        booking_identity(url, cinema)
        response = client.get(url, follow_redirects=False, timeout=20)
        result["http_status"] = response.status_code
        if response.status_code in {403, 429}:
            retry = response.headers.get("Retry-After", "")
            result.update(
                outcome="blocked",
                cooldown_ms=max(900000, int(retry) * 1000 if retry.isdigit() else 0),
            )
            return result
        response.raise_for_status()
        if response.status_code != 200 or len(response.content) > 5_000_000:
            raise ValueError("Unexpected booking response or oversized page")
        soup = BeautifulSoup(response.text, "lxml")
        for node in soup.select("script, style, input, textarea"):
            node.decompose()
        visible = " ".join(soup.get_text(" ", strip=True).split())
        unavailable = next(
            (
                phrase
                for phrase in (
                    "Sprzedaż internetowa zakończona",
                    "Sprzedaż nie jest aktywna",
                    "Brak dostępnych biletów",
                    "Wszystkie bilety zostały wyprzedane",
                    SALES_ENDED_MESSAGE,
                )
                if phrase.casefold() in visible.casefold()
            ),
            None,
        )
        if unavailable:
            result.update(
                outcome="sales_unavailable",
                diagnostics=dict(
                    phase="booking_page",
                    reason=(
                        "Provider explicitly reports ticket sales have ended"
                        if unavailable == SALES_ENDED_MESSAGE
                        else "Provider explicitly reports tickets unavailable"
                    ),
                    provider_message=unavailable,
                    response_text=visible[:24000],
                    sold_out_confirmed=unavailable
                    == "Wszystkie bilety zostały wyprzedane",
                    finished=unavailable == SALES_ENDED_MESSAGE,
                ),
            )
            return result
        expected = datetime.fromtimestamp(
            starts_at_ms / 1000, ZoneInfo("Europe/Warsaw")
        ).strftime("%d.%m.%Y, %H:%M")
        if expected not in visible:
            raise ValueError(
                "Booking page does not identify the expected screening date/time"
            )
        match = SEATS.search(response.text)
        if match:
            objects = json.loads(match[1])
            if not isinstance(objects, list):
                raise ValueError("Invalid seat array")
            seats = [
                s
                for s in objects
                if s.get("object_type") == "seat" and str(s.get("object_active")) == "1"
            ]
            ids = [str(s.get("object_id", "")) for s in seats]
            if (
                not 0 < len(seats) <= 5000
                or len(set(ids)) != len(ids)
                or any(s.get("object_id") in {None, ""} for s in seats)
                or any(str(s.get("object_status")) not in {"0", "1"} for s in seats)
            ):
                raise ValueError("Invalid, duplicate or unknown seat states")
            available = sum(str(s["object_status"]) == "0" for s in seats)
            result.update(
                outcome="success",
                available=available,
                unavailable=len(seats) - available,
                capacity=len(seats),
                diagnostics=dict(
                    phase="seat_map",
                    count_source="bilety24_inline_seats",
                    mode="numbered",
                ),
            )
        else:
            original = BeautifulSoup(response.text, "lxml")
            options = original.select(
                ".b24-unnumbered-ticket input.b24_qty_new[data-id]"
            )
            offered = any(
                str(n.get("data-id")) == event
                and not n.has_attr("disabled")
                and str(n.get("max", "")).isdigit()
                and int(str(n["max"])) > 0
                for n in options
            )
            if "Wybór miejsc nienumerowanych" not in visible or not offered:
                raise ValueError(
                    "Neither a numbered map nor a recognized "
                    "unnumbered ticket option was returned"
                )
            result.update(
                outcome="availability_only",
                diagnostics=dict(
                    phase="booking_page",
                    reason="Unnumbered ticket option displayed; "
                    "remaining quantity is not exposed",
                    mode="unnumbered",
                    ticket_option_displayed=True,
                    remaining_quantity_known=False,
                ),
            )
    except httpx.HTTPStatusError:
        result["outcome"] = "upstream_error"
    except httpx.TimeoutException as error:
        result.setdefault("diagnostics", {}).update(transport_details(error))
        result["outcome"] = "timeout"
    except httpx.HTTPError as exc:
        result.setdefault("diagnostics", {}).update(transport_details(exc))
        result["outcome"] = transport_outcome(exc)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        result.update(
            outcome="invalid_data",
            diagnostics=dict(phase="booking_page", reason=str(exc)[:200]),
        )
    finally:
        if response is not None and result.get("outcome") not in {
            "success",
            "availability_only",
        }:
            soup = BeautifulSoup(response.text, "lxml")
            for n in soup.select("script, style, input, textarea"):
                n.decompose()
            visible = soup.get_text(" ", strip=True)
            result.setdefault("diagnostics", {}).update(
                path=response.url.path,
                response_text=visible[:24000],
                response_text_truncated=len(visible) > 24000,
            )
        client.cookies.clear()
    return result
