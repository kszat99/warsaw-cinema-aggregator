"""Read-only Amondo booking API; never substitute a nearby screening."""

import json
import re
from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from .seat_providers import transport_details, transport_outcome


def booking_identity(url: str) -> tuple[str, str]:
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


def probe(
    client: httpx.Client,
    show_id: str,
    starts_at_ms: int,
    *,
    title: str | None = None,
    verified_event_id: str | None = None,
) -> dict[str, Any]:
    if not show_id.isdigit():
        raise ValueError("Invalid Amondo show ID")
    result: dict[str, Any] = dict(
        outcome="data_validation_error",
        available=None,
        unavailable=None,
        capacity=None,
        http_status=None,
        cooldown_ms=0,
    )
    details: dict[str, Any] = {"phase": "repertoire"}
    result["diagnostics"] = details

    def read(url: str, params: dict[str, Any] | None = None) -> Any:
        response = client.get(
            url,
            params=params,
            follow_redirects=False,
            headers={"Accept": "application/json"},
        )
        result["http_status"] = response.status_code
        details["returned_path"] = urlsplit(url).path
        if response.status_code in {403, 429}:
            retry = response.headers.get("Retry-After", "")
            result["cooldown_ms"] = (
                max(900_000, min(int(retry), 86400) * 1000)
                if retry.isdigit()
                else 900_000
            )
        response.raise_for_status()
        if response.status_code != 200 or len(response.content) > 2_000_000:
            raise ValueError("Unexpected status or oversized booking response")
        return response.json()

    try:
        events = read(
            "https://api.biletomat.pl/marketplace/repertoire",
            {"organizerId": "1772", "showId": show_id, "page": 0, "size": 100},
        )
        if not isinstance(events, list):
            raise ValueError("Unexpected repertoire structure")
        details["returned_events"] = len(events)
        details["returned_event_samples"] = []
        matches = []
        for event in events:
            start = datetime.fromisoformat(event["displayPeriod"]["startsAt"])
            if start.tzinfo is None:
                start = start.replace(tzinfo=ZoneInfo("Europe/Warsaw"))
            if len(details["returned_event_samples"]) < 5:
                identity = str(event.get("id", ""))
                details["returned_event_samples"].append(
                    {
                        "event_id": identity
                        if re.fullmatch(r"[0-9]{1,12}", identity)
                        else None,
                        "starts_at": start.isoformat(),
                    }
                )
            if (
                int(start.timestamp() * 1000) == starts_at_ms
                and str(event.get("show", {}).get("id")) == show_id
                and str(event.get("organizer", {}).get("id")) == "1772"
            ):
                matches.append(event)
        if len(matches) > 1 and title:
            # The provider can put two halls under one show/start. Room suffixes
            # in the full advertised event title are part of screening identity.
            expected = " ".join(title.split()).casefold()
            exact = [
                event
                for event in matches
                if " ".join(str(event.get("title", "")).split()).casefold() == expected
            ]
            if len(exact) == 1:
                matches = exact
                details["event_selection"] = "exact_advertised_title"
        if not matches:
            result["outcome"] = "listing_absent"
            details["reason"] = (
                "Exact screening absent from Amondo repertoire; "
                "sales cutoff is not established"
            )
            details["repertoire_listing_absent"] = True
            if verified_event_id is not None:
                if not re.fullmatch(r"[0-9]{1,12}", verified_event_id):
                    raise ValueError("Invalid previously verified event identity")
                # This was the exact show/start in a previous success. A provider
                # may since have moved it, so fallback responses are diagnostic
                # only until the current repertoire reconfirms that identity.
                event_id = verified_event_id
                details["identity_source"] = "previous_success_exact_show_start"
            elif title:
                try:
                    page = client.get(
                        "https://kinoamondo.pl/repertuar/", follow_redirects=False
                    )
                    page.raise_for_status()
                    if page.status_code == 200 and len(page.content) <= 2_000_000:
                        evidence = sold_out_evidence(page.text, title, starts_at_ms)
                        if evidence:
                            result["outcome"] = "sales_unavailable"
                            details.update(evidence)
                except httpx.HTTPError as error:
                    details["repertoire_verification"] = transport_details(error)
                return result
            else:
                return result
        elif len(matches) != 1:
            details.update(
                reason=(
                    "Multiple booking events match the same show and start; hall or "
                    "ticket variant is ambiguous"
                ),
                matching_event_ids=[str(e.get("id"))[:12] for e in matches[:5]],
            )
            return result
        else:
            event = matches[0]
            event_id = str(event["id"])
            if (
                not event_id.isdigit()
                or str(event["show"]["id"]) != show_id
                or str(event["organizer"]["id"]) != "1772"
            ):
                raise ValueError("Booking event identity mismatch")
            details["identity_source"] = "current_repertoire"
        details["event_id"] = event_id
        details["phase"] = "sales_info"
        items = read("https://biletomat.pl/api-ui/salesInfo", {"events": event_id})
        if (
            not isinstance(items, list)
            or len(items) != 1
            or str(items[0]["eventId"]) != event_id
        ):
            raise ValueError("Sales response event mismatch")
        primary = items[0]["saleInfo"]["primarySale"]
        availability = primary["availability"]
        if type(availability.get("available")) is not bool:
            raise ValueError("Missing explicit availability state")
        if not matches:
            details["previously_verified_event_availability"] = {
                "available": availability["available"],
                "status": str(availability.get("status", "unknown"))[:100],
                "sold_out": availability.get("soldOut") is True,
                "finished": availability.get("finished") is True,
            }
            state = (
                "sold out"
                if availability.get("soldOut") is True
                else "available"
                if availability["available"]
                else "unavailable"
            )
            details["reason"] = (
                "Exact screening absent from Amondo repertoire; previously verified "
                f"event reports {state} but current screening identity is unconfirmed"
            )
            return result
        details["sales_status"] = str(availability.get("status", "unknown"))[:100]
        details["sales_stop_at"] = str(availability.get("stopDate", ""))[:60]
        if availability["available"] is False:
            result["outcome"] = "sales_unavailable"
            details["reason"] = "Amondo explicitly reports ticket sales unavailable"
            details["sold_out"] = availability.get("soldOut") is True
            details["sold_out_confirmed"] = availability.get("soldOut") is True
            details["finished"] = availability.get("finished") is True
            return result
        places = primary["availablePlaces"]
        if not isinstance(places, list):
            raise ValueError("Invalid available places")
        numbered = [p for p in places if p["placeType"] == "NUMBERED"]
        unnumbered = sum(p["placeType"] == "UNNUMBERED" for p in places)
        details.update(
            available_places_count=len(places),
            numbered_available_places=len(numbered),
            unnumbered_available_places=unnumbered,
            other_available_places=len(places) - len(numbered) - unnumbered,
        )
        if unnumbered and not numbered and unnumbered == len(places):
            # An offer is not a numbered seat; several price categories may share
            # one allocation, so never sum their quantities into invented capacity.
            quantities = [p.get("remainingQuantity") for p in places]
            if any(
                q is not None and (type(q) is not int or not 0 <= q <= 1_000_000)
                for q in quantities
            ):
                raise ValueError("Invalid unnumbered ticket quantity")
            details.update(
                mode="unnumbered",
                ticket_option_displayed=True,
                remaining_quantity_known=len(places) == 1 and quantities[0] is not None,
                remaining_tickets=quantities[0] if len(places) == 1 else None,
                reason=(
                    "Unnumbered ticket offer available; numbered seat map is not "
                    "applicable"
                ),
            )
            result["outcome"] = "availability_only"
            return result
        if unnumbered or details["other_available_places"]:
            raise ValueError(
                "Mixed or unknown ticket allocation cannot establish seat counts"
            )
        if len({p["id"] for p in numbered}) != len(numbered):
            raise ValueError("Duplicate available seat identities")
        if any(
            type(p.get("remainingQuantity")) is not int
            or p["remainingQuantity"] not in {0, 1}
            for p in numbered
        ):
            raise ValueError("Invalid numbered seat quantities")
        available = sum(p["remainingQuantity"] for p in numbered)
        details["phase"] = "seat_map"
        layout = read(f"https://biletomat.pl/api-ui/seats-plan/{event_id}")
        schema = json.loads(layout["classicSeatsPlanData"]["schema"])
        svg = schema["image"].replace('\\"', '"')
        seats = BeautifulSoup(svg, "html.parser").select(
            '[data-type="place"][data-place]'
        )
        identities = {(seat.get("data-row"), seat["data-place"]) for seat in seats}
        capacity = len(seats)
        if (
            not 0 < capacity <= 5000
            or len(identities) != capacity
            or available > capacity
        ):
            raise ValueError("Invalid seat layout or availability exceeds capacity")
        result.update(
            outcome="success",
            available=available,
            unavailable=capacity - available,
            capacity=capacity,
        )
        details["count_source"] = "numbered availablePlaces and seat layout"
    except httpx.HTTPStatusError as error:
        result["outcome"] = (
            "blocked" if error.response.status_code in {403, 429} else "upstream_error"
        )
        details["reason"] = "Amondo booking API returned an HTTP error"
    except httpx.TimeoutException as error:
        result.setdefault("diagnostics", {}).update(transport_details(error))
        result["outcome"] = "timeout"
        details["reason"] = "Amondo booking API timed out"
    except httpx.HTTPError as error:
        result.setdefault("diagnostics", {}).update(transport_details(error))
        result["outcome"] = transport_outcome(error)
        details["reason"] = "Amondo booking API connection failed"
    except (ValueError, KeyError, TypeError, AttributeError):
        result["outcome"] = "data_validation_error"
        details["reason"] = (
            "Amondo response failed identity, structure or seat-count validation"
        )
    return result


def sold_out_evidence(
    html: str, title: str, starts_at_ms: int
) -> dict[str, Any] | None:
    """Require date, exact title and time before trusting sold-out prose."""
    start = datetime.fromtimestamp(starts_at_ms / 1000, ZoneInfo("Europe/Warsaw"))
    tabs = BeautifulSoup(html, "html.parser").find("div", class_="fw-tabs")
    if tabs is None:
        return None
    dates = tabs.find("ul")
    if dates is None:
        return None
    labels = dates.find_all("li")
    panels = tabs.find_all("div", recursive=False)
    for label, panel in zip(labels, panels, strict=False):
        if not re.search(r"\b" + re.escape(start.strftime("%d.%m.")), label.get_text()):
            continue
        for heading in panel.find_all(["h2", "h3"]):
            if " ".join(heading.get_text().split()) != " ".join(title.split()):
                continue
            container = heading.parent
            if container is None:
                continue
            if not any(
                re.search(
                    r"(?<!\d)" + start.strftime("%H:%M") + r"(?!\d)", t.get_text()
                )
                for t in container.select(".time-wrap .time")
            ):
                continue
            phrase = "BILETY NA POKAZ ZOSTAŁY WYPRZEDANE"
            if any(
                phrase in t.get_text(" ", strip=True).upper()
                for t in container.find_all("strong")
            ):
                return {
                    "reason": "Cinema explicitly reports this screening sold out",
                    "sold_out_confirmed": True,
                    "provider_message": phrase,
                    "source_url": "https://kinoamondo.pl/repertuar/",
                    "phase": "cinema_repertoire",
                }
    return None
