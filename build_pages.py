"""Build the Pages artifact from two validated, public-only snapshots."""
import gzip
import json
import shutil
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

ZONE = ZoneInfo("Europe/Warsaw")


def local(value):
    return datetime.fromisoformat(value).astimezone(ZONE).replace(tzinfo=None).isoformat()


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")), encoding="utf-8")


def build(source, out):
    programme, availability = [
        json.loads(gzip.decompress((source / name).read_bytes()))
        for name in ("programme.gz", "availability.gz")
    ]
    if not programme.get("revision") or programme["revision"] != availability["revision"]:
        raise ValueError("Mixed feed revisions")
    now = datetime.now(timezone.utc)
    for feed, age in [(programme, 12), (availability, 2)]:
        if not -timedelta(minutes=5) <= now - datetime.fromisoformat(feed["as_of"]) <= timedelta(hours=age):
            raise ValueError("Feed timestamp outside release window")
    dates = [d["date"] for d in programme["dates"]]
    cinemas = {c["id"]: c["name"] for c in programme["cinemas"]}
    if len(set(dates)) != 14 or len(cinemas) < 20 or now.astimezone(ZONE).date().isoformat() not in dates:
        raise ValueError("Incomplete programme")
    seen, rows = set(), []
    # Keep prior Apps Script deduplication keys for already published bookings.
    old = json.loads(Path("dist/showtimes.json").read_bytes())["screenings"]
    prior = {(s["cinema_id"], s["starts_at"], s["booking_url"]): s for s in old if s.get("booking_url")}
    for movie in programme["movies"]:
        for s in movie["screenings"]:
            if s["id"] in seen or not movie["title"]:
                raise ValueError("Invalid movie or duplicate screening")
            seen.add(s["id"])
            status = availability["screenings"].get(s["id"], s)["schedule_status"]
            if status == "removed" or datetime.fromisoformat(s["starts_at"]) <= now:
                continue
            start = local(s["starts_at"])
            cid = s["cinema_id"]
            row = dict(cinema_id=cid, cinema_name=cinemas[cid], starts_at=start,
                       title_raw=movie["title"], title_norm=movie["title"].lower(),
                       booking_url=s.get("booking_url"), tags=s.get("tags") or [],
                       language=s.get("language"), duration_min=s.get("duration_min"),
                       poster_url=movie.get("poster_url"), scraped_at=local(programme["as_of"]))
            previous = prior.get((cid, start, row["booking_url"]))
            if previous:
                for key in ("title_raw", "title_norm", "tags", "cinema_name"):
                    row[key] = previous[key]
            rows.append(row)
    if not rows or len(seen) < 100 or not set(availability["screenings"]).issubset(seen):
        raise ValueError("Incomplete or inconsistent screenings")
    availability["snapshot"] = True
    write(out / "v1/programme.json", programme)
    write(out / "v1/availability.json", availability)
    write(out / "dist/showtimes.json", dict(generated_at=local(programme["as_of"]), screenings=rows))
    for name in ("index.html", "main.js", "style.css"):
        shutil.copyfile(Path("repertuar") / name, out / name)
    print(len(dates), "days,", len(cinemas), "cinemas,", len(seen), "screenings,", len(rows), "future")


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
