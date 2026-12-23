"""Tasks = Apple Reminders (D28): the phone's half, run in Node with a fake Reminders app.

The widget script asks the laptop for its outbox, changes Reminders to match, and sends
back what it did and every open reminder. Made-up tasks only.
"""
import re

from tests.test_widget_grid import grid_reply
from tests.test_widget_script import run

EMPTY = {"create": [], "update": [], "remove": []}
OK = {"at": "2026-12-22T10:00:00", "added": 0, "changed": 0, "deleted": 0, "kept": 0, "sent": 0}


def phone(tmp_path, outbox=EMPTY, reply=OK, reminders=(), sync_fails=False, **scenario):
    replies = {"GET /reminders/outbox": {"body": outbox},
               "POST /reminders/sync": {"throws": True} if sync_fails else {"body": reply}}
    replies.update(scenario.pop("replies", {}))
    return run(tmp_path, body=scenario.pop("body", grid_reply()), replies=replies, reminders=list(reminders), **scenario)


def posted(r):
    return [c["body"] for c in r["calls"] if c["method"] == "POST" and c["path"] == "/reminders/sync"]


def new_task(task_id, title, **extra):
    return {"task_id": task_id, "version": f"v{task_id}", "reminder_id": None, "title": title, "notes": "",
            "due_day": None, "due_time": None, "done": False, **extra}


MINE = {"identifier": "A", "title": "Call the plumber", "dueDate": "2026-12-22T09:30:00", "dueDateIncludesTime": True}


def test_a_widget_refresh_makes_new_tasks_in_reminders_and_sends_the_list(tmp_path):
    box = {**EMPTY, "create": [new_task(7, "Pay electricity bill", notes="Online", due_day="2026-12-23", due_time="18:00"),
                               new_task(8, "Buy groceries")]}
    r = phone(tmp_path, box, reminders=[MINE])
    made = {x["title"]: x for x in r["reminders"]}
    assert made["Pay electricity bill"] == {"identifier": "new-1", "title": "Pay electricity bill", "notes": "Online",
                                            "dueDate": "2026-12-23T18:00:00", "dueDateIncludesTime": True,
                                            "isCompleted": False, "list": "Reminders"}
    assert made["Buy groceries"]["dueDate"] is None
    [body] = posted(r)
    assert body["complete"] is True
    assert body["applied"]["created"] == [{"task_id": 7, "reminder_id": "new-1", "version": "v7"},
                                          {"task_id": 8, "reminder_id": "new-2", "version": "v8"}]
    sent = {x["id"]: x for x in body["reminders"]}
    assert sent["A"] == {"id": "A", "title": "Call the plumber", "notes": "", "due_day": "2026-12-22",
                         "due_time": "09:30", "done": False, "completed_at": None}
    assert sent["new-1"]["due_time"] == "18:00" and set(sent) == {"A", "new-1", "new-2"}
    assert r["files"]["/docs/life-manager-links.json"] == "{}"  # The laptop has the links.
    assert "ok_at" in r["files"]["/docs/life-manager-sync.json"]


def test_a_lost_reply_never_makes_a_second_copy(tmp_path):
    box = {**EMPTY, "create": [new_task(7, "Buy groceries")]}
    first = phone(tmp_path, box, sync_fails=True)
    assert [x["title"] for x in first["reminders"]] == ["Buy groceries"]
    links = first["files"]["/docs/life-manager-links.json"]
    assert '"7"' in links  # Kept on the phone until the laptop has it.
    # Next run: the laptop still lists the task as new, but the phone already made it.
    again = phone(tmp_path, box, reminders=[{"identifier": "new-1", "title": "Buy groceries"}],
                  files={"/docs/life-manager-links.json": links})
    assert [x["title"] for x in again["reminders"]] == ["Buy groceries"]
    assert posted(again)[0]["applied"]["created"] == [{"task_id": 7, "reminder_id": "new-1", "version": "v7"}]


def test_changes_and_deletes_made_in_the_app_reach_reminders(tmp_path):
    box = {"create": [], "update": [
        {**new_task(3, "Call the plumber today", due_day="2026-12-22"), "reminder_id": "A", "done": True},
        {**new_task(4, "Gone from Reminders"), "reminder_id": "Q"}], "remove": ["B"]}
    r = phone(tmp_path, box, reminders=[MINE, {"identifier": "B", "title": "Old"}])
    [a] = r["reminders"]
    assert (a["title"], a["isCompleted"], a["dueDate"], a["dueDateIncludesTime"]) == \
        ("Call the plumber today", True, "2026-12-22T00:00:00", False)
    applied = posted(r)[0]["applied"]
    assert applied["updated"] == [{"task_id": 3, "version": "v3"}]
    assert applied["missing"] == [4] and applied["removed"] == ["B"]
    assert posted(r)[0]["reminders"][0]["done"] is True


def test_completed_reminders_since_the_last_sync_are_sent(tmp_path):
    rems = [{"identifier": "D", "title": "Done this morning", "isCompleted": True, "completionDate": "2026-12-22T07:00:00"},
            {"identifier": "E", "title": "Done last month", "isCompleted": True, "completionDate": "2026-11-01T07:00:00"}]
    r = phone(tmp_path, reminders=rems, files={"/docs/life-manager-sync.json": '{"ok_at": "2026-12-21T20:00:00.000Z"}'})
    sent = posted(r)[0]["reminders"]
    assert [(x["id"], x["done"], x["completed_at"]) for x in sent] == [("D", True, "2026-12-22T07:00:00")]


def test_without_completed_reminders_the_laptop_deletes_nothing(tmp_path):
    r = phone(tmp_path, reminders=[MINE], completedFail=True)
    assert posted(r)[0]["complete"] is False


def test_reminders_not_allowed_is_reported_not_guessed(tmp_path):
    r = phone(tmp_path, remindersFail=True)
    assert posted(r) == [{"error": "Couldn't read Reminders: Error: Access denied"}]
    tap = phone(tmp_path, remindersFail=True, inWidget=False, query={"sync": "1"})
    assert tap["alerts"][0]["title"] == "Not synced"
    assert "Privacy & Security > Reminders" in tap["alerts"][0]["message"]


def test_the_sync_button_syncs_now_and_says_what_changed(tmp_path):
    reply = {**OK, "added": 2, "changed": 1, "sent": 3}
    r = phone(tmp_path, reply=reply, inWidget=False, query={"sync": "1"}, reminders=[MINE])
    assert [(a["title"], a["message"]) for a in r["alerts"]] == [
        ("Synced with Reminders", "From Reminders: 2 new, 1 changed. To Reminders: 3 changes.")]
    assert r["calls"][-1]["path"].startswith("/widget/today")  # Then fresh data and notifications.
    assert r["tree"] is None
    same = phone(tmp_path, inWidget=False, query={"sync": "1"})
    assert same["alerts"][0]["message"] == "Tasks and Reminders already match."
    held = phone(tmp_path, reply={**OK, "held_back": 6}, inWidget=False, query={"sync": "1"})
    assert "6 tasks are missing from Reminders, so none were deleted" in held["alerts"][0]["message"]


def test_offline_the_button_says_so_and_changes_nothing(tmp_path):
    r = phone(tmp_path, inWidget=False, query={"sync": "1"}, replies={"GET /reminders/outbox": {"throws": True}},
              reminders=[MINE])
    assert r["alerts"][0]["title"] == "Not synced" and "Couldn't reach the laptop" in r["alerts"][0]["message"]
    assert posted(r) == [] and r["reminders"][0]["title"] == "Call the plumber"


def test_a_shortcut_automation_syncs_quietly(tmp_path):
    r = phone(tmp_path, reply={**OK, "added": 1}, inWidget=False, inApp=False, reminders=[MINE])
    assert r["alerts"] == [] and r["tree"] is None
    assert r["shortcutOutput"] == "From Reminders: 1 new."
    assert len(posted(r)) == 1


def test_a_widget_refresh_reloads_the_data_when_the_sync_changed_tasks(tmp_path):
    quiet = phone(tmp_path, reminders=[MINE])
    busy = phone(tmp_path, reply={**OK, "added": 1}, reminders=[MINE])
    widget_reads = lambda r: [c for c in r["calls"] if c["path"].startswith("/widget/today")]  # noqa: E731
    assert (len(widget_reads(quiet)), len(widget_reads(busy))) == (1, 2)


def test_a_tick_from_the_widget_is_passed_on_straight_away(tmp_path):
    r = phone(tmp_path, inWidget=False, query={"task": "1"}, choices=[0],
              replies={"PATCH /tasks/1": {"body": {"id": 1, "title": "Task 1", "done": True}}})
    assert [c["path"] for c in r["calls"] if c["method"] != "GET"] == ["/tasks/1", "/reminders/sync"]


def test_round_trip_with_the_real_server(tmp_path, client):
    """The phone's requests, answered by the real API: both sides end up the same."""
    client.post("/api/v1/tasks", json={"title": "Pay electricity bill", "due_day": "2026-12-23", "due_time": "18:00"})
    box = client.get("/api/v1/reminders/outbox").json()
    r = phone(tmp_path, box, reminders=[MINE])
    [body] = posted(r)
    result = client.post("/api/v1/reminders/sync", json=body).json()
    assert (result["added"], result["sent"]) == (1, 1)
    tasks = {t["title"]: t for t in client.get("/api/v1/tasks").json()}
    assert set(tasks) == {"Pay electricity bill", "Call the plumber"}
    assert tasks["Call the plumber"]["due_time"] == "09:30"
    assert client.get("/api/v1/reminders/outbox").json() == EMPTY
    # Ticked in Reminders on the phone: done in the app after the next sync.
    ticked = [{**x, "isCompleted": True, "completionDate": "2026-12-21T10:30:00"} if x["title"] == "Call the plumber"
              else x for x in r["reminders"]]
    r2 = phone(tmp_path, client.get("/api/v1/reminders/outbox").json(), reminders=ticked,
               files={"/docs/life-manager-sync.json": '{"ok_at": "2026-12-21T09:00:00.000Z"}'})
    client.post("/api/v1/reminders/sync", json=posted(r2)[0])
    assert [t["title"] for t in client.get("/api/v1/tasks?status=done").json()] == ["Call the plumber"]


def test_every_grid_size_has_the_sync_button_and_small_keeps_its_footer_short(tmp_path):
    for family in ("small", "medium", "large", "extraLarge"):
        r = phone(tmp_path, family=family)
        assert r["texts"][-2:] == ["↻", "Open ↗"], family
    small = phone(tmp_path, family="small")
    assert re.fullmatch(r"\d{1,2}:\d{2}", small["texts"][-3])  # Just the time: "Updated 10:30" doesn't fit beside the buttons.
    offline = run(tmp_path, body=None, throws=True, cache=grid_reply(), family="small")
    assert offline["texts"][-3] == "Offline"
