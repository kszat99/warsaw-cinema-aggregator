"""Offline browser checks. All requests are intercepted, including public API reads."""

import os
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

TODAY = "2026-12-13"
NEXT = "2026-12-14"


def sample(day):
    return {
        "as_of": TODAY + "T09:00:00Z",
        "cinemas": [{"id": "a", "name": "Kino Tęcza"}, {"id": "b", "name": "Luna"}],
        "dates": [
            {"date": d, "cinemas": [{"cinema_id": "a", "verification": "verified"}]}
            for d in ["2026-12-12", TODAY, NEXT]
        ],
        "movies": [
            {
                "id": "film",
                "title": "Śmiertelnie proste",
                "title_variants": ["Blood Simple"],
                "poster_url": "https://example.invalid/broken.jpg",
                "film": {"tmdb_id": 42, "director": "Joel Coen, Ethan Coen"},
                "screenings": [
                    {
                        "cinema_id": "a",
                        "cinema_name": "Kino Tęcza",
                        "starts_at": (TODAY if day == "all" else day) + "T19:00:00Z",
                        "booking_url": "https://example.invalid/42",
                        "booking_link_kind": "direct",
                        "ticket_price": {
                            "amount_grosz": 2500,
                            "online_fee_grosz": 200,
                            "kind": "estimated",
                        },
                        "availability": {
                            "latest_valid": {"kind": "booking_only"},
                            "booking_status": "open_observed",
                        },
                    }
                ],
            }
        ],
    }


class BrowserTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.driver = sync_playwright().start()
        cls.browser = cls.driver.chromium.launch(
            executable_path=os.getenv("CHROMIUM_PATH")
        )

    @classmethod
    def tearDownClass(cls):
        cls.browser.close()
        cls.driver.stop()

    def setUp(self):
        self.p = self.browser.new_page(timezone_id="America/New_York")
        self.p.set_default_timeout(3000)
        self.errors = []
        self.p.on("pageerror", lambda e: self.errors.append(str(e)))
        self.saved = self.rating = None
        self.live = sample
        self.requests = []
        self.p.route("**/*", self.respond)
        self.p.clock.install(time=TODAY + "T09:00:00Z")

    def respond(self, route):
        url = urlsplit(route.request.url)
        if url.hostname != "preview.test":
            return route.abort()
        if url.path in ("/", "/programme.js", "/style.css"):
            return route.fulfill(
                path=Path(__file__).parent / (url.path[1:] or "index.html")
            )
        if url.path == "/snapshot.json" and self.saved is not None:
            return route.fulfill(json=self.saved)
        if url.path == "/preview/programme":
            day = parse_qs(url.query)["date"][0]
            self.requests.append(day)
            if self.live:
                return route.fulfill(json=self.live(day))
        if url.path.endswith("/ratings") and self.rating:
            return route.fulfill(json=self.rating)
        route.fulfill(status=503, body="Unavailable")

    def start(self):
        self.p.goto("http://preview.test/")
        expect(self.p.locator("#refresh-data")).to_be_enabled()
        return self.p

    def tearDown(self):
        self.p.close()
        self.assertEqual(self.errors, [])

    def test_booking_search_and_filters(self):
        p = self.start()
        self.assertEqual(self.requests, [TODAY])
        expect(p.locator("#date-select")).to_have_value(TODAY)
        p.fill("#film-search", "blood")
        p.uncheck('input[value="a"]')
        expect(p.locator(".empty")).to_be_visible()
        p.check('input[value="a"]')
        p.fill("#film-search", "smiertelnie")
        p.locator(".showtime summary").press("Enter")
        expect(p.locator(".showtime")).to_contain_text("Kino pokazało bilety")
        expect(p.locator(".showtime")).to_contain_text("ok.")
        expect(p.locator(".showtime-info")).to_contain_text("opłaty")
        expect(p.locator(".booking")).to_have_attribute(
            "href", "https://example.invalid/42"
        )
        expect(p.locator(".poster img")).to_have_count(0)
        p.locator(".title-open").press("Enter")
        expect(p.locator("dialog")).to_contain_text("Ethan Coen")
        p.keyboard.press("Escape")
        expect(p.locator(".title-open")).to_be_focused()

    def test_refresh_and_ratings(self):
        self.rating = {"ratings": [{"source": "tmdb", "score": 8.2, "scale_max": 10}]}
        p = self.start()
        p.fill("#film-search", "blood")
        p.locator(".film-details summary").press("Enter")
        expect(p.locator(".rating-list")).to_contain_text("8,2/10")
        expect(p.locator(".scores")).to_contain_text("8,2/10")
        changed = sample(TODAY)
        changed["movies"][0]["title"] = "Updated"
        self.live = lambda day: changed
        p.evaluate("document.getElementById('refresh-data').click()")
        expect(p.locator("#refresh-data")).to_be_enabled()
        expect(p.locator(".title-open")).to_contain_text("Śmiertelnie")
        p.locator(".film-details summary").press("Enter")
        expect(p.locator(".title-open")).to_contain_text("Updated")
        expect(p.locator(".film-details summary")).to_be_focused()
        expect(p.locator("#film-search")).to_have_value("blood")
        self.live = None
        p.click("#refresh-data")
        expect(p.locator("#preview-note")).to_contain_text("Brak nowego")
        expect(p.locator(".title-open")).to_contain_text("Updated")

    def test_recovery(self):
        self.live = None
        self.saved = {"dates": "broken"}
        p = self.start()
        expect(p.locator("#count")).to_contain_text("Nie udało")
        self.live = sample
        p.click("#refresh-data")
        expect(p.locator(".title-open")).to_be_visible()
        p.select_option("#date-select", "all")
        expect(p.locator(".other-date")).to_be_visible()
        self.assertEqual(self.requests, [TODAY, TODAY, "all"])

    def test_expired_and_next_day(self):
        self.saved = sample(TODAY)
        self.saved["dates"] = self.saved["dates"][:1]
        self.live = None
        p = self.start()
        expect(p.locator("#preview-note")).to_contain_text("wygasł")
        self.saved = sample(NEXT)
        self.saved["dates"] = self.saved["dates"][2:]
        p.click("#refresh-data")
        expect(p.locator("#date-select")).to_have_value(NEXT)
        expect(p.locator("#preview-note")).to_contain_text("offline")

    def test_after_last_screening(self):
        def late(day):
            data = sample(day)
            data["dates"][2]["stored_screenings"] = 1
            if day == TODAY:
                data["movies"][0]["screenings"][0]["starts_at"] = TODAY + "T06:00:00Z"
            return data

        self.live = late
        p = self.start()
        expect(p.locator("#date-select")).to_have_value(NEXT)
        p.select_option("#date-select", TODAY)
        expect(p.locator(".empty")).to_be_visible()
        p.uncheck("#hide-started")
        expect(p.locator(".showtime")).to_contain_text("Rozpoczęty")

    def test_midnight(self):
        p = self.start()
        p.clock.set_system_time(TODAY + "T23:01:00Z")
        p.clock.fast_forward(16000)
        expect(p.locator("#date-select")).to_have_value(NEXT)
        expect(p.locator("time")).to_have_attribute("datetime", NEXT + "T19:00:00Z")

    def test_late_saved_ratings(self):
        self.p.route(
            "**/snapshot.json?*", lambda route: setattr(self, "pending", route)
        )
        p = self.start()
        saved = sample(TODAY)
        saved["ratings"] = {"42": [{"source": "tmdb", "score": 7.4, "scale_max": 10}]}
        saved["movies"][0]["title"] = "Outdated"
        self.pending.fulfill(json=saved)
        expect(p.locator(".scores")).to_contain_text("7,4/10")
        expect(p.locator(".title-open")).to_contain_text("Śmiertelnie")

    def test_older_request_cannot_replace_new_day(self):
        p = self.start()
        p.route("**/programme?date=all", lambda route: setattr(self, "pending", route))
        p.select_option("#date-select", "all")
        expect(p.locator("#count")).to_contain_text("Wczytywanie")
        p.select_option("#date-select", NEXT)
        expect(p.locator("time")).to_have_attribute("datetime", NEXT + "T19:00:00Z")
        with p.expect_response("**/programme?date=all"):
            self.pending.fulfill(json=sample("all"))
        expect(p.locator("#date-select")).to_have_value(NEXT)
        expect(p.locator("time")).to_have_attribute("datetime", NEXT + "T19:00:00Z")

    def test_keyboard_pagination_and_scroll(self):
        data = sample(TODAY)
        movie = data["movies"][0]
        data["movies"] = [dict(movie, id=i, title=f"Film {i}") for i in range(23)]
        self.live = lambda day: data
        p = self.start()
        p.locator("#more").press("Enter")
        p.locator(".title-open").last.focus()
        y = p.evaluate("window.scrollY")
        p.evaluate("document.getElementById('refresh-data').click()")
        expect(p.locator("#refresh-data")).to_be_enabled()
        expect(p.locator(".title-open")).to_have_count(23)
        expect(p.locator(".title-open").last).to_be_focused()
        self.assertEqual(p.evaluate("window.scrollY"), y)

    def test_mobile_uncertainty_and_prices(self):
        self.p.set_viewport_size({"width": 390, "height": 844})
        data = sample(TODAY)
        data["dates"][1]["cinemas"][0]["verification"] = "unconfirmed"
        movie = data["movies"][0]
        movie["title"] = "X" * 140
        row = movie["screenings"][0]
        row["availability"]["booking_status"] = "sales_unavailable"
        row["ticket_price"]["stale"] = True
        movie["screenings"].append(
            dict(row, ticket_price={"amount_grosz": 0, "online_fee_grosz": 0})
        )
        self.live = lambda day: data
        p = self.start()
        expect(p.locator("#data-note")).to_contain_text("Tęcza")
        expect(p.locator("#data-note")).to_contain_text("13")
        expect(p.locator(".ticket-price").first).to_have_text("Sprawdź cenę")
        expect(p.locator(".showtime").first).to_contain_text("Sprzedaż niedostępna")
        expect(p.locator(".showtime").last).to_contain_text("Wstęp wolny")
        self.assertLessEqual(p.evaluate("document.body.scrollWidth"), 390)


if __name__ == "__main__":
    unittest.main()
