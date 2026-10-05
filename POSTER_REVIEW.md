# Poster selection and visual review

Cinema adapter images now take priority over TMDB in the development-branch
builder. Images stay associated with their own cinema/screening; matching titles
alone do not justify copying another cinema's poster.

TMDB fallback requires a unique exact title match and a production year supplied
in the raw title. Ambiguous or yearless matches get a placeholder. We never assume
the screening year is the production year. Runtime/director matching and stable
provider film identities remain future work. Cinema images still need visual
review: an adapter can select an unrelated page image.

Version 2 cache decisions expire after seven days. Old title-only cache entries
are ignored; lookup errors are not cached. Provider images are refreshed with
the screening data. No image binaries are downloaded.

## Review without changing the website

From the repository, using raw adapter/server data BEFORE old TMDB enrichment:

```powershell
uv run python scripts/review_posters.py outputs/poster-review/source-screenings.json
```

Open `outputs/poster-review/index.html` in your browser. Each cinema/title/image
has a card with source, decision reason and booking link. `posters.json` records
Use the “Only entries without a confident poster” checkbox to isolate missing
images; it combines with the title/cinema search.
individual screenings. External images require internet and may be blocked by
the source host. The generated files are local and ignored by Git.

Optional reviewed corrections:

```powershell
uv run python scripts/review_posters.py outputs/poster-review/source-screenings.json --overrides corrections.json
```

Correction file format:

```json
{"wisla|Exact raw title from cinema": "https://example.org/poster.jpg"}
```

Corrections affect that review run only in this initial version. Persistent
database enrichment and administration UI are not yet implemented.

The builder also writes a review on each build. The independent review command
uses its own cache and does not change the website's cached posters, database,
screening times or seat jobs. The current live site/maintenance checkout and VPS
services are unchanged. The VPS collector already stores cinema poster URLs;
no background poster worker has been installed yet.
