"""Generate a poster gallery from raw adapter/server screenings, without fetching schedules."""

import argparse
import asyncio
import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from cinema_agg.config import TMDB_API_KEY
from cinema_agg.models import Screening
from cinema_agg.posters import PosterService, enrich_posters, write_review


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON with screenings BEFORE legacy TMDB enrichment")
    parser.add_argument("--output", type=Path, default=Path("outputs/poster-review"))
    parser.add_argument("--overrides", type=Path, help='JSON mapping "cinema_id|exact raw title" to reviewed image URL')
    parser.add_argument("--today-upcoming", action="store_true", help="Only future starts today in Europe/Warsaw")
    parser.add_argument("--film-details", action="store_true", help="Enrich from provider movie pages, other cinemas, then TMDB")
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    screenings = [Screening.model_validate(row) for row in data["screenings"]]
    scope_note = None
    if args.today_upcoming:
        now = datetime.now(ZoneInfo("Europe/Warsaw"))
        for s in screenings:
            if s.starts_at.tzinfo is None:
                s.starts_at = s.starts_at.replace(tzinfo=ZoneInfo("Europe/Warsaw"))
        screenings = [s for s in screenings if
                      s.starts_at.astimezone(ZoneInfo("Europe/Warsaw")).date() == now.date()
                      and s.starts_at > now]
        scope_note = "Upcoming screenings today only; generated " + now.strftime("%Y-%m-%d %H:%M:%S %Z")
    overrides = json.loads(args.overrides.read_text(encoding="utf-8")) if args.overrides else {}
    service = PosterService(TMDB_API_KEY, args.output / "cache.json")
    metadata = {}
    if args.film_details:
        from cinema_agg.provider_enrichment import ProviderFilmService
        details = ProviderFilmService(args.output / "film-details-cache.json")
        metadata = await details.enrich(screenings)
        print(f"Film details: {len(metadata)} cinema/title identities; {len(details.errors)} fetch/identity warnings")
        (args.output / "film-detail-warnings.json").write_text(json.dumps(details.errors, ensure_ascii=False, indent=2), encoding="utf-8")
    rows = await enrich_posters(screenings, service, overrides, metadata)
    if args.film_details:
        from cinema_agg.tmdb_films import TMDBFilmService
        fallback = TMDBFilmService(args.output / "tmdb-film-details-cache.json")
        await fallback.enrich(rows, service)
        print(f"Enriched film groups: {sum(bool(r.get('film_metadata')) for r in rows)}/{len(rows)}; TMDB warnings: {len(fallback.errors)}")
        (args.output / "film-detail-warnings.json").write_text(json.dumps(details.errors + fallback.errors, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.film_details:
        details.store.save([m for r in rows for m in r.get("metadata_sources", [])], rows)
    service.save_cache()
    write_review(rows, args.output, scope_note)
    print(f"Review: {args.output / 'index.html'} ({len(rows)} film groups from {len(screenings)} screenings)")


if __name__ == "__main__":
    asyncio.run(main())
