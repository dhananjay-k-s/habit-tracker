"""The grid widget (plan 4.3 c-j), run in Node with fake Scriptable objects.
Each grid is checked cell by cell through the fake DrawContext."""
from datetime import date, datetime, timedelta

import pytest

from tests.test_widget_script import NODE, logical_today, reply, run

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js is not installed")

SERVER = "https://laptop.local:8443"  # The harness's Keychain holds this address.
INNER = 364 - 2 * 14
LOOKS = [("flexed_biceps", "#ff7a45"), ("open_book", "#4da3ff"), ("graduation_cap", "#a78bfa"),
         ("droplet", "#2dd4bf"), ("crescent_moon", "#8b9cff"), ("fire", "#d4af37")]


def span():
    today = date.fromisoformat(logical_today())
    start = today - timedelta(days=today.weekday()) - timedelta(weeks=15)
    return start, (today - start).days + 1


def grid_reply(n_habits=4, n_tasks=3, names=None, **over):
    start, n = span()
    habits = []
    for i in range(n_habits):
        pic, col = LOOKS[i % len(LOOKS)]
        history = [None if d % 7 == 6 else (1 if d % 3 else 0) for d in range(n)]
        history[-3:] = [None, 0, 1]  # Unplanned, missed, done today.
        habits.append({"id": 10 + i, "slug": f"h{i}", "name": (names or {}).get(i, f"Habit {i}"), "picture": pic,
                       "color": col, "target": 1, "count": 1, "done": i % 2 == 0, "scheduled": True,
                       "history": history})
    today = logical_today()
    two_ago = (date.fromisoformat(today) - timedelta(days=2)).isoformat()
    tasks = [{"id": 1, "title": "Pay electricity bill", "due_day": two_ago},
             {"id": 2, "title": "Submit project report", "due_day": today},
             {"id": 3, "title": "Buy groceries", "due_day": None},
             {"id": 4, "title": "Fourth", "due_day": None}][:n_tasks]
    body = reply(habits=habits, history_start=start.isoformat(),
                 overall=[None if d % 7 == 6 else round((d % 4) / 3, 2) for d in range(n)],
                 tasks=tasks, tasks_pending=n_tasks + (2 if n_tasks >= 4 else 0))
    body.update(over)
    return body


def nodes(tree, kind=None):
    out = []
    def walk(n):
        if isinstance(n, dict):
            if kind is None or n.get("type") == kind:
                out.append(n)
            for c in n.get("children", []):
                walk(c)
    walk(tree)
    return out


def urls(r):
    return [n["url"] for n in nodes(r["tree"]) if n.get("url")]


RUN = "scriptable:///run/Life%20Manager?"  # Taps run the script in the app (D26).
OPEN = f"{SERVER}/#today"  # The Open button: the only link to the web page.


SYNC = f"{RUN}sync=1"  # The ↻ button: sync with Reminders and refresh now (D28).


def foot(r):
    """The footer's text; the last two texts are the ↻ and Open buttons."""
    assert r["texts"][-2:] == ["↻", "Open ↗"]
    return r["texts"][-3]


def weeks(g, pitch):
    return round((g["w"] + max(2, round(pitch * 0.22))) / pitch)


def test_medium_grid_and_three_tasks(tmp_path):
    r = run(tmp_path, body=grid_reply(), family="medium")
    t = r["texts"]
    assert "Habits 2/4" in t and "To do 3" in t
    assert t[t.index("Pay electricity bill") + 1] == "2 days overdue"
    assert t[t.index("Submit project report") + 1] == "Today"
    assert "Buy groceries" in t and "Fourth" not in t
    assert len(r["grids"]) == 1 and weeks(r["grids"][0], 14) == 13
    assert urls(r) == [RUN + "pick=1", RUN + "pick=1", RUN + "task=1", RUN + "task=2", RUN + "task=3", SYNC, OPEN]
    assert r["grids"][0]["w"] <= 200  # Leaves room for the task column.


def test_medium_without_tasks_gives_the_grid_the_width(tmp_path):
    r = run(tmp_path, body=grid_reply(n_tasks=0), family="medium")
    assert weeks(r["grids"][0], 14) == 16 and r["grids"][0]["w"] <= INNER
    assert not any(x.startswith("To do") for x in r["texts"])
    assert foot(r).endswith("All tasks done")


@pytest.mark.parametrize("n,grids,wks,pitch", [(0, 0, None, 13), (1, 1, 16, 13), (4, 4, 13, 12), (6, 4, 13, 12)])
def test_large_with_0_1_4_and_6_habits(tmp_path, n, grids, wks, pitch):
    r = run(tmp_path, body=grid_reply(n_habits=n), family="large")
    assert len(r["grids"]) == grids
    if wks:
        assert all(weeks(g, pitch) == wks and g["w"] <= (INNER - 12) / 2 + (INNER if n < 3 else 0) for g in r["grids"])
    shown = [f"Habit {i}" for i in range(min(n, 4))]
    assert [x for x in r["texts"] if x.startswith("Habit ")] == shown  # The app's order.
    habit_links = [u for u in urls(r) if "tick=" in u]
    assert habit_links == [f"{RUN}tick=h{i}" for i in range(min(n, 4))]
    assert [u for u in urls(r) if u.startswith(SERVER)] == [OPEN]
    assert ("+2 more habits" in foot(r)) == (n == 6)
    if n == 0:
        assert "No habits yet" in r["texts"]
    assert r["texts"].count("To do 3") == 1


@pytest.mark.parametrize("family", ["extraLarge", "systemExtraLargePortrait"])
@pytest.mark.parametrize("n_habits", [0, 4, 6])
def test_extra_large_adds_the_overall_grid_and_six_tasks(tmp_path, family, n_habits):
    # The owner's iPhone showed the old list here: iOS 26 has an extra large size the
    # script didn't know. Any unknown home-screen size now gets this layout.
    body = grid_reply(n_habits=n_habits, n_tasks=4)
    body["tasks"] += [{"id": 5 + i, "title": f"Task {5 + i}", "due_day": None} for i in range(3)]
    body["tasks_pending"] = 7
    r = run(tmp_path, body=body, family=family)
    assert r["texts"][0] == f"Habits {(min(n_habits, 6) + 1) // 2}/{n_habits}"  # The overall grid comes first.
    overall, *habit_grids = r["grids"]
    assert any(c["hex"] == "#e6c65c" for c in overall["fills"]) and weeks(overall, 14) == 16 and overall["w"] <= INNER
    assert len(habit_grids) == min(n_habits, 4) and all(weeks(g, 12) == 13 for g in habit_grids)
    assert "To do 7" in r["texts"] and "Task 6" in r["texts"] and "Task 7" not in r["texts"]  # 6 of 7 shown.
    assert ("+2 more habits" in foot(r)) == (n_habits == 6)
    assert urls(r)[:2] == [RUN + "pick=1", RUN + "pick=1"] and urls(r)[-1] == OPEN


def test_large_status_marks(tmp_path):
    body = grid_reply(n_habits=4)
    body["habits"][1].update(done=False, target=8, count=6)
    body["habits"][3].update(done=False, scheduled=False)
    r = run(tmp_path, body=body, family="large")
    t = r["texts"]
    assert t[t.index("Habit 0") + 1] == "✓" and t[t.index("Habit 1") + 1] == "6/8"
    assert t[t.index("Habit 2") + 1] == "✓" and t[t.index("Habit 3") + 1] == "–"


def test_large_without_tasks_says_all_done(tmp_path):
    r = run(tmp_path, body=grid_reply(n_tasks=0), family="large")
    assert "All tasks done" in r["texts"] and not any(x.startswith("To do") for x in r["texts"])


def test_small_shows_count_and_overall_grid(tmp_path):
    r = run(tmp_path, body=grid_reply(), family="small")
    assert r["texts"][:2] == ["2/4", "habits"]
    assert len(r["grids"]) == 1 and weeks(r["grids"][0], 13) == 11 and r["grids"][0]["w"] <= 170 - 28
    assert urls(r) == [RUN + "pick=1", SYNC, OPEN]  # Tap to pick a habit; ↻ syncs; only Open opens the app.


def test_cells_follow_the_rules(tmp_path):
    r = run(tmp_path, body=grid_reply(n_habits=1, n_tasks=0), family="large")
    g = r["grids"][0]
    start, n = span()
    # Weeks in columns, Monday on top: no future cells are drawn, so the count of
    # cells is exactly the days in the 16 shown weeks up to today.
    assert len(g["fills"]) == n
    last3 = g["fills"][-3:]
    assert [(c["hex"], c["alpha"]) for c in last3] == [("#ffffff", 0.045), ("#ffffff", 0.12), ("#ff7a45", 1.0)]
    assert last3[0]["alpha"] < last3[1]["alpha"]  # Unplanned is fainter than missed.
    assert len(g["strokes"]) == 1 and (g["strokes"][0]["x"], g["strokes"][0]["y"]) == (
        pytest.approx(last3[2]["x"] + 0.75), pytest.approx(last3[2]["y"] + 0.75))  # Today has the outline.
    today_row = date.fromisoformat(logical_today()).weekday()
    assert last3[2]["y"] == today_row * 13


def test_overall_grid_is_brighter_gold_for_more_done(tmp_path):
    body = grid_reply()
    body["overall"][-2:] = [0.25, 1]
    g = run(tmp_path, body=body, family="medium")["grids"][0]
    a, b = g["fills"][-2], g["fills"][-1]
    assert a["hex"] == b["hex"] == "#e6c65c" and a["alpha"] < b["alpha"] == 1.0


def test_long_names_are_kept_to_one_line(tmp_path):
    long = "Practise the violin scales and arpeggios slowly every single evening"
    body = grid_reply(names={0: long})
    body["tasks"][0]["title"] = "Renew the passport and book the appointment at the office in town"
    for fam in ("medium", "large"):
        r = run(tmp_path, body=body, family=fam)
        texts = {n["text"]: n for n in nodes(r["tree"], "text")}
        for name in ([long] if fam == "large" else []) + [body["tasks"][0]["title"]]:
            assert texts[name]["lineLimit"] == 1 and texts[name]["minimumScaleFactor"] < 1


def test_pictures_are_saved_and_used_offline(tmp_path):
    r = run(tmp_path, body=grid_reply(), family="large")
    assert set(r["savedPictures"]) == {"flexed_biceps", "open_book", "graduation_cap", "droplet", "bookmark_tabs"}
    assert all(u.startswith(f"{SERVER}/static/pictures/") for u in r["requests"][1:] if "/reminders/" not in u)
    # Offline later: the saved pictures are used and nothing is downloaded.
    r2 = run(tmp_path, throws=True, cache=grid_reply(), family="large", cachedPictures=r["savedPictures"])
    imgs = [n["image"] for n in nodes(r2["tree"], "image") if "picture" in n["image"]]
    assert {i["picture"] for i in imgs} >= {"flexed_biceps", "open_book"}
    assert r2["requests"] == [r2["url"]]
    assert foot(r2).startswith("Offline · last data")
    assert len(r2["grids"]) == 4


def test_offline_without_saved_pictures_still_draws(tmp_path):
    r = run(tmp_path, throws=True, cache=grid_reply(), family="medium")
    assert len(r["grids"]) == 1 and r["requests"] == [r["url"]]
    assert foot(r).startswith("Offline")


def test_wrong_token_keeps_the_grid_and_says_so(tmp_path):
    r = run(tmp_path, status=401, body={"detail": "Invalid token"}, cache=grid_reply(), family="medium")
    assert len(r["grids"]) == 1 and foot(r).startswith("Check the token")


def test_older_server_and_lock_screen_use_the_list(tmp_path):
    r = run(tmp_path, body=reply(), family="large")  # No grid fields.
    assert r["texts"][0] == "Today" and r["grids"] == []
    r = run(tmp_path, body=grid_reply(), family="accessoryRectangular")
    assert r["texts"][0] == "Today" and r["grids"] == []


def test_reminders_and_refresh_still_work_with_the_grid(tmp_path):
    r = run(tmp_path, body=grid_reply(), family="medium")
    assert [n["identifier"] for n in r["pending"]] == ["lm-1-x"] and r["refreshMinutes"] == 15
    assert foot(r).startswith("Updated ")
