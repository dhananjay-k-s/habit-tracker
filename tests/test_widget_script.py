"""The Scriptable widget script, run in Node with fake Scriptable objects
(tests/widget/harness.mjs). Skipped when Node isn't installed."""
import json
import shutil
import subprocess
from datetime import datetime, timedelta
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js is not installed")


def logical_today():
    return (datetime.now() - timedelta(hours=4)).date().isoformat()


def reply(**over):
    later = (datetime.now() + timedelta(hours=2)).isoformat(timespec="minutes")
    base = {"day": logical_today(), "updated_at": datetime.now().isoformat(), "day_starts_at_hour": 4,
            "activities": [{"name": "Workout", "slug": "workout", "done": False, "count": 0, "target": 1}],
            "tasks_due": 1, "tasks_open": 2,
            "reminders": [{"id": "lm-1-x", "habit_id": 1, "slug": "workout", "day": logical_today(), "at": later,
                           "title": "Workout", "body": "Time for Workout. Tap to open Life Manager."}]}
    base.update(over)
    return base


def run(tmp_path, script=None, **scenario):
    f = tmp_path / "scenario.json"
    f.write_text(json.dumps(scenario))
    out = subprocess.run([NODE, str(ROOT / "tests/widget/harness.mjs"), script or str(ROOT / "iphone/today-widget.js"), str(f)],
                         capture_output=True, text=True, encoding="utf-8", timeout=30)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


MINE = {"threadIdentifier": "life-manager"}


def test_online_schedules_the_reminders_and_shows_today(tmp_path):
    r = run(tmp_path, body=reply())
    assert [n["identifier"] for n in r["pending"]] == ["lm-1-x"]
    n = r["pending"][0]
    assert n["threadIdentifier"] == "life-manager" and n["title"] == "Workout" and n["openURL"].endswith("/#today")
    # Local time: the trigger is the same moment as the server's "at" read on this machine.
    at = datetime.fromisoformat(reply()["reminders"][0]["at"])
    assert abs(datetime.fromisoformat(n["trigger"].replace("Z", "+00:00")).timestamp() - at.timestamp()) < 61
    assert "1 due · 2 open" in " ".join(r["texts"]) and r["refreshMinutes"] == 15


def test_done_habits_reminder_is_removed_and_others_left_alone(tmp_path):
    pending = [{"identifier": "lm-1-x", **MINE}, {"identifier": "someone-elses", "threadIdentifier": "other-app"}]
    r = run(tmp_path, body=reply(reminders=[]), pending=pending)
    assert r["removed"] == ["lm-1-x"]
    assert [n["identifier"] for n in r["pending"]] == ["someone-elses"]


def test_already_scheduled_is_not_duplicated(tmp_path):
    r = run(tmp_path, body=reply(), pending=[{"identifier": "lm-1-x", **MINE}])
    assert [n["identifier"] for n in r["pending"]] == ["lm-1-x"] and r["removed"] == []


def test_offline_keeps_scheduled_reminders(tmp_path):
    r = run(tmp_path, throws=True, cache=reply(reminders=[]), pending=[{"identifier": "lm-1-x", **MINE}])
    assert r["removed"] == [] and [n["identifier"] for n in r["pending"]] == ["lm-1-x"]
    assert any(t.startswith("Offline") for t in r["texts"])


def test_wrong_token_keeps_scheduled_reminders(tmp_path):
    r = run(tmp_path, status=401, body={"detail": "Invalid token"}, cache=reply(),
            pending=[{"identifier": "lm-1-x", **MINE}])
    assert r["removed"] == [] and any("Check the token" in t for t in r["texts"])


def test_notification_failure_still_draws_the_widget(tmp_path):
    r = run(tmp_path, body=reply(), notificationsFail=True, inWidget=False)
    assert "Couldn't schedule reminders" in r["alert"]
    assert r["texts"][0] == "Today"


def test_run_in_app_reports_what_changed(tmp_path):
    r = run(tmp_path, body=reply(), inWidget=False, pending=[{"identifier": "lm-old", **MINE}])
    assert r["alert"] == "1 coming up (1 new, 1 removed)."


def test_old_server_without_reminders_field_changes_nothing(tmp_path):
    body = reply(); del body["reminders"]
    r = run(tmp_path, body=body, pending=[{"identifier": "lm-1-x", **MINE}])
    assert r["removed"] == [] and len(r["pending"]) == 1
