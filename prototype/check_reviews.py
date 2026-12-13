"""Exercise the actual local operator routes with a disposable catalogue and week."""

import json
import os
import shutil
import threading
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

from playwright.sync_api import expect, sync_playwright

from check_browser import TODAY, sample
from reviews import Reviews
from serve_preview import PreviewHandler


def check(root):
    for name in ("review.html", "review.js", "review.css"):
        shutil.copyfile(Path(__file__).with_name(name), root / name)
    week = sample(TODAY)
    film = week["movies"][0]
    film.update(version="standard", screening_count=1)
    film["film"].update(
        tmdb_id=None, original_title="Blood Simple", identity_status="provisional"
    )
    (root / "snapshot.json").write_text(json.dumps(week), encoding="utf8")
    store = Reviews(root / "test.db")
    store.remember(
        [
            dict(
                tmdb_id=42,
                original_title="Blood Simple",
                release_year=1984,
                genres="Crime",
            )
        ]
    )

    class Handler(PreviewHandler):
        reviews = store

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(Handler, directory=str(root))
    ) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
                p = browser.new_page()
                errors = []
                p.on("pageerror", lambda e: errors.append(str(e)))
                p.on("dialog", lambda d: d.accept())
                assert p.request.get(url + "/review-data").status == 403
                assert (
                    p.request.post(
                        url + "/review-data",
                        headers={"X-Review": "1", "Origin": "https://example.invalid"},
                        data={},
                    ).status
                    == 403
                )
                p.goto(url + "/review.html")
                expect(p.locator("#title")).to_have_text("Śmiertelnie proste")
                p.get_by_role("button", name="Wybierz", exact=True).click()
                p.fill("#genres", "Kryminał")
                p.fill("#note", "<img src=x onerror=alert(1)>")
                p.click("#save")
                expect(p.locator("#status")).to_contain_text("Zapisano")
                p.reload()
                p.select_option("#filter", "changed")
                expect(p.locator("#tmdb_id")).to_have_value("42")
                expect(p.locator("#genres")).to_have_value("Kryminał")
                expect(p.locator("#history img")).to_have_count(0)

                def view():
                    return p.request.get(url + "/snapshot.json?date=" + TODAY).json()[
                        "movies"
                    ][0]["film"]

                assert view()["release_year"] == 1984 and view()["genres"] == "Kryminał"
                p.click("#undo")
                expect(p.locator("#status")).to_contain_text("Cofnięto")
                assert not view().get("tmdb_id")
                p.set_viewport_size({"width": 390, "height": 844})
                assert p.evaluate("document.body.scrollWidth") <= 390
                assert not errors, errors
                browser.close()
        finally:
            server.shutdown()


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        check(Path(directory))
    print("Operator checks passed")
