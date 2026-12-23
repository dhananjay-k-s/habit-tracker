"""Tasks kept the same as Apple Reminders (D28): the server's half of the sync.

The phone asks for the outbox, applies it to Reminders, then posts what it did and every
open reminder (plus the recently completed ones). Made-up tasks only.
"""
from tests.conftest import AUTH  # noqa: F401  (the client fixture sends it)

R = "/api/v1/reminders"
T = "/api/v1/tasks"


def task(client, title, **extra):
    r = client.post(T, json={"title": title, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def outbox(client):
    return client.get(f"{R}/outbox").json()


def sync(client, reminders=(), complete=True, **applied):
    r = client.post(f"{R}/sync", json={"reminders": list(reminders), "complete": complete, "applied": applied})
    assert r.status_code == 200, r.text
    return r.json()


def rem(rid, title, **extra):
    return {"id": rid, "title": title, **extra}


def titles(client, status="open"):
    return sorted(t["title"] for t in client.get(f"{T}?status={status}").json())


def push_all(client, prefix="R"):
    """Act as the phone: make a reminder for every task in the outbox. Returns the reminders."""
    box = outbox(client)
    made = [{"task_id": t["task_id"], "reminder_id": f"{prefix}{t['task_id']}", "version": t["version"]}
            for t in box["create"]]
    found = [rem(f"{prefix}{t['task_id']}", t["title"], notes=t["notes"], due_day=t["due_day"],
                 due_time=t["due_time"]) for t in box["create"]]
    sync(client, found, created=made)
    return found


def test_new_tasks_wait_in_the_outbox_until_the_phone_makes_them(client):
    task(client, "Pay electricity bill", due_day="2026-12-23", due_time="18:00", notes="Online")
    task(client, "Buy groceries")
    box = outbox(client)
    assert [(t["title"], t["due_day"], t["due_time"], t["notes"]) for t in box["create"]] == [
        ("Pay electricity bill", "2026-12-23", "18:00", "Online"), ("Buy groceries", None, None, "")]
    assert box["update"] == [] and box["remove"] == []
    found = push_all(client)
    assert outbox(client) == {"create": [], "update": [], "remove": []}
    assert titles(client) == ["Buy groceries", "Pay electricity bill"]  # Linked, not doubled.
    assert len(found) == 2


def test_reminders_made_on_the_phone_become_tasks(client):
    out = sync(client, [rem("A", "Call the plumber", due_day="2026-12-22", due_time="09:30"),
                        rem("B", "  Renew   passport  ", notes="Photos")])
    assert out["added"] == 2
    got = {t["title"]: t for t in client.get(T).json()}
    assert got["Call the plumber"]["due_time"] == "09:30"
    assert got["Renew passport"]["notes"] == "Photos"
    # Seen again on the next sync: nothing new, and nothing for the phone to send back.
    assert sync(client, [rem("A", "Call the plumber", due_day="2026-12-22", due_time="09:30"),
                         rem("B", "Renew passport", notes="Photos")])["added"] == 0
    assert outbox(client) == {"create": [], "update": [], "remove": []}


def test_old_completed_reminders_are_not_imported(client):
    sync(client, [rem("C", "Done last week", done=True, completed_at="2026-12-15T10:00:00")])
    assert titles(client, "all") == []


def test_completing_or_editing_in_reminders_changes_the_task(client):
    sync(client, [rem("A", "Call the plumber")])
    sync(client, [rem("A", "Call the plumber about the tap", due_day="2026-12-24")])
    t = client.get(T).json()[0]
    assert (t["title"], t["due_day"]) == ("Call the plumber about the tap", "2026-12-24")
    sync(client, [rem("A", "Call the plumber about the tap", due_day="2026-12-24", done=True,
                      completed_at="2026-12-21T09:15:00")])
    done = client.get(f"{T}?status=done").json()[0]
    assert done["done_at"] == "2026-12-21T09:15:00"
    sync(client, [rem("A", "Call the plumber about the tap", due_day="2026-12-24")])  # Un-ticked there.
    assert titles(client) == ["Call the plumber about the tap"]


def test_changes_made_here_go_to_reminders_and_win_a_clash(client):
    sync(client, [rem("A", "Call the plumber")])
    tid = client.get(T).json()[0]["id"]
    client.patch(f"{T}/{tid}", json={"title": "Call the plumber today", "done": True})
    # The phone, before it has seen the change, still has the old title: this app's change stays.
    out = sync(client, [rem("A", "Call the plumber")])
    assert out["kept"] == 1
    assert titles(client, "done") == ["Call the plumber today"]
    box = outbox(client)
    assert [(t["reminder_id"], t["title"], t["done"]) for t in box["update"]] == [("A", "Call the plumber today", True)]
    sync(client, [], updated=[{"task_id": tid, "version": box["update"][0]["version"]}])
    assert outbox(client)["update"] == []


def test_a_change_made_while_the_phone_was_syncing_is_not_lost(client):
    sync(client, [rem("A", "Call the plumber")])
    tid = client.get(T).json()[0]["id"]
    client.patch(f"{T}/{tid}", json={"title": "First change"})
    version = outbox(client)["update"][0]["version"]
    client.patch(f"{T}/{tid}", json={"title": "Second change"})  # After the phone read the outbox.
    sync(client, [rem("A", "First change")], updated=[{"task_id": tid, "version": version}])
    assert [t["title"] for t in outbox(client)["update"]] == ["Second change"]
    assert titles(client) == ["Second change"]


def test_deleting_here_deletes_the_reminder(client):
    sync(client, [rem("A", "Call the plumber")])
    tid = client.get(T).json()[0]["id"]
    client.delete(f"{T}/{tid}")
    assert outbox(client)["remove"] == ["A"]
    # Until the phone has removed it, it is not imported again.
    sync(client, [rem("A", "Call the plumber")])
    assert titles(client) == []
    sync(client, [], removed=["A"])
    assert outbox(client)["remove"] == []


def test_deleting_in_reminders_deletes_the_task(client):
    sync(client, [rem("A", "One"), rem("B", "Two")])
    out = sync(client, [rem("A", "One")])
    assert out["deleted"] == 1 and titles(client) == ["One"]


def test_a_partial_read_never_deletes(client):
    sync(client, [rem("A", "One"), rem("B", "Two")])
    assert sync(client, [], complete=False)["deleted"] == 0
    assert titles(client) == ["One", "Two"]


def test_an_empty_reminders_list_does_not_wipe_the_tasks(client):
    sync(client, [rem(c, f"Task {c}") for c in "ABCDEF"])
    out = sync(client, [])  # No permission yet, or iCloud still loading.
    assert out["deleted"] == 0 and out["held_back"] == 6
    assert len(titles(client)) == 6
    # Deleting a few in Reminders still works.
    assert sync(client, [rem(c, f"Task {c}") for c in "ABCD"])["deleted"] == 2


def test_a_reminder_made_for_a_task_deleted_meanwhile_is_removed_too(client):
    t = task(client, "Short-lived")
    version = outbox(client)["create"][0]["version"]
    client.delete(f"{T}/{t['id']}")
    sync(client, [rem("Z", "Short-lived")], created=[{"task_id": t["id"], "reminder_id": "Z", "version": version}])
    assert titles(client, "all") == []
    assert outbox(client)["remove"] == ["Z"]


def test_a_missing_reminder_is_made_again(client):
    sync(client, [rem("A", "Call the plumber")])
    tid = client.get(T).json()[0]["id"]
    client.patch(f"{T}/{tid}", json={"notes": "Ask about the boiler"})
    sync(client, [rem("A", "Call the plumber")], missing=[tid])
    box = outbox(client)
    assert [t["title"] for t in box["create"]] == ["Call the plumber"] and box["update"] == []


def test_untitled_reminders_are_skipped_and_long_ones_shortened(client):
    sync(client, [rem("A", "   "), rem("B", "x" * 500, notes="n" * 5000)])
    t = client.get(T).json()
    assert len(t) == 1 and len(t[0]["title"]) == 200 and len(t[0]["notes"]) == 2000


def test_status_is_kept_for_settings(client):
    assert client.get(f"{R}/status").json() == {}
    sync(client, [rem("A", "One")])
    s = client.get(f"{R}/status").json()
    assert s["added"] == 1 and s["last_ok"] == s["at"]
    client.post(f"{R}/sync", json={"error": "Reminders access not allowed"})
    s2 = client.get(f"{R}/status").json()
    assert s2["error"] == "Reminders access not allowed" and s2["last_ok"] == s["at"]


def test_due_time_needs_a_day_and_a_valid_time(client):
    assert client.post(T, json={"title": "x", "due_time": "25:00"}).status_code == 422
    t = task(client, "Time without a day", due_time="10:00")
    assert t["due_time"] is None
    t = task(client, "Dentist", due_day="2026-12-28", due_time="16:30")
    assert client.patch(f"{T}/{t['id']}", json={"due_day": None}).json()["due_time"] is None


def test_tasks_on_a_day_are_in_time_order(client):
    for title, time in [("No time", None), ("Evening", "19:00"), ("Morning", "08:00")]:
        task(client, title, due_day="2026-12-21", due_time=time)
    assert [t["title"] for t in client.get("/api/v1/today").json()["tasks"]["today"]] == ["Morning", "Evening", "No time"]


def test_sync_needs_the_token(client):
    assert client.get(f"{R}/outbox", headers={"Authorization": "Bearer wrong"}).status_code == 401
