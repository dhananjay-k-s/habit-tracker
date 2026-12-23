"""Data for the habit cards on the web page (plan 4.4a). Today is Mon 21 Dec 2026."""
from datetime import date

T = "/api/v1/today"


def test_today_sends_26_weeks_of_history_for_every_habit(client):
    client.post("/api/v1/log/workout")
    client.post("/api/v1/log/reading?day=2026-12-20")
    d = client.get(T).json()
    start = date.fromisoformat(d["history_start"])
    assert start.weekday() == 0 and start.isoformat() == "2026-06-29"  # The Monday 25 weeks before this one.
    n = (date(2026, 12, 21) - start).days + 1
    for h in d["habits"] + d["not_scheduled"]:
        assert len(h["history"]) == n
        assert set(h["history"][:-2]) == {None}  # Before the habit existed.
    by = {h["slug"]: h for h in d["habits"]}
    assert by["workout"]["history"][-1] == 1 and by["reading"]["history"][-1] == 0
    # The day before a habit existed stays empty even with a log on it (the card's grid shows "not planned").
    assert by["reading"]["history"][-2] is None


def test_the_widget_and_the_cards_agree(client):
    client.post("/api/v1/log/workout")
    cards = {h["slug"]: h["history"] for h in client.get(T).json()["habits"]}
    widget = {h["slug"]: h["history"] for h in client.get("/api/v1/widget/today").json()["habits"]}
    for slug, values in widget.items():
        assert cards[slug][-len(values):] == values


def test_starter_habits_get_a_picture_and_colour_from_their_names(client):
    looks = {h["slug"]: (h["picture"], h["color"]) for h in client.get("/api/v1/habits").json()}
    assert looks == {"workout": ("flexed_biceps", "#ff7a45"), "reading": ("open_book", "#4da3ff"),
                     "studying": ("graduation_cap", "#a78bfa")}
