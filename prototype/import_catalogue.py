"""Import public TMDB facts already held in the VPS catalogue. No provider calls."""

import argparse
import json
import subprocess
from pathlib import Path

from reviews import Reviews

READ = """
import json,sqlite3
db=sqlite3.connect('file:/var/lib/cinema-pilot/cinema.sqlite3?mode=ro', uri=True, timeout=1)
rows=db.execute("SELECT source_url,payload FROM film_sources WHERE source_url LIKE 'https://www.themoviedb.org/movie/%'").fetchall()
db.close()
out=[]
for url,payload in rows:
    record=json.loads(payload)
    if url != 'https://www.themoviedb.org/movie/'+str(record.get('tmdb_id')):continue
    out.append({k:record.get(k) for k in ('tmdb_id','display_title','original_title','release_year','director','cast','genres')})
print(json.dumps(out))
"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("-i", "--identity", type=Path, required=True)
    args = parser.parse_args()
    response = subprocess.run(
        [
            "ssh",
            "-i",
            str(args.identity),
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "BatchMode=yes",
            "-o",
            "ConnectTimeout=8",
            args.host,
            "/opt/cinema-pilot/.venv/bin/python -",
        ],
        input=READ.encode(),
        stdout=subprocess.PIPE,
        timeout=30,
        check=True,
    )
    records = json.loads(response.stdout)
    Reviews(
        Path(__file__).resolve().parents[1] / "outputs/operations-review/films.sqlite3"
    ).remember(records)
    print(f"Imported {len(records)} stored film records")
