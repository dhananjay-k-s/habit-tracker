"""Habit reminders (plan 3.2, D21): the time is stored per habit, and /widget/today
lists the reminders the phone should schedule."""
from datetime import datetime

from lifemanager.db import MIGRATIONS, connect, migrate


def reminders(client):
    return client.get("/api/v1/widget/today").json()["reminders"]


def test_set_change_and_clear_a_reminder(client):
    h = client.post("/api/v1/habits", json={"name": "Meditate", "remind_at": "07:30"}).json()
    assert h["remind_at"] == "07:30"
    assert client.patch(f"/api/v1/habits/{h['id']}", json={"remind_at": "21:05"}).json()["remind_at"] == "21:05"
    # Other changes leave the reminder alone; null turns it off.
    assert client.patch(f"/api/v1/habits/{h['id']}", json={"name": "Breathe"}).json()["remind_at"] == "21:05"
    assert client.patch(f"/api/v1/habits/{h['id']}", json={"remind_at": None}).json()["remind_at"] is None
    assert client.get("/api/v1/habits").json()[0]["remind_at"] is None  # Seeded habits have none.


def test_bad_times_are_refused(client):
    for bad in ["24:00", "7:30", "07:60", "noon", "07:30:00"]:
        assert client.post("/api/v1/habits", json={"name": "X", "remind_at": bad}).status_code == 422, bad


def test_upcoming_today_and_tomorrow_skipping_done_and_past(client, clock):
    # Clock: Monday 2026-12-21 10:00.
    ids = {h["slug"]: h["id"] for h in client.get("/api/v1/habits").json()}
    client.patch(f"/api/v1/habits/{ids['workout']}", json={"remind_at": "18:00"})
    client.patch(f"/api/v1/habits/{ids['reading']}", json={"remind_at": "09:00"})   # Already past today.
    client.patch(f"/api/v1/habits/{ids['studying']}", json={"remind_at": "20:00"})
    r = reminders(client)
    assert [(x["slug"], x["at"]) for x in r] == [
        ("workout", "2026-12-21T18:00"), ("studying", "2026-12-21T20:00"),
        ("reading", "2026-12-22T09:00"), ("workout", "2026-12-22T18:00"), ("studying", "2026-12-22T20:00"),
    ]
    assert r[0]["id"] == f"lm-{ids['workout']}-2026-12-21" and r[0]["title"] == "Workout"

    client.post("/api/v1/log/workout")  # Done today: today's reminder goes, tomorrow's stays.
    assert [(x["slug"], x["day"]) for x in reminders(client)][:2] == [("studying", "2026-12-21"), ("reading", "2026-12-22")]

    clock.now = datetime(2026, 12, 21, 20, 30)  # Past every time today.
    assert all(x["day"] == "2026-12-22" for x in reminders(client))


def test_only_scheduled_days_and_not_archived(client):
    h = client.post("/api/v1/habits", json={"name": "Long run", "days": ["sat"], "remind_at": "08:00"}).json()
    assert not [x for x in reminders(client) if x["habit_id"] == h["id"]]  # Mon/Tue aren't Saturdays.
    w = client.post("/api/v1/habits", json={"name": "Stretch", "remind_at": "22:00"}).json()
    assert [x for x in reminders(client) if x["habit_id"] == w["id"]]
    client.patch(f"/api/v1/habits/{w['id']}", json={"archived": True})
    assert not [x for x in reminders(client) if x["habit_id"] == w["id"]]


def test_times_before_the_day_start_belong_to_the_evening(client):
    # With the 4 AM day start, a 01:00 reminder for Monday fires early Tuesday morning.
    h = client.post("/api/v1/habits", json={"name": "Journal", "remind_at": "01:00"}).json()
    mine = [x for x in reminders(client) if x["habit_id"] == h["id"]]
    assert [(x["day"], x["at"]) for x in mine] == [("2026-12-21", "2026-12-22T01:00"), ("2026-12-22", "2026-12-23T01:00")]


def test_existing_database_upgrades_and_keeps_data(tmp_path):
    db = tmp_path / "old.db"
    conn = connect(db)
    conn.executescript("BEGIN;" + MIGRATIONS[0] + "; PRAGMA user_version = 1; COMMIT;")
    conn.execute("INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at)"
                 " VALUES ('walk', 'Walk', 'check', 1, 127, 0, 'x')")
    conn.commit(); conn.close()
    migrate(db)
    conn = connect(db)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    row = conn.execute("SELECT name, remind_at FROM habit").fetchone()
    assert (row["name"], row["remind_at"]) == ("Walk", None)
    conn.close()
