"""Anonymous booking-session reads only; never selects seats or creates orders."""

import re
from collections import Counter
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx

from .seat_providers import MULTIKINO_CINEMAS, transport_details, transport_outcome

ORIGIN = "https://www.multikino.pl"
API = ORIGIN + "/api/microservice"
FREE = {0, 3, 7}
SOLD = {1, 9, 11}
RESERVED = {4, 8, 10}
KNOWN = FREE | SOLD | RESERVED | {12}
# Exact provider error paragraph observed after identity-validated session lookup.
# Generic prose mentioning unavailable seats is not proof of sold-out status.
SOLD_OUT_ERROR_HTML = "<p><strong>reason:</strong> seats sold out</p>"


def explicit_sold_out(message: Any) -> bool:
    return isinstance(message, str) and SOLD_OUT_ERROR_HTML in " ".join(
        message.casefold().split()
    )


def booking_identity(url: str) -> tuple[str, str]:
    p = urlsplit(url)
    match = re.fullmatch(
        r"/rezerwacja-biletow/podsumowanie/([0-9]{4})/HO[0-9]{8}/([0-9]{1,12})", p.path
    )
    if p.scheme != "https" or p.netloc != "www.multikino.pl" or not match:
        raise ValueError("Unapproved Multikino booking identity")
    if match[1] not in MULTIKINO_CINEMAS:
        raise ValueError("Multikino venue not enabled")
    return match[1], match[2]


def parse(data: dict[str, Any]) -> dict[str, Any]:
    physical: dict[str, int] = {}
    coordinates = set()
    for row in data["seatRows"]:
        for seat in row["columns"]:
            if seat is None:
                continue
            status = seat["seatStatus"]
            if type(status) is not int or status not in KNOWN:
                raise ValueError("Unknown Multikino seat status")
            coordinate = (
                seat["areaCategoryCode"],
                seat["areaNumber"],
                seat["rowIndex"],
                seat["columnIndex"],
            )
            if coordinate in coordinates:
                raise ValueError("Duplicate seat coordinate")
            coordinates.add(coordinate)
            key = (
                f"{coordinate[0]}_{coordinate[1]:03d}_"
                f"{coordinate[2]:03d}_{coordinate[3]:03d}"
            )
            sofa = seat["sofaSeatCount"]
            if type(sofa) is not int or sofa not in {0, 2, 3}:
                raise ValueError("Unknown sofa size")
            keys = seat.get("seatsInGroup") if sofa else [key]
            if (
                not isinstance(keys, list)
                or not all(isinstance(k, str) for k in keys)
                or len(set(keys)) != len(keys)
                or len(keys) != (sofa or 1)
            ):
                raise ValueError("Invalid sofa group")
            for k in keys:
                if k in physical and physical[k] != status:
                    raise ValueError("Inconsistent shared sofa status")
                physical[k] = status
    if not 0 < len(physical) <= 5000:
        raise ValueError("Missing or oversized seat map")
    counts = Counter(physical.values())
    available = sum(counts[s] for s in FREE)
    return dict(
        outcome="success",
        available=available,
        unavailable=len(physical) - available,
        capacity=len(physical),
        diagnostics=dict(
            phase="seat_map",
            count_source="multikino_seat_status",
            sold_status_seats=sum(counts[s] for s in SOLD),
            reserved_status_seats=sum(counts[s] for s in RESERVED),
            not_bookable_seats=counts[12],
            status_counts=dict(counts),
        ),
    )


def probe(
    client: httpx.Client, event: str, starts_at_ms: int, *, cinema: str = "0040"
) -> dict[str, Any]:
    result: dict[str, Any] = dict(
        available=None, unavailable=None, capacity=None, http_status=None, cooldown_ms=0
    )
    phase = "guest_session"
    response = None
    client.cookies.clear()
    try:
        if cinema not in MULTIKINO_CINEMAS or not re.fullmatch(r"[0-9]{1,12}", event):
            raise ValueError("Invalid session ID")
        # Same anonymous guest endpoint used by the public booking app. Tokens
        # live only in this client's cookie jar and are never persisted or logged.
        response = client.post(
            API + "/auth/token", headers={"Accept": "application/json"}, timeout=20
        )
        result["http_status"] = response.status_code
        response.raise_for_status()
        phase = "screening"
        response = client.get(
            API + "/showings/cinemas/" + cinema + "/showings/" + event,
            follow_redirects=False,
            timeout=20,
        )
        result["http_status"] = response.status_code
        response.raise_for_status()
        details = response.json()["result"]
        start = datetime.fromisoformat(details["showTimeWithTimeZone"])
        if (
            str(details["id"]) != event
            or details["venueCode"] != cinema
            or start.tzinfo is None
        ):
            raise ValueError("Screening identity or start time mismatch")
        if int(start.timestamp() * 1000) != starts_at_ms:
            result.update(
                outcome="screening_missing",
                diagnostics=dict(
                    phase=phase,
                    reason="provider_start_changed",
                    expected_start_ms=starts_at_ms,
                    provider_start_ms=int(start.timestamp() * 1000),
                    provider_start=start.isoformat(),
                ),
            )
            return result
        if details.get("isBookingClosed") is True:
            result.update(
                outcome="sales_unavailable",
                diagnostics=dict(
                    phase=phase,
                    reason="Multikino explicitly reports booking closed",
                    sold_out_confirmed=details.get("isSoldOut") is True,
                ),
            )
            return result
        phase = "seat_map"
        response = client.get(
            API + "/booking/Session/" + cinema + "/" + event + "/seats",
            follow_redirects=False,
            timeout=20,
        )
        result["http_status"] = response.status_code
        response.raise_for_status()
        result.update(parse(response.json()["result"]))
        result["diagnostics"]["provider_is_sold_out"] = details.get("isSoldOut")
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        result["outcome"] = "blocked" if code in {403, 429} else "upstream_error"
        if code == 404 and phase == "screening":
            result.update(
                outcome="screening_missing",
                diagnostics=dict(
                    phase=phase,
                    reason=(
                        "Multikino event details returned HTTP 404; schedule "
                        "verification required"
                    ),
                ),
            )
        if code == 400 and phase == "seat_map":
            try:
                error_payload = exc.response.json()
            except ValueError:
                error_payload = None
            if isinstance(error_payload, dict) and explicit_sold_out(
                error_payload.get("errorMessage")
            ):
                result.update(
                    outcome="sales_unavailable",
                    diagnostics=dict(
                        phase=phase,
                        reason="Multikino explicitly reports seats sold out",
                        sold_out_confirmed=True,
                    ),
                )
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
            outcome="invalid_data", diagnostics=dict(phase=phase, reason=str(exc)[:200])
        )
    finally:
        if result.get("outcome") != "success":
            diagnostic = result.setdefault("diagnostics", {})
            diagnostic.update(
                phase=phase,
                reason=diagnostic.get(
                    "reason", "Multikino did not return valid seating data"
                ),
            )
            # Auth responses contain secrets. Retain only approved booking error
            # fields, not arbitrary JSON that might include credentials.
            if response is not None and phase != "guest_session":
                diagnostic["path"] = response.url.path
                try:
                    payload = response.json()
                    diagnostic["provider_response_code"] = payload.get("responseCode")
                    diagnostic["provider_message"] = str(
                        payload.get("errorMessage") or ""
                    )[:500]
                except (ValueError, AttributeError):
                    diagnostic["reason"] += "; non-JSON response"
        client.cookies.clear()
    return result
