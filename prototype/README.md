# Live desktop prototype

Run from the repository root with the project environment active (including Warsaw timezone data) and the existing authorized SSH key.

```powershell
python prototype/serve_preview.py --port 8767
```

Open http://127.0.0.1:8767/ in your normal browser. The process must remain running.
It binds only to this PC's loopback interface and exposes a fixed allowlist of
read-only public API routes through existing SSH command access. No server API,
SSH forwarding, firewall or authentication settings are changed. Other API paths
and write methods are unavailable. Host/key can be specified with `--host` and `-i`.

The browser requests today's Warsaw listings from the saved copy and live API in
parallel. The bridge slices the saved week by date and reads the selected day
from the API in one SSH session, pinning pagination to a snapshot and grouping
revision. Both responses use gzip. The live day is private-cacheable for 60 seconds.
All dates and film-wide searches load the week on demand. The current view and
discovery lists refresh independently every five minutes while the tab is visible
and no detail panel is being read. “Odśwież dane” requests a new read immediately.
Date, title and cinema filters are retained. Film details read stored ratings
on opening (five-minute per-film browser cache). Reading does not trigger cinema
or ratings scraping. Provider observation/check timestamps remain visible.

If the live connection fails, the page keeps the last data and labels the failed
refresh/offline state. It never labels a failed request as a fresh successful read.
A new initial read arriving during an open detail panel waits until it closes.

## Saved preview / offline fallback

Refresh the Git-ignored fallback file when needed:

```powershell
python prototype/refresh_snapshot.py ubuntu@51.68.136.108 -i "$env:USERPROFILE/.ssh/cinema_codex_deploy_ed25519" --days 7
```

This exports one pinned programme/grouping revision, all stored ratings for weekly
film identities and discovery entries, metadata, descriptions, prices and seat
observations. Discovery-only releases without stored ratings remain unrated.

The preview includes popular/new shelves, upcoming release dates, metadata and
Polish Filmweb descriptions, posters, rating badges/vote counts, Letterboxd embeds,
Filmweb distributions, separate ticket/online fees, availability and booking links.
Unknown or expired prices show “Sprawdź cenę”. The email button retains the existing
Google Form; no booking or notification submission is made by viewing this page.
This remains a local design prototype, not a public-site deployment.

## Browser checks

Run the optional suite separately from backend CI. Install Chromium once if needed.
Set CHROMIUM_PATH to use an existing compatible executable instead.

```powershell
uv run --no-project --with playwright playwright install chromium
uv run --no-project --with playwright python prototype/check_browser.py -v
```

All browser traffic is intercepted. The fixtures need no SSH key or saved week.
See the [Phase C measurements and remaining checks](../docs/preview-review-2026-12-13.md).

## Manual film review

Use the project environment and a [saved week](#saved-preview--offline-fallback). To populate the local catalogue from already stored public film facts, run the first command with authorized SSH access. The second command starts the panel and preview together.

```powershell
.venv/Scripts/python -B prototype/import_catalogue.py ubuntu@51.68.136.108 -i "$HOME/.ssh/cinema_codex_deploy_ed25519"
.venv/Scripts/python -B prototype/serve_preview.py --reviews --port 8768
```

Open [the review queue](http://127.0.0.1:8768/review.html) and [the matching preview](http://127.0.0.1:8768/). Use the exact loopback address. Without `--reviews` the review data and write endpoint are disabled. The panel is for a trusted single-user workstation. Local processes can access it. It has no user accounts or public deployment mode. Do not proxy or forward the port.

1. Choose a venue or search for a title, director or TMDB ID. The queue prioritizes the most screenings. Coverage counts film and short-film groups separately from other events. The venue filter changes the counts and queue, while edits apply to the whole selected group.
2. Compare the source links, year and credits. Exact title suggestions come from the local catalogue and require human confirmation. The TMDB search link opens an external site only on click. Entering a number outside the catalogue stores an operator assertion without verifying it online. Reject the old ID before replacing it.
3. Edit individual fields or select an event type. To combine duplicates, choose a verified destination with the same TMDB ID and language version, then check edition and event context. Merging uses the destination description and preserves each screening. When the destination is absent from a selected day, the source remains visible.
4. Save, refresh the programme on the same port, and check the result. The history filter includes prior changes even after undo. Undo restores the previous decision by recording another entry. A stale browser revision is rejected. Refresh the panel before retrying.
5. Regenerate the saved week and refresh the catalogue when needed. Decisions persist in the Git-ignored `outputs/operations-review/films.sqlite3`. Back up that file with the server stopped. Scope includes group ID, edition, title, source film ID, original TMDB ID, original title, director and production year. A changed scope requires fresh review. The live preview applies decisions only to matching groups. It never writes to the remote database, workers, alerts or public site. Review notes stay out of programme responses.

The one-off importer uses a read-only database connection over SSH and selects stored TMDB source records. It makes no requests to external metadata or scoring services. Catalogue facts fill gaps only after an ID is known. A production rollout of the API will also expose the two years and normalized fields directly.

Run the additional browser integration check with `uv run --locked --with playwright python prototype/check_reviews.py`. It starts a disposable loopback server and exercises saving, reloading, rejecting cross-origin writes, previewing and undoing a correction.
