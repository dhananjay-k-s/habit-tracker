"""Tasks kept the same as Apple Reminders (D28).

The laptop has no way into Reminders, so the iPhone does the syncing: the widget script
(Scriptable) can read and change Reminders. Each sync is two requests:

1. `outbox()`: the changes made in this app that Reminders doesn't have yet: new open
   tasks, changed tasks (`changed_at` set) and deleted ones (`reminder_removed`).
2. The phone applies them, reads Reminders, and sends `apply()` what it did and what it
   found. This links new reminders to their tasks, clears the changes it passed on, and
   then copies Reminders into the tasks: new reminders become tasks, and changed,
   completed or deleted ones change their task.

When both sides changed the same task between two syncs, this app's change wins: it is
still marked, so it goes to Reminders next time. Completed reminders are only read for
the last days (`completed_since`), so old ones are never imported.
"""

import json
import sqlite3

from .db import now_iso
from .tasks import changed_now

TITLE_MAX = 200
NOTES_MAX = 2000
STATUS_KEY = "reminders_sync"
# A sync never deletes more than this many tasks, and never more than half of them, at
# once: an empty or half-read Reminders (no permission, iCloud still loading) must not
# wipe the task list. The skipped ones are deleted by a later sync if still missing.
SAFE_DELETES = 3


def _task_out(row: sqlite3.Row) -> dict:
    return {"task_id": row["id"], "version": row["changed_at"], "reminder_id": row["reminder_id"],
            "title": row["title"], "notes": row["notes"], "due_day": row["due_day"],
            "due_time": row["due_time"], "done": row["done_at"] is not None}


def outbox(conn: sqlite3.Connection) -> dict:
    """What Reminders still needs from this app."""
    create = conn.execute(
        "SELECT * FROM task WHERE reminder_id IS NULL AND done_at IS NULL ORDER BY id").fetchall()
    update = conn.execute(
        "SELECT * FROM task WHERE reminder_id IS NOT NULL AND changed_at IS NOT NULL ORDER BY id").fetchall()
    remove = conn.execute("SELECT reminder_id FROM reminder_removed ORDER BY removed_at").fetchall()
    return {"create": [_task_out(r) for r in create], "update": [_task_out(r) for r in update],
            "remove": [r["reminder_id"] for r in remove]}


def _clean(r: dict) -> dict | None:
    title = " ".join((r.get("title") or "").split())[:TITLE_MAX]
    if not title:
        return None  # Reminders allows an empty title; a task needs one.
    day = r.get("due_day") or None
    return {"title": title, "notes": (r.get("notes") or "").strip()[:NOTES_MAX], "due_day": day,
            "due_time": (r.get("due_time") or None) if day else None, "done": bool(r.get("done")),
            "completed_at": r.get("completed_at")}


def apply(conn: sqlite3.Connection, body: dict) -> dict:
    """Take what the phone did and found. Returns counts, also kept for Settings."""
    result = {"at": now_iso(), "added": 0, "changed": 0, "deleted": 0, "kept": 0, "sent": 0}
    if body.get("error"):
        result["error"] = str(body["error"])[:300]
        _save_status(conn, result)
        return result
    with conn:
        _take_applied(conn, body.get("applied") or {}, result)
        _merge(conn, body.get("reminders") or [], bool(body.get("complete")), result)
    _save_status(conn, result)
    return result


def _take_applied(conn, applied: dict, result: dict) -> None:
    for link in applied.get("created") or []:
        task = conn.execute("SELECT id FROM task WHERE id = ?", (link["task_id"],)).fetchone()
        taken = conn.execute("SELECT id FROM task WHERE reminder_id = ?", (link["reminder_id"],)).fetchone()
        if not task or (taken and taken["id"] != link["task_id"]):
            # The task was deleted here while the phone was making its reminder: delete that too.
            conn.execute("INSERT OR REPLACE INTO reminder_removed (reminder_id, removed_at) VALUES (?, ?)",
                         (link["reminder_id"], now_iso()))
            continue
        conn.execute("UPDATE task SET reminder_id = ? WHERE id = ?", (link["reminder_id"], link["task_id"]))
        conn.execute("UPDATE task SET changed_at = NULL WHERE id = ? AND changed_at = ?",
                     (link["task_id"], link.get("version")))
        result["sent"] += 1
    for u in applied.get("updated") or []:
        cur = conn.execute("UPDATE task SET changed_at = NULL WHERE id = ? AND changed_at = ?",
                           (u["task_id"], u.get("version")))
        result["sent"] += cur.rowcount
    for task_id in applied.get("missing") or []:
        # Its reminder is gone (deleted, or completed too long ago to find), but the task
        # changed here: make it again in Reminders.
        conn.execute("UPDATE task SET reminder_id = NULL, changed_at = ? WHERE id = ?", (changed_now(), task_id))
    for reminder_id in applied.get("removed") or []:
        conn.execute("DELETE FROM reminder_removed WHERE reminder_id = ?", (reminder_id,))


def _merge(conn, reminders: list[dict], complete: bool, result: dict) -> None:
    removed = {r["reminder_id"] for r in conn.execute("SELECT reminder_id FROM reminder_removed")}
    seen = set()
    for raw in reminders:
        rid = raw.get("id")
        r = _clean(raw)
        if not rid or r is None or rid in removed:
            continue
        seen.add(rid)
        task = conn.execute("SELECT * FROM task WHERE reminder_id = ?", (rid,)).fetchone()
        if task is None:
            if r["done"]:
                continue  # Only open reminders become tasks; old completed ones stay in Reminders.
            conn.execute(
                "INSERT INTO task (title, notes, due_day, due_time, created_at, reminder_id) VALUES (?, ?, ?, ?, ?, ?)",
                (r["title"], r["notes"], r["due_day"], r["due_time"], now_iso(), rid))
            result["added"] += 1
            continue
        if task["changed_at"] is not None:
            result["kept"] += 1  # Changed here too: this app's change goes to Reminders next time.
            continue
        done_at = task["done_at"]
        if r["done"] and done_at is None:
            done_at = r["completed_at"] or now_iso()
        elif not r["done"]:
            done_at = None
        new = (r["title"], r["notes"], r["due_day"], r["due_time"], done_at)
        old = (task["title"], task["notes"], task["due_day"], task["due_time"], task["done_at"])
        if new != old:
            conn.execute("UPDATE task SET title = ?, notes = ?, due_day = ?, due_time = ?, done_at = ? WHERE id = ?",
                         (*new, task["id"]))
            result["changed"] += 1
    if not complete:
        return  # The phone couldn't read all of Reminders, so a missing reminder proves nothing.
    linked_open = conn.execute(
        "SELECT id, reminder_id FROM task WHERE reminder_id IS NOT NULL AND done_at IS NULL AND changed_at IS NULL"
    ).fetchall()
    gone = [t["id"] for t in linked_open if t["reminder_id"] not in seen]
    if len(gone) > SAFE_DELETES and len(gone) * 2 > len(linked_open):
        result["held_back"] = len(gone)
        return
    for task_id in gone:
        conn.execute("DELETE FROM task WHERE id = ?", (task_id,))
    result["deleted"] = len(gone)


def _save_status(conn, result: dict) -> None:
    previous = status(conn)
    if result.get("error"):
        # Keep when it last worked, so Settings can say both.
        result = {**result, "last_ok": previous.get("last_ok") if previous else None}
    else:
        result = {**result, "last_ok": result["at"]}
    with conn:
        conn.execute("INSERT INTO setting (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                     (STATUS_KEY, json.dumps(result)))


def status(conn) -> dict | None:
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (STATUS_KEY,)).fetchone()
    return json.loads(row["value"]) if row else None
