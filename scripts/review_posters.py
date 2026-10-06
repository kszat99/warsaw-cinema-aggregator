"""Generate a poster gallery from raw adapter/server screenings, without fetching schedules."""

import argparse
import asyncio
import json
from pathlib import Path

from cinema_agg.config import TMDB_API_KEY
from cinema_agg.models import Screening
from cinema_agg.posters import PosterService, enrich_posters, write_review


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="JSON with screenings BEFORE legacy TMDB enrichment")
    parser.add_argument("--output", type=Path, default=Path("outputs/poster-review"))
    parser.add_argument("--overrides", type=Path, help='JSON mapping "cinema_id|exact raw title" to reviewed image URL')
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8-sig"))
    screenings = [Screening.model_validate(row) for row in data["screenings"]]
    overrides = json.loads(args.overrides.read_text(encoding="utf-8")) if args.overrides else {}
    service = PosterService(TMDB_API_KEY, args.output / "cache.json")
    rows = await enrich_posters(screenings, service, overrides)
    service.save_cache()
    write_review(rows, args.output)
    print(f"Review: {args.output / 'index.html'} ({len(rows)} film groups from {len(screenings)} screenings)")


if __name__ == "__main__":
    asyncio.run(main())
