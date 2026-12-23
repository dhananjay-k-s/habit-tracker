"""New /widget/today fields for the grid widget (plan 4.3 a, b). Today is Mon 21 Dec 2026."""
from datetime import timedelta

from lifemanager.db import MIGRATIONS, connect, migrate

W = "/api/v1/widget/today"


def test_migration_6_guesses_pictures_and_colours_and_keeps_habits(tmp_path):
    db = tmp_path / "v5.db"
    conn = connect(db)
    for i, m in enumerate(MIGRATIONS[:5]):
        conn.executescript("BEGIN;" + m + f"; PRAGMA user_version = {i + 1}; COMMIT;")
    for slug, name in (("w", "Morning Workout"), ("r", "Reading"), ("s", "Studying"), ("d", "Drink water"),
                       ("x", "Call mum")):
        conn.execute("INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at)"
                     " VALUES (?, ?, 'check', 1, 127, 0, 'x')", (slug, name))
    conn.commit()
    conn.close()
    migrate(db)
    conn = connect(db)
    got = {r[0]: (r[1], r[2]) for r in conn.execute("SELECT name, picture, color FROM habit")}
    assert got == {"Morning Workout": ("flexed_biceps", "#ff7a45"), "Reading": ("open_book", "#4da3ff"),
                   "Studying": ("graduation_cap", "#a78bfa"), "Drink water": ("droplet", "#2dd4bf"),
                   "Call mum": ("fire", "#d4af37")}
    conn.close()


def test_habit_picture_and_colour_in_the_api(client):
    h = client.post("/api/v1/habits", json={"name": "Evening walk"}).json()
    assert (h["picture"], h["color"]) == ("flexed_biceps", "#ff7a45")  # Guessed from the name.
    h = client.post("/api/v1/habits", json={"name": "Journal", "picture": "open_book", "color": "#2dd4bf"}).json()
    assert (h["picture"], h["color"]) == ("open_book", "#2dd4bf")
    h = client.patch(f"/api/v1/habits/{h['id']}", json={"picture": "trophy", "color": "#ff6b9a"}).json()
    assert (h["picture"], h["color"]) == ("trophy", "#ff6b9a")
    assert client.patch(f"/api/v1/habits/{h['id']}", json={"picture": "../x"}).status_code == 422
    assert client.patch(f"/api/v1/habits/{h['id']}", json={"color": "red"}).status_code == 422


def test_widget_keeps_old_fields_and_adds_grids(client):
    w = client.get(W).json()
    for key in ("day", "updated_at", "activities", "tasks_due", "tasks_open", "day_starts_at_hour", "reminders"):
        assert key in w
    assert w["history_start"] == "2026-09-07"  # Monday, 15 weeks before Mon 21 Dec.
    n = 24 + 31 + 30 + 21  # 7–30 Sep, Oct, Nov, 1–21 Dec
    assert n == 15 * 7 + 1 and len(w["overall"]) == n
    assert [h["name"] for h in w["habits"]] == ["Workout", "Reading", "Studying"]  # The demo habits, app order.
    assert all(len(h["history"]) == n and h["picture"] and h["color"].startswith("#") for h in w["habits"])


def test_history_values_and_overall(client, clock):
    hid = {h["slug"]: h["id"] for h in client.get("/api/v1/habits").json()}
    # Reading becomes Mon/Wed/Fri and a count habit with a target of 4.
    client.patch(f"/api/v1/habits/{hid['reading']}", json={"days": ["mon", "wed", "fri"], "kind": "count", "target": 4})
    client.put(f"/api/v1/habits/{hid['reading']}/log/2026-12-21", json={"count": 2})
    client.put(f"/api/v1/habits/{hid['workout']}/log/2026-12-21", json={"count": 1})
    client.put(f"/api/v1/habits/{hid['workout']}/log/2026-12-20", json={"count": 1})
    w = client.get(W).json()
    h = {x["slug"]: x for x in w["habits"]}
    # The demo habits were created today, so earlier days are null (not planned yet).
    assert h["workout"]["history"][-2] is None
    assert (h["workout"]["history"][-1], h["reading"]["history"][-1], h["studying"]["history"][-1]) == (1, 0.5, 0)
    assert w["overall"][-1] == 0.33  # 1 of 3 planned habits fully done.
    assert h["reading"]["count"] == 2 and h["reading"]["done"] is False and h["workout"]["done"] is True
    # Tomorrow (Tue): Reading isn't planned, so it is null; overall counts only planned habits.
    clock.now += timedelta(days=1)
    w = client.get(W).json()
    h = {x["slug"]: x for x in w["habits"]}
    assert h["reading"]["history"][-1] is None and h["reading"]["scheduled"] is False
    assert w["overall"][-1] == 0.0
    assert [a["name"] for a in w["activities"]] == ["Workout", "Studying"]  # Old field unchanged: today's planned.


def test_widget_tasks_overdue_then_today_then_undated(client):
    for title, due in (("Later", "2026-12-30"), ("Undated", None), ("Today", "2026-12-21"),
                       ("Old", "2026-12-10"), ("Older", "2026-12-01")):
        client.post("/api/v1/tasks", json={"title": title, "due_day": due})
    done = client.post("/api/v1/tasks", json={"title": "Done one", "due_day": "2026-12-01"}).json()
    client.patch(f"/api/v1/tasks/{done['id']}", json={"done": True})
    t = client.get(W).json()["tasks"]
    assert [(x["title"], x["due_day"]) for x in t] == [
        ("Older", "2026-12-01"), ("Old", "2026-12-10"), ("Today", "2026-12-21"), ("Undated", None)]
    assert client.get(W).json()["tasks_pending"] == 4  # "Later" is in the future; "Done one" is done.
