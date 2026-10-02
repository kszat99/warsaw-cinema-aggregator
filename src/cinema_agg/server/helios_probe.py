"""Read-only Helios screening/occupancy endpoints. Never creates an order."""

from datetime import datetime
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
from bs4 import BeautifulSoup

from .seat_providers import transport_outcome

CINEMA = "4ca060df-c4f2-4157-8905-bf46527aae58"
API = "https://restapi.helios.pl/api/cinema/" + CINEMA


def booking_identity(url: str) -> tuple[str, str]:
    p = urlsplit(url)
    if (
        p.scheme != "https"
        or p.netloc != "bilety.helios.pl"
        or parse_qs(p.query).get("cinemaId") != [CINEMA]
        or not p.path.startswith("/screen/")
    ):
        raise ValueError("Unapproved Helios booking identity")
    return CINEMA, str(UUID(p.path.removeprefix("/screen/")))


def probe(client: httpx.Client, event: str, starts_at_ms: int) -> dict[str, Any]:
    result: dict[str, Any] = dict(
        available=None, unavailable=None, capacity=None, http_status=None, cooldown_ms=0
    )
    phase = "screening"
    response = None
    client.cookies.clear()
    try:
        event = str(UUID(event))

        def get(path: str) -> Any:
            nonlocal response
            response = client.get(API + path, follow_redirects=False, timeout=20)
            result["http_status"] = response.status_code
            response.raise_for_status()
            return response.json()

        details = get("/screening/" + event)
        start = datetime.fromisoformat(details["screeningTimeFrom"])
        if (
            details["id"] != event
            or details["cinemaId"] != CINEMA
            or start.tzinfo is None
            or int(start.timestamp() * 1000) != starts_at_ms
        ):
            raise ValueError("Screening identity or start time mismatch")
        if details.get("generalAdmission") is not False:
            raise ValueError("Numbered seating not established")
        capacity = details["maxOccupancy"]
        if type(capacity) is not int or not 0 < capacity <= 5000:
            raise ValueError("Invalid provider capacity")
        phase = "occupancy"
        occupancy = get("/screening/" + event + "/occupancy")
        occupied = occupancy["occupiedSeats"]
        locks = occupancy["lockGroups"]
        left = occupancy["seatsLeft"]
        total = occupancy["totalOccupied"]
        if (
            not isinstance(occupied, list)
            or not isinstance(locks, list)
            or type(left) is not int
            or type(total) is not int
            or len(set(occupied)) != len(occupied)
            or total != len(occupied)
            or not 0 <= left <= capacity
            or left + total != capacity
        ):
            raise ValueError("Provider occupancy counters disagree")
        occupied_ids = {str(UUID(x)) for x in occupied}
        locked_ids = {str(UUID(x)) for group in locks for x in group["lockedSeats"]}
        unavailable = len(occupied_ids | locked_ids)
        if unavailable > capacity:
            raise ValueError("Occupied/blocked seats exceed capacity")
        result.update(
            outcome="success",
            available=capacity - unavailable,
            unavailable=unavailable,
            capacity=capacity,
            diagnostics=dict(
                phase="occupancy",
                count_source="helios_screening_occupancy",
                provider_occupied=total,
                provider_seats_left=left,
                blocked_not_occupied=len(locked_ids - occupied_ids),
                advertised_sale_time_to=details.get("saleTimeTo"),
            ),
        )
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        result["outcome"] = "blocked" if code in {403, 429} else "upstream_error"
        if code in {403, 429}:
            retry = exc.response.headers.get("Retry-After", "")
            result["cooldown_ms"] = max(
                900000, int(retry) * 1000 if retry.isdigit() else 0
            )
    except httpx.TimeoutException:
        result["outcome"] = "timeout"
    except httpx.HTTPError as exc:
        result["outcome"] = transport_outcome(exc)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        result.update(
            outcome="invalid_data", diagnostics=dict(phase=phase, reason=str(exc)[:200])
        )
    finally:
        if response is not None and result.get("outcome") != "success":
            soup = BeautifulSoup(response.text, "lxml")
            for node in soup.select("script,style,input,textarea"):
                node.decompose()
            result.setdefault("diagnostics", {}).update(
                phase=phase,
                path=response.url.path,
                reason=result.get("diagnostics", {}).get(
                    "reason", "Helios request did not return valid seat data"
                ),
                response_text=soup.get_text(" ", strip=True)[:24000],
            )
        client.cookies.clear()
    return result
