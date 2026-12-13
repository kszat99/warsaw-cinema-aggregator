"""Independent, paced latest-price queue fed by published schedule revisions."""

import argparse
import hashlib
import importlib
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import Connection, Engine, text

from .contracts import utc_datetime
from .database import database_engine, require_schema
from .public_contracts import TicketPriceView
from .settings import Settings
from .ticket_price_sources import (
    PROVIDERS,
    PriceAvailabilityError,
    PriceSourceError,
    canonical,
    fetch,
    resolve_ticket_amount,
)

MINUTE = 60000
DAY = 1440 * MINUTE


def fresh_until(provider: str, starts: int, checked: int) -> int:
    """Absolute expiry, including the point a distant screening becomes near-term."""
    if provider == "helios":
        return checked + 6 * 60 * MINUTE
    return min(checked + 3 * DAY, max(checked + DAY, starts - 2 * DAY))


def refresh_at(provider: str, starts: int, checked: int) -> int:
    # Leave an hour for the shared provider queue before the quote expires.
    return max(checked + MINUTE, fresh_until(provider, starts, checked) - 60 * MINUTE)


def reconcile_refreshes(engine: Engine, now: int) -> int:
    """Move successful cached quotes forward without bypassing failure backoff."""
    with engine.connect() as db:
        rows = [
            dict(r)
            for r in db.execute(
                text(
                    "SELECT id,provider,starts_at_ms,checked_at_ms,next_attempt_ms "
                    "FROM ticket_prices "
                    "WHERE active=1 AND outcome='success' AND checked_at_ms IS NOT "
                    "NULL AND starts_at_ms>:now "
                    "AND (last_attempt_ms IS NULL OR last_attempt_ms<=checked_at_ms)"
                ),
                {"now": now},
            ).mappings()
        ]
    updates = []
    for row in rows:
        due = refresh_at(row["provider"], row["starts_at_ms"], row["checked_at_ms"])
        if row["next_attempt_ms"] > due:
            updates.append(
                dict(
                    id=row["id"],
                    checked=row["checked_at_ms"],
                    previous=row["next_attempt_ms"],
                    due=due,
                )
            )
    # Keep writes short; a published horizon may contain thousands of quotes.
    for offset in range(0, len(updates), 25):
        with engine.begin() as db:
            db.execute(
                text(
                    "UPDATE ticket_prices SET next_attempt_ms=:due WHERE id=:id AND "
                    "outcome='success' "
                    "AND checked_at_ms=:checked AND next_attempt_ms=:previous "
                    "AND (last_attempt_ms IS NULL OR last_attempt_ms<=checked_at_ms)"
                ),
                updates[offset : offset + 25],
            )
    return len(updates)


def identity(cinema: str, url: str, starts: int) -> str:
    return hashlib.sha256(
        json.dumps(
            [cinema, canonical(cinema, url), starts], separators=(",", ":")
        ).encode()
    ).hexdigest()


def plan(engine: Engine, now: int) -> int:
    with engine.connect() as db:
        require_schema(db)
        snapshot = db.execute(
            text("SELECT id FROM imports ORDER BY generated_at_ms DESC LIMIT 1")
        ).scalar()
        if (
            not snapshot
            or snapshot
            == db.execute(
                text("SELECT snapshot_id FROM ticket_price_worker WHERE id=1")
            ).scalar()
        ):
            return 0
        rows = [
            dict(r)
            for r in db.execute(
                text(
                    "SELECT cinema_id,booking_url,starts_at_ms,title_raw FROM "
                    "screenings WHERE snapshot_id=:id AND starts_at_ms>:now AND "
                    "starts_at_ms<:end AND booking_url IS NOT NULL"
                ),
                {"id": snapshot, "now": now, "end": now + 14 * DAY},
            ).mappings()
        ]
    pending = []
    for r in rows:
        if r["cinema_id"] not in PROVIDERS:
            continue
        try:
            url = canonical(r["cinema_id"], r["booking_url"])
            pending.append(
                dict(
                    id=identity(r["cinema_id"], url, r["starts_at_ms"]),
                    cinema=r["cinema_id"],
                    url=url,
                    start=r["starts_at_ms"],
                    title=r["title_raw"],
                    provider=PROVIDERS[r["cinema_id"]],
                )
            )
        except (ValueError, TypeError):
            continue
    with engine.begin() as db:
        db.execute(text("UPDATE ticket_prices SET active=0 WHERE active=1"))
        if pending:
            db.execute(
                text(
                    "INSERT INTO "
                    "ticket_prices(id,cinema_id,booking_url,starts_at_ms,title,"
                    "provider) VALUES(:id,:cinema,:url,:start,:title,:provider) ON "
                    "CONFLICT(id) DO UPDATE SET active=1,title=excluded.title"
                ),
                pending,
            )
        db.execute(
            text("UPDATE ticket_price_worker SET snapshot_id=:s WHERE id=1"),
            {"s": snapshot},
        )
        for provider in set(PROVIDERS.values()):
            db.execute(
                text(
                    "INSERT INTO ticket_price_providers(provider) VALUES(:p) ON "
                    "CONFLICT DO NOTHING"
                ),
                {"p": provider},
            )
        db.execute(
            text("DELETE FROM ticket_prices WHERE starts_at_ms<:old"),
            {"old": now - 30 * DAY},
        )
    return len(pending)


def claim(engine: Engine, now: int) -> list[dict[str, Any]]:
    reconcile_refreshes(engine, now)
    jobs = []
    with engine.begin() as db:
        for provider in db.execute(
            text(
                "SELECT provider FROM ticket_price_providers WHERE "
                "cooldown_until_ms<=:now AND last_request_ms<=:last ORDER BY "
                "last_request_ms,provider"
            ),
            {"now": now, "last": now - MINUTE},
        ).scalars():
            row = (
                db.execute(
                    text(
                        "SELECT * FROM ticket_prices WHERE active=1 AND provider=:p "
                        "AND starts_at_ms>:now AND next_attempt_ms<=:now ORDER BY CASE "
                        "WHEN starts_at_ms<:soon THEN 0 ELSE 1 END,starts_at_ms,CASE "
                        "WHEN checked_at_ms IS NULL THEN 0 ELSE 1 END,next_attempt_ms "
                        "LIMIT 1"
                    ),
                    {"p": provider, "now": now, "soon": now + 2 * DAY},
                )
                .mappings()
                .first()
            )
            if row:
                db.execute(
                    text(
                        "UPDATE ticket_price_providers SET last_request_ms=:now WHERE "
                        "provider=:p"
                    ),
                    {"now": now, "p": provider},
                )
                db.execute(
                    text(
                        "UPDATE ticket_prices SET "
                        "last_attempt_ms=:now,next_attempt_ms=:lease WHERE id=:id"
                    ),
                    {"now": now, "lease": now + 5 * MINUTE, "id": row["id"]},
                )
                jobs.append(dict(row))
    return jobs


def lookup(row: dict[str, Any]) -> dict[str, Any]:
    try:
        with httpx.Client(
            timeout=8,
            follow_redirects=False,
            headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "pl-PL"},
        ) as client:
            offers = [
                resolve_ticket_amount(row["cinema_id"], o) for o in fetch(row, client)
            ]
        if len(offers) > 500:
            raise ValueError("Too many tariff variants")
        return dict(
            outcome="success" if offers else "unavailable",
            offers=offers,
            reason="tariffs_collected" if offers else "no_verified_adult_offer",
        )
    except httpx.HTTPStatusError as exc:
        status = exc.response.status_code
        return dict(
            outcome="blocked"
            if status in {403, 429}
            else "screening_missing"
            if status in {404, 410}
            else "request_rejected"
            if 400 <= status < 500
            else "upstream_error",
            reason=f"http_{status}",
            retry_after=exc.response.headers.get("Retry-After"),
        )
    except httpx.TimeoutException:
        return dict(outcome="timeout", reason="provider_timeout")
    except httpx.HTTPError:
        return dict(outcome="network_error", reason="provider_network_error")
    except PriceAvailabilityError as exc:
        return dict(outcome=exc.outcome, reason=str(exc)[:160])
    except PriceSourceError as exc:
        return dict(outcome="invalid_data", reason=str(exc)[:160])
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration) as exc:
        # Parser messages are our fixed descriptions; no raw provider body/session.
        return dict(outcome="invalid_data", reason=type(exc).__name__)


def finish(
    engine: Engine, job: dict[str, Any], result: dict[str, Any], now: int
) -> None:
    outcome = result["outcome"]
    ok = outcome == "success"
    normal_outcomes = {"success", "unavailable", "sales_unavailable", "listing_absent"}
    failure = 0 if outcome in normal_outcomes else job["failures"] + 1
    normal_delay = refresh_at(job["provider"], job["starts_at_ms"], now) - now
    delay = (
        normal_delay
        if outcome in normal_outcomes
        else min(DAY, (15 * MINUTE) * 2 ** min(failure, 6))
    )
    with engine.begin() as db:
        db.execute(
            text(
                "UPDATE ticket_prices SET "
                "outcome=:outcome,reason=:reason,failures=:fail,next_attempt_ms=:next,"
                "checked_at_ms=CASE WHEN :ok THEN :now ELSE checked_at_ms END,"
                "offers_json=CASE WHEN :ok THEN :offers ELSE offers_json END WHERE "
                "id=:id"
            ),
            dict(
                outcome=outcome,
                reason=result["reason"],
                fail=failure,
                next=now + delay,
                ok=ok,
                now=now,
                offers=json.dumps(result.get("offers", [])),
                id=job["id"],
            ),
        )
        # A few broken event pages retried over hours are not a chain outage.
        # Open the transient circuit only for independent failures in a recent
        # window with no successful control. Explicit403/429 still pauses at once.
        counts = (
            db.execute(
                text(
                    "SELECT sum(outcome IN "
                    "('timeout','network_error','upstream_error')) AS bad,"
                    "sum(outcome='success') AS good FROM ticket_prices WHERE "
                    "provider=:p "
                    "AND active=1 AND last_attempt_ms>=:since"
                ),
                {"p": job["provider"], "since": now - 15 * MINUTE},
            )
            .mappings()
            .one()
        )
        failures = int(counts["bad"] or 0)
        pause = 0
        if outcome == "blocked":
            from .ratings import retry_after

            pause = max(now + DAY, retry_after(result.get("retry_after"), now))
        elif (
            outcome in {"timeout", "network_error", "upstream_error"}
            and failures >= 3
            and not counts["good"]
        ):
            pause = now + min(6 * 60 * MINUTE, 15 * MINUTE * 2 ** min(failures - 3, 5))
        db.execute(
            text(
                "UPDATE ticket_price_providers SET "
                "failures=:fail,cooldown_until_ms=max(cooldown_until_ms,:until) WHERE "
                "provider=:p"
            ),
            {"fail": failures, "until": pause, "p": job["provider"]},
        )
    print(
        json.dumps(
            {
                "event": "ticket_price_observation",
                "cinema_id": job["cinema_id"],
                "booking_url": job["booking_url"],
                "outcome": outcome,
                "reason": result["reason"],
                "offers": len(result.get("offers", [])),
            }
        ),
        flush=True,
    )


def view(row: dict[str, Any] | None, now: int) -> TicketPriceView:
    if not row:
        return TicketPriceView()
    checked = row.get("checked_at_ms")
    expiry = (
        fresh_until(row.get("provider", ""), row["starts_at_ms"], checked)
        if checked
        else None
    )
    stale = bool(expiry and now > expiry)
    if (
        not checked
        or stale
        or row["starts_at_ms"] <= now
        or row["outcome"]
        in {"unavailable", "screening_missing", "sales_unavailable", "listing_absent"}
    ):
        return TicketPriceView(
            checked_at=utc_datetime(checked) if checked else None,
            stale=stale,
            reason="stale" if stale else "not_available",
        )
    offers = json.loads(row.get("offers_json") or "[]")
    if not offers:
        return TicketPriceView(reason="no_verified_adult_offer")
    # A displayed online total is not evidence of the box-office ticket price.
    verified = [o for o in offers if o.get("ticket_grosz") is not None]
    if not verified:
        return TicketPriceView(
            reason="ticket_fee_split_unverified", checked_at=utc_datetime(checked)
        )
    chosen = min(verified, key=lambda o: o["ticket_grosz"])
    complete = (
        len(verified) == len(offers)
        and all(o.get("complete") for o in offers)
        and chosen.get("available")
        and row["outcome"] == "success"
        and now - checked <= 15 * MINUTE
    )
    return TicketPriceView(
        kind="estimated"
        if chosen.get("estimated")
        else "from"
        if complete
        else "normal",
        amount_grosz=chosen["ticket_grosz"],
        offer=chosen["name"],
        zone=chosen.get("zone"),
        fees_included=False,
        online_fee_grosz=chosen.get("online_fee_grosz"),
        online_total_grosz=chosen.get("total_grosz"),
        checked_at=utc_datetime(checked),
        stale=False,
        reason=chosen.get("basis", "inferred_adult_from_screening_range")
        if chosen.get("estimated")
        else "cheapest_verified"
        if complete
        else "confirmed_adult_tariff",
    )


def batch(
    db: Connection, rows: list[dict[str, Any]], now: int
) -> dict[int, TicketPriceView]:
    keys = {}
    for row in rows:
        try:
            keys[row["ordinal"]] = identity(
                row["cinema_id"], row["booking_url"] or "", row["starts_at_ms"]
            )
        except (ValueError, TypeError):
            pass
    if not keys:
        return {}
    params = {f"k{i}": key for i, key in enumerate(keys.values())}
    stored = {
        r["id"]: dict(r)
        for r in db.execute(
            text(
                "SELECT * FROM ticket_prices WHERE id IN ("
                + ",".join(":" + k for k in params)
                + ")"
            ),
            params,
        ).mappings()
    }
    return {ordinal: view(stored.get(key), now) for ordinal, key in keys.items()}


def health(path: Path, now: int) -> dict[str, Any]:
    if not (path.parent / "ticket-prices-enabled").exists():
        return {"status": "not_configured"}
    engine = database_engine(path, readonly=True)
    try:
        with engine.connect() as db:
            heartbeat = db.execute(
                text("SELECT heartbeat_ms FROM ticket_price_worker WHERE id=1")
            ).scalar()
            providers = [
                dict(r)
                for r in db.execute(
                    text("SELECT * FROM ticket_price_providers")
                ).mappings()
            ]
            counts = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT cinema_id,count(*) AS scheduled,sum(checked_at_ms IS "
                        "NOT NULL) AS collected,sum(outcome='invalid_data') AS invalid "
                        "FROM ticket_prices WHERE active=1 AND starts_at_ms>:now GROUP "
                        "BY cinema_id"
                    ),
                    {"now": now},
                ).mappings()
            ]
            near = [
                dict(r)
                for r in db.execute(
                    text(
                        "SELECT * FROM ticket_prices WHERE active=1 AND "
                        "starts_at_ms>:now AND starts_at_ms<:end"
                    ),
                    {"now": now, "end": now + DAY},
                ).mappings()
            ]
        coverage = dict(scheduled=len(near), displayable=0, stale=0, stale_over_30m=0)
        stale_quotes = []
        for row in near:
            quote = view(row, now)
            coverage["displayable"] += int(quote.amount_grosz is not None)
            verified = any(
                o.get("ticket_grosz") is not None
                for o in json.loads(row.get("offers_json") or "[]")
            )
            if (
                quote.stale
                and verified
                and row["outcome"]
                not in {
                    "unavailable",
                    "screening_missing",
                    "listing_absent",
                    "sales_unavailable",
                }
            ):
                coverage["stale"] += 1
                stale_quotes.append(
                    {
                        k: row[k]
                        for k in (
                            "cinema_id",
                            "title",
                            "starts_at_ms",
                            "provider",
                            "outcome",
                            "reason",
                            "checked_at_ms",
                            "next_attempt_ms",
                        )
                    }
                )
                expiry = fresh_until(
                    row["provider"], row["starts_at_ms"], row["checked_at_ms"]
                )
                coverage["stale_over_30m"] += int(now - expiry > 30 * MINUTE)
        freshness_attention = coverage["stale_over_30m"] >= 3
        problems = [p for p in providers if p["cooldown_until_ms"] > now]
        invalid_cinemas = {r["cinema_id"] for r in counts if r["invalid"] >= 3}
        paused = {p["provider"] for p in problems}
        errors = []
        if invalid_cinemas or paused:
            with engine.connect() as db:
                errors = [
                    dict(r)
                    for r in db.execute(
                        text(
                            "SELECT "
                            "cinema_id,provider,title,booking_url,outcome,reason FROM "
                            "ticket_prices WHERE active=1 "
                            "AND starts_at_ms>:now AND outcome NOT IN "
                            "('success','unavailable','pending') ORDER BY "
                            "last_attempt_ms DESC LIMIT 50"
                        ),
                        {"now": now},
                    ).mappings()
                    if r["provider"] in paused
                    or (
                        r["cinema_id"] in invalid_cinemas
                        and r["outcome"] == "invalid_data"
                    )
                ][:3]
        return {
            "status": "attention"
            if not heartbeat
            or now - heartbeat > 10 * MINUTE
            or problems
            or errors
            or freshness_attention
            else "ok",
            "heartbeat_ms": heartbeat,
            "providers": problems,
            "cinemas": counts,
            "errors": errors,
            "next24h": coverage,
            "stale_quotes": stale_quotes,
            "freshness_attention": freshness_attention,
        }
    finally:
        engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path)
    args = parser.parse_args()
    path = args.database or Settings.from_environment().database_path
    if not (path.parent / "ticket-prices-enabled").exists():
        return
    fcntl = importlib.import_module("fcntl")
    with path.with_suffix(".prices.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        engine = database_engine(path, readonly=False)
        try:
            now = int(time.time() * 1000)
            planned = plan(engine, now)
            jobs = claim(engine, now)
            with ThreadPoolExecutor(max_workers=3) as pool:
                futures = {pool.submit(lookup, j): j for j in jobs}
                for future in as_completed(futures):
                    finish(
                        engine,
                        futures[future],
                        future.result(),
                        int(time.time() * 1000),
                    )
            with engine.begin() as db:
                db.execute(
                    text("UPDATE ticket_price_worker SET heartbeat_ms=:now WHERE id=1"),
                    {"now": int(time.time() * 1000)},
                )
            print(
                json.dumps(
                    {
                        "event": "ticket_price_poll",
                        "planned": planned,
                        "attempted": len(jobs),
                    }
                ),
                flush=True,
            )
        finally:
            engine.dispose()


if __name__ == "__main__":
    main()
