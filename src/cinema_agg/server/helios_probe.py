"""Read-only Helios screening/occupancy endpoints. Never creates an order."""

from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from time import monotonic
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup

from .contracts import LegacyScreening
from .seat_providers import transport_details, transport_outcome

CINEMA = "4ca060df-c4f2-4157-8905-bf46527aae58"
API = "https://restapi.helios.pl/api/cinema/" + CINEMA
_layout_cache: dict[tuple[str, int], tuple[float, frozenset[str]]] = {}


def physical_layout(
    get: Callable[[str], Any], details: Any, event: str
) -> frozenset[str] | None:
    screen_id = details.get("screenId")
    if not screen_id:
        return None  # Older responses: retain strict declared-capacity validation.
    screen_id = str(UUID(screen_id))
    key = (
        event if details.get("isScreenSwapping") is True else screen_id,
        details["maxOccupancy"],
    )
    cached = _layout_cache.get(key)
    if cached and monotonic() - cached[0] < 6 * 3600:
        return cached[1]
    models = get("/screen?screeningId=" + event)
    model = next((m for m in models if str(UUID(m["id"])) == screen_id), None)
    if model is None:
        raise ValueError("Screening's physical seat layout is unavailable")
    cells = model["seats"]
    if any(s["kind"] not in {0, 1, "0", "1"} for s in cells):
        raise ValueError("Unknown Helios layout cell kind")
    ids = [str(UUID(s["id"])) for s in cells if s["kind"] in {0, "0"}]
    if (
        len(set(ids)) != len(ids)
        or not 0 < len(ids) <= 5000
        or len(ids) < details["maxOccupancy"]
    ):
        raise ValueError("Physical seat layout disagrees with declared capacity")
    if len(_layout_cache) >= 32:
        _layout_cache.clear()
    result = frozenset(ids)
    _layout_cache[key] = (monotonic(), result)
    return result


async def fetch_screenings(
    client: httpx.AsyncClient, target: date
) -> list[LegacyScreening]:
    from cinema_agg.normalize import normalize_title

    zone = ZoneInfo("Europe/Warsaw")
    start = datetime.combine(target, datetime.min.time(), zone)
    params = dict(
        dateTimeFrom=start.isoformat(),
        dateTimeTo=(start + timedelta(days=1)).isoformat(),
    )
    response = await client.get(
        API + "/screening", params=params, follow_redirects=False
    )
    response.raise_for_status()
    items = response.json()
    response = await client.get(
        "https://restapi.helios.pl/api/movie",
        params={**params, "cinemaId": CINEMA},
        follow_redirects=False,
    )
    response.raise_for_status()
    movies = {m["id"]: m for m in response.json()}
    rows = []
    for item in items:
        instant = datetime.fromisoformat(item["screeningTimeFrom"])
        if (
            item["cinemaId"] != CINEMA
            or instant.tzinfo is None
            or instant.astimezone(zone).date() != target
        ):
            raise ValueError("Helios repertoire scope mismatch")
        movie = movies[item["movieId"]]
        title = movie["title"]
        event = str(UUID(item["id"]))
        rows.append(
            LegacyScreening(
                cinema_id="57",
                cinema_name="Helios Blue City",
                title_raw=title,
                title_norm=normalize_title(title),
                starts_at=instant,
                scraped_at=datetime.now(UTC),
                duration_min=movie.get("duration"),
                booking_url=f"https://bilety.helios.pl/screen/{event}?cinemaId={CINEMA}",
                tags=[item["release"]] if item.get("release") else [],
            )
        )
    return rows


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
        provider_capacity = capacity
        phase = "seat_layout"
        layout = physical_layout(get, details, event)
        if layout is not None:
            capacity = len(layout)
        phase = "occupancy"
        occupancy = get("/screening/" + event + "/occupancy")
        occupied = occupancy["occupiedSeats"]
        locks = occupancy["lockGroups"]
        left = occupancy["seatsLeft"]
        total = occupancy["totalOccupied"]
        nonwheel_left = occupancy.get("seatsLeftExcludingWheelchair")
        result["diagnostics"] = dict(
            phase=phase,
            provider_max_occupancy=provider_capacity,
            provider_seats_left=left,
            provider_occupied=total,
            provider_seats_left_excluding_wheelchair=nonwheel_left,
            occupied_id_count=len(occupied) if isinstance(occupied, list) else None,
        )
        if (
            not isinstance(occupied, list)
            or not isinstance(locks, list)
            or type(left) is not int
            or type(total) is not int
            or len(set(occupied)) != len(occupied)
            or total != len(occupied)
            or not 0 <= left <= capacity
        ):
            raise ValueError("Provider occupancy counters disagree")
        occupied_ids = {str(UUID(x)) for x in occupied}
        locked_ids = {str(UUID(x)) for group in locks for x in group["lockedSeats"]}
        unavailable = len(occupied_ids | locked_ids)
        if layout is not None and not (occupied_ids | locked_ids) <= layout:
            _layout_cache.clear()
            raise ValueError(
                "Occupancy references seats absent from the physical layout"
            )
        if unavailable > capacity:
            raise ValueError("Occupied/blocked seats exceed capacity")
        if layout is None:
            consistent = left + total == capacity
        else:
            # Counters may include some/all lock groups. All such places must
            # be identified in the verified layout; never infer extra capacity.
            consistent = capacity - unavailable <= left <= capacity - total
        if not consistent:
            raise ValueError("Provider occupancy counters disagree")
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
                provider_max_occupancy=provider_capacity,
                provider_seats_left_excluding_wheelchair=nonwheel_left,
                layout_capacity_adjustment=capacity - provider_capacity,
                layout_verified=layout is not None,
                layout_screen_id=details.get("screenId"),
                blocked_not_occupied=len(locked_ids - occupied_ids),
                advertised_sale_time_to=details.get("saleTimeTo"),
            ),
        )
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        result["outcome"] = "blocked" if code in {403, 429} else "upstream_error"
        if code == 404 and phase == "screening":
            try:
                problem = exc.response.json()["error"]
                if (
                    problem.get("code") == 420
                    and problem.get("message") == "Nie znaleziono seansu"
                ):
                    result.update(
                        outcome="screening_missing",
                        diagnostics={
                            "reason": (
                                "Helios explicitly reports screening not found; "
                                "schedule verification required"
                            ),
                            "provider_response_code": 420,
                        },
                    )
            except (ValueError, KeyError, TypeError, AttributeError):
                pass
        if code == 400:
            try:
                message = exc.response.json()["error"]["message"]
                if isinstance(message, str) and message.startswith(
                    "Krótkie prace utrzymaniowe."
                ):
                    result["diagnostics"] = dict(
                        reason="Helios reports temporary maintenance",
                        provider_maintenance=True,
                        provider_message=message[:500],
                    )
            except (ValueError, KeyError, TypeError):
                pass
        if code in {403, 429}:
            retry = exc.response.headers.get("Retry-After", "")
            result["cooldown_ms"] = max(
                900000, int(retry) * 1000 if retry.isdigit() else 0
            )
    except httpx.TimeoutException as error:
        result.setdefault("diagnostics", {}).update(transport_details(error))
        result["outcome"] = "timeout"
    except httpx.HTTPError as exc:
        result.setdefault("diagnostics", {}).update(transport_details(exc))
        result["outcome"] = transport_outcome(exc)
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        result.update(
            outcome="invalid_data",
            diagnostics={
                **result.get("diagnostics", {}),
                "phase": phase,
                "reason": str(exc)[:200],
            },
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
