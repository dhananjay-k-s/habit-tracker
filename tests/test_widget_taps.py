"""Tapping the grid widget (D26): the real script runs in Node with fake Scriptable objects.

A tap opens Scriptable with ?tick=<slug>, ?task=<id> or ?pick=1. The script does the
action against the API, shows what changed with an Undo button, and refreshes the saved
data and reminders. Only the Open button opens the web page.
"""
import pytest

from tests.test_widget_grid import grid_reply
from tests.test_widget_script import run


def tap(tmp_path, query, replies=None, choices=None, **scenario):
    return run(tmp_path, body=scenario.pop("body", grid_reply()), inWidget=False, query=query,
               replies=replies or {}, choices=choices or [], **scenario)


def changes(r):
    return [(c["method"], c["path"], c["body"]) for c in r["calls"] if c["method"] != "GET"]


def gets(r):
    """Reads of today's data (the Reminders sync's reads are checked in test_widget_sync.py)."""
    return [c for c in r["calls"] if c["method"] == "GET" and c["path"].startswith("/widget")]


DONE = {"activity": "h1", "day": "2026-12-22", "count": 1, "target": 1, "done": True}
UNDONE = {**DONE, "count": 0, "done": False}


def test_tick_marks_the_habit_and_says_so(tmp_path):
    r = tap(tmp_path, {"tick": "h1"}, {"POST /log/h1": {"body": DONE}}, choices=[0])
    assert changes(r) == [("POST", "/log/h1", None)]
    assert [(a["title"], a["message"], a["actions"]) for a in r["alerts"]] == \
        [("Habit 1 ✓", "Done for today", ["OK", "Undo"])]
    assert len(gets(r)) == 2  # Before (names, state) and after (fresh data and reminders).
    assert [n["identifier"] for n in r["pending"]] == ["lm-1-x"]
    assert r["tree"] is None  # No widget preview: the tap only does the action.


def test_undo_takes_the_tick_back(tmp_path):
    r = tap(tmp_path, {"tick": "h1"}, {"POST /log/h1": {"body": DONE}, "DELETE /log/h1": {"body": UNDONE}},
            choices=[1, 0])
    assert changes(r) == [("POST", "/log/h1", None), ("DELETE", "/log/h1", None)]
    assert r["alerts"][1]["title"] == "Undone" and r["alerts"][1]["message"] == "Habit 1: Not done"


@pytest.mark.parametrize("choice,expected", [(0, []), (1, [("DELETE", "/log/h0", None)])])
def test_a_done_habit_offers_to_take_the_tick_back(tmp_path, choice, expected):
    # Ticking a done check habit again would change nothing, so say so and offer Undo.
    r = tap(tmp_path, {"tick": "h0"}, {"DELETE /log/h0": {"body": {**UNDONE, "activity": "h0"}}}, choices=[choice, 0])
    assert r["alerts"][0]["message"] == "Already done today." and changes(r) == expected


def test_counted_habit_shows_the_count(tmp_path):
    body = grid_reply()
    body["habits"][1].update(target=2, count=0, done=False)
    r = tap(tmp_path, {"tick": "h1"}, {"POST /log/h1": {"body": {**DONE, "target": 2, "done": False}}}, body=body)
    assert r["alerts"][0]["title"] == "Habit 1" and r["alerts"][0]["message"] == "1 of 2"


@pytest.mark.parametrize("reply,words", [
    ({"throws": True}, "Couldn't reach the laptop"),
    ({"status": 401, "body": {"detail": "x"}}, "didn't accept the token"),
    ({"status": 404, "body": {"detail": "x"}}, "isn't on the laptop any more"),
])
def test_a_failed_tick_says_nothing_changed(tmp_path, reply, words):
    r = tap(tmp_path, {"tick": "h1"}, {"POST /log/h1": reply})
    assert r["alerts"][0]["title"] == "Not ticked" and words in r["alerts"][0]["message"]
    assert r["alerts"][0]["actions"] == ["OK"]  # Nothing to undo.


def test_task_tap_marks_it_done_with_undo(tmp_path):
    t = {"id": 2, "title": "Submit project report", "notes": "", "due_day": None, "done": True}
    r = tap(tmp_path, {"task": "2"}, {"PATCH /tasks/2": {"body": t}}, choices=[1, 0])
    assert changes(r) == [("PATCH", "/tasks/2", {"done": True}), ("PATCH", "/tasks/2", {"done": False})]
    assert r["alerts"][0]["title"] == "Submit project report ✓"
    assert r["alerts"][1]["message"] == "Submit project report is back on the list."


def test_pick_lists_the_open_habits_and_ticks_the_chosen_one(tmp_path):
    body = grid_reply(n_habits=5)
    body["habits"][3].update(target=3, count=1)
    body["habits"][4]["scheduled"] = False  # Not planned today: not offered.
    r = tap(tmp_path, {"pick": "1"}, {"POST /log/h3": {"body": {**DONE, "activity": "h3", "count": 2, "target": 3,
                                                               "done": False}}}, choices=[1, 0], body=body)
    sheet = r["alerts"][0]
    assert sheet["kind"] == "sheet" and sheet["actions"] == ["Habit 1", "Habit 3  1/3"] and sheet["cancel"] == "Cancel"
    assert changes(r) == [("POST", "/log/h3", None)] and r["alerts"][1]["message"] == "2 of 3"


def test_pick_cancel_changes_nothing(tmp_path):
    r = tap(tmp_path, {"pick": "1"}, choices=[-1])
    assert changes(r) == [] and len(r["alerts"]) == 1


def test_pick_when_everything_is_done(tmp_path):
    body = grid_reply()
    for h in body["habits"]:
        h["done"] = True
    r = tap(tmp_path, {"pick": "1"}, body=body)
    assert r["alerts"][0]["title"] == "All done today" and changes(r) == []


def test_pick_offline_changes_nothing(tmp_path):
    r = tap(tmp_path, {"pick": "1"}, throws=True)
    assert r["alerts"][0]["title"] == "Not ticked" and changes(r) == []


def test_the_widget_itself_never_acts(tmp_path):
    # In the widget the query is ignored: it only draws, whatever args say.
    r = run(tmp_path, body=grid_reply(), family="large", query={"tick": "h1"}, replies={})
    assert changes(r) == [] and r["alerts"] == [] and r["tree"] is not None


def test_running_it_in_the_app_without_a_tap_still_shows_the_preview(tmp_path):
    r = run(tmp_path, body=grid_reply(), inWidget=False)
    assert changes(r) == [] and r["tree"] is not None and r["alerts"][0]["title"] == "Life Manager reminders"
