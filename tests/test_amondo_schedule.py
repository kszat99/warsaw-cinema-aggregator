from datetime import date

from cinema_agg.server.amondo_schedule import parse_screenings


def test_trailing_slash_bookings_and_sold_out_without_booking_button():
    html = '''<div class="fw-tabs"><ul><li>Śr, 07.10.</li><li>Sob, 07.11.</li></ul>
    <div><section><h3>Kura</h3><a href="https://biletomat.pl/embeddables/repertoire/?organizerId=1772&amp;showId=33730">KUP BILET</a><div class="time-wrap"><span class="time">Sala I, 17:30</span></div></section>
    <section><h3>Sold out film</h3><strong>BILETY NA POKAZ ZOSTAŁY WYPRZEDANE</strong><div class="time-wrap"><span class="time">Sala I + II, 19:30</span></div></section></div>
    <div><section><h3>Other month</h3><a href="https://biletomat.pl/embeddables/repertoire?organizerId=1772&amp;showId=123">KUP BILET</a><div class="time-wrap"><span class="time">17:30</span></div></section></div></div>'''
    rows = parse_screenings(html, date(2026, 10, 7))
    assert [r.title_raw for r in rows] == ["Kura", "Sold out film"]
    assert rows[0].booking_url.endswith("showId=33730")
    assert rows[1].booking_url is None
    assert rows[1].tags == ["provider_sold_out"]
    assert rows[1].starts_at.isoformat() == "2026-10-07T19:30:00+02:00"
    assert len(parse_screenings(html, date(2026, 11, 7))) == 1
