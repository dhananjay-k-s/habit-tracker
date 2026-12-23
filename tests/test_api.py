from datetime import datetime, timedelta

from fastapi.testclient import TestClient

from lifemanager.config import Settings
from lifemanager.main import create_app

# ---- Security --------------------------------------------------------------


def test_health_needs_no_token(settings, clock):
    c = TestClient(create_app(settings, clock=clock))
    assert c.get("/api/v1/health").json() == {"status": "ok"}


def test_data_routes_need_token(settings, clock):
    c = TestClient(create_app(settings, clock=clock))
    assert c.get("/api/v1/today").status_code == 401
    assert c.post("/api/v1/log/workout").status_code == 401
    assert c.get("/api/v1/today", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/api/v1/today", headers={"Authorization": "test-token"}).status_code == 401


def test_no_token_configured_refuses(tmp_path, clock):
    s = Settings(token="", db_path=tmp_path / "x.db", backup_dir=tmp_path / "b")
    c = TestClient(create_app(s, clock=clock), headers={"Authorization": "Bearer "})
    assert c.get("/api/v1/today").status_code == 503


def test_security_headers_and_no_docs(client):
    r = client.get("/api/v1/health")
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert client.get("/docs").status_code == 404
    assert client.get("/openapi.json").status_code == 404


def test_web_page_served_with_versioned_assets(client):
    import re
    r = client.get("/")
    assert r.status_code == 200 and "<title>" in r.text
    assert r.headers["cache-control"] == "no-cache"
    assert re.search(r'src="/static/app\.js\?v=[0-9a-f]{12}"', r.text)
    assert re.search(r'href="/static/style\.css\?v=[0-9a-f]{12}"', r.text)
    js = client.get("/static/app.js")
    assert js.status_code == 200 and js.headers["cache-control"] == "no-cache"


# ---- Early-test compatibility (D6) ----------------------------------------


def test_spike_shortcut_and_widget_still_work(client):
    r = client.post("/api/v1/log/workout")
    assert r.status_code == 200
    assert r.json()["done"] is True and r.json()["day"] == "2026-12-21"
    w = client.get("/api/v1/widget/today").json()
    assert w["day"] == "2026-12-21" and "updated_at" in w
    names = {a["name"]: a["done"] for a in w["activities"]}
    assert names == {"Workout": True, "Reading": False, "Studying": False}


def test_unknown_habit_404(client):
    assert client.post("/api/v1/log/swimming").status_code == 404


def test_late_night_log_counts_for_previous_day(client, clock):
    clock.now = datetime(2026, 12, 22, 1, 30)
    assert client.post("/api/v1/log/reading").json()["day"] == "2026-12-21"


# ---- Habits ----------------------------------------------------------------


def test_create_habit_makes_unique_slug(client):
    a = client.post("/api/v1/habits", json={"name": "Drink water", "kind": "count", "target": 8})
    assert a.status_code == 201
    assert a.json()["slug"] == "drink-water" and a.json()["target"] == 8
    b = client.post("/api/v1/habits", json={"name": "Drink  Water!"})
    assert b.json()["slug"] == "drink-water-2"
    assert b.json()["target"] == 1 and b.json()["kind"] == "check"


def test_validation(client):
    assert client.post("/api/v1/habits", json={"name": "  "}).status_code == 422
    assert client.post("/api/v1/habits", json={"name": "x", "days": []}).status_code == 422
    assert client.post("/api/v1/habits", json={"name": "x", "days": ["funday"]}).status_code == 422


def test_rename_keeps_slug_and_archive_hides(client):
    hid = client.get("/api/v1/habits").json()[0]["id"]
    r = client.patch(f"/api/v1/habits/{hid}", json={"name": "Gym"})
    assert r.json()["name"] == "Gym" and r.json()["slug"] == "workout"
    client.patch(f"/api/v1/habits/{hid}", json={"archived": True})
    assert hid not in [h["id"] for h in client.get("/api/v1/habits").json()]
    assert hid in [h["id"] for h in client.get("/api/v1/habits?include_archived=true").json()]
    assert client.post("/api/v1/log/workout").status_code == 404
    client.patch(f"/api/v1/habits/{hid}", json={"archived": False})
    assert client.post("/api/v1/log/workout").status_code == 200


def test_count_habit_progress_and_undo(client):
    client.post("/api/v1/habits", json={"name": "Water", "kind": "count", "target": 3})
    for expected in (1, 2, 3):
        r = client.post("/api/v1/log/water").json()
        assert r["count"] == expected
    assert r["done"] is True
    r = client.delete("/api/v1/log/water").json()
    assert r["count"] == 2 and r["done"] is False
    client.delete("/api/v1/log/water")
    client.delete("/api/v1/log/water")
    assert client.delete("/api/v1/log/water").json()["count"] == 0


def test_check_habit_caps_at_one(client):
    client.post("/api/v1/log/workout")
    assert client.post("/api/v1/log/workout").json()["count"] == 1


def test_backdate_and_no_future(client):
    assert client.post("/api/v1/log/workout?day=2026-12-20").json()["day"] == "2026-12-20"
    assert client.post("/api/v1/log/workout?day=2026-12-22").status_code == 422


def test_set_exact_count(client):
    hid = client.get("/api/v1/habits").json()[0]["id"]
    r = client.put(f"/api/v1/habits/{hid}/log/2026-12-19", json={"count": 1})
    assert r.json()["done"] is True


def test_schedule_and_streaks_in_today(client, clock):
    client.post("/api/v1/habits", json={"name": "Run", "days": ["mon", "wed", "fri"]})
    for day in ("2026-12-14", "2026-12-16", "2026-12-18"):
        client.post(f"/api/v1/log/run?day={day}")
    today = client.get("/api/v1/today").json()
    run = next(h for h in today["habits"] if h["slug"] == "run")
    assert run["streak"] == 3 and run["done"] is False and run["scheduled"] is True
    clock.now += timedelta(days=1)  # Tuesday: not scheduled.
    today = client.get("/api/v1/today").json()
    assert "run" not in [h["slug"] for h in today["habits"]]
    assert "run" in [h["slug"] for h in today["not_scheduled"]]
    widget = client.get("/api/v1/widget/today").json()
    assert "run" not in [a["slug"] for a in widget["activities"]]


def test_history(client):
    hid = client.get("/api/v1/habits").json()[0]["id"]
    client.post("/api/v1/log/workout?day=2026-12-20")
    client.post("/api/v1/log/workout")
    h = client.get(f"/api/v1/habits/{hid}/history?days=7").json()
    assert len(h["days"]) == 7 and h["days"][-1]["day"] == "2026-12-21"
    assert [x["done"] for x in h["days"][-2:]] == [True, True]
    assert h["streak"] == 2 and h["best_streak"] == 2
    week = client.get("/api/v1/today").json()["habits"][0]["week"]
    assert [x["day"] for x in week][-1] == "2026-12-21" and len(week) == 7
    assert [x["done"] for x in week][-2:] == [True, True]


# ---- Tasks -----------------------------------------------------------------


def test_task_lifecycle(client):
    r = client.post("/api/v1/tasks", json={"title": "Pay rent", "due_day": "2026-12-21"})
    assert r.status_code == 201
    tid = r.json()["id"]
    assert client.patch(f"/api/v1/tasks/{tid}", json={"done": True}).json()["done"] is True
    assert client.get("/api/v1/tasks").json() == []
    assert len(client.get("/api/v1/tasks?status=done").json()) == 1
    r = client.patch(f"/api/v1/tasks/{tid}", json={"done": False, "due_day": None})
    assert r.json()["done"] is False and r.json()["due_day"] is None
    assert client.delete(f"/api/v1/tasks/{tid}").status_code == 204
    assert client.delete(f"/api/v1/tasks/{tid}").status_code == 404


def test_today_task_buckets_and_widget_count(client):
    client.post("/api/v1/tasks", json={"title": "Late", "due_day": "2026-12-19"})
    client.post("/api/v1/tasks", json={"title": "Now", "due_day": "2026-12-21"})
    client.post("/api/v1/tasks", json={"title": "Later", "due_day": "2026-12-30"})
    client.post("/api/v1/tasks", json={"title": "Someday"})
    t = client.get("/api/v1/today").json()["tasks"]
    assert [x["title"] for x in t["overdue"]] == ["Late"]
    assert [x["title"] for x in t["today"]] == ["Now"]
    assert [x["title"] for x in t["undated"]] == ["Someday"]
    w = client.get("/api/v1/widget/today").json()
    assert w["tasks_due"] == 2
    assert w["tasks_open"] == 4  # Late, Now, Later and the undated Someday.
    assert w["day_starts_at_hour"] == 4


def test_widget_counts_undated_tasks_as_open(client):
    client.post("/api/v1/tasks", json={"title": "Someday"})
    w = client.get("/api/v1/widget/today?from=home").json()  # ?from= is only a log label.
    assert w["tasks_due"] == 0 and w["tasks_open"] == 1


# ---- Backups and migrations ------------------------------------------------


def test_backup_made_once_and_restart_keeps_data(settings, clock):
    c = TestClient(create_app(settings, clock=clock), headers={"Authorization": "Bearer test-token"})
    c.post("/api/v1/log/workout")
    create_app(settings, clock=clock)  # Restart: migrations must not re-run or re-seed.
    c2 = TestClient(create_app(settings, clock=clock), headers={"Authorization": "Bearer test-token"})
    assert len(c2.get("/api/v1/habits").json()) == 3
    assert c2.get("/api/v1/widget/today").json()["activities"][0]["done"] is True
    assert len(list(settings.backup_dir.glob("life-*.db"))) == 1


def test_backup_retention(tmp_path):
    from datetime import date

    from lifemanager.backup import backup_now
    from lifemanager.db import migrate

    db = tmp_path / "life.db"
    migrate(db)
    for i in range(5):
        backup_now(db, tmp_path / "b", keep=3, today=date(2026, 12, 1 + i))
    names = sorted(p.name for p in (tmp_path / "b").glob("*.db"))
    assert names == ["life-2026-12-03.db", "life-2026-12-04.db", "life-2026-12-05.db"]
