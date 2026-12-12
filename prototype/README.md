# Live desktop prototype

Run from the repository root with the existing authorized SSH key:

```powershell
python prototype/serve_preview.py --port 8767
```

Open http://127.0.0.1:8767/ in your normal browser. The process must remain running.
It binds only to this PC's loopback interface and exposes a fixed allowlist of
read-only public API routes through existing SSH command access. No server API,
SSH forwarding, firewall or authentication settings are changed. Other API paths
and write methods are unavailable. Host/key can be specified with `--host` and `-i`.

The page immediately displays the last saved programme with its timestamp, then
connects to the VPS public API. The seven-day programme, prices, seat observations
and discovery lists refresh every five minutes while the tab is visible and
no detail panel is being read. “Odśwież dane” requests a new read immediately.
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
