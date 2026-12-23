"""Tasks (to-dos). They are kept the same as Apple Reminders by the phone (D28):
every change made here marks the task `changed_at`, so the phone passes it on."""

import sqlite3
from datetime import date, datetime

from .db import now_iso
from .habits import NotFound

OPEN_UNDATED_ON_TODAY = 5


def changed_now() -> str:
    """A change stamp. Microseconds, so two quick changes in a row never look the same:
    the phone only clears the mark if the task hasn't changed again since it read it."""
    return datetime.now().isoformat(timespec="microseconds")


def to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "title": row["title"],
        "notes": row["notes"],
        "due_day": row["due_day"],
        "due_time": row["due_time"],
        "done": row["done_at"] is not None,
        "done_at": row["done_at"],
        "created_at": row["created_at"],
    }


ORDER = " ORDER BY due_day IS NULL, due_day, due_time IS NULL, due_time, id"


def list_tasks(conn, status: str) -> list[sqlite3.Row]:
    where = {"open": " WHERE done_at IS NULL", "done": " WHERE done_at IS NOT NULL", "all": ""}[status]
    order = " ORDER BY done_at DESC, id DESC" if status == "done" else ORDER
    return conn.execute("SELECT * FROM task" + where + order).fetchall()


def get(conn, task_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM task WHERE id = ?", (task_id,)).fetchone()
    if not row:
        raise NotFound("Unknown task")
    return row


def create(conn, title: str, notes: str, due_day: date | None, due_time: str | None = None) -> sqlite3.Row:
    with conn:
        cur = conn.execute(
            "INSERT INTO task (title, notes, due_day, due_time, created_at, changed_at) VALUES (?, ?, ?, ?, ?, ?)",
            (title, notes, due_day.isoformat() if due_day else None, due_time if due_day else None,
             now_iso(), changed_now()),
        )
    return get(conn, cur.lastrowid)


def update(conn, task_id: int, changes: dict) -> sqlite3.Row:
    row = get(conn, task_id)
    fields: dict = {}
    for key in ("title", "notes"):
        if key in changes:
            fields[key] = changes[key]
    if "due_day" in changes:
        due = changes["due_day"]
        fields["due_day"] = due.isoformat() if due else None
        if not due:
            fields["due_time"] = None  # A time needs a day.
    if "due_time" in changes and (fields.get("due_day", row["due_day"]) or not changes["due_time"]):
        fields["due_time"] = changes["due_time"]
    if "done" in changes:
        if changes["done"] and row["done_at"] is None:
            fields["done_at"] = now_iso()
        elif not changes["done"]:
            fields["done_at"] = None
    if fields:
        fields["changed_at"] = changed_now()
        cols = ", ".join(f"{k} = ?" for k in fields)
        with conn:
            conn.execute(f"UPDATE task SET {cols} WHERE id = ?", (*fields.values(), task_id))
    return get(conn, task_id)


def delete(conn, task_id: int) -> None:
    row = get(conn, task_id)
    with conn:
        conn.execute("DELETE FROM task WHERE id = ?", (task_id,))
        if row["reminder_id"]:  # The phone deletes the reminder at its next sync.
            conn.execute("INSERT OR REPLACE INTO reminder_removed (reminder_id, removed_at) VALUES (?, ?)",
                         (row["reminder_id"], now_iso()))


def for_today(conn, today: date) -> dict:
    t = today.isoformat()
    open_where = "SELECT * FROM task WHERE done_at IS NULL AND "
    overdue = conn.execute(open_where + "due_day < ?" + ORDER, (t,)).fetchall()
    due = conn.execute(open_where + "due_day = ?" + ORDER, (t,)).fetchall()
    undated = conn.execute(
        open_where + "due_day IS NULL ORDER BY id LIMIT ?", (OPEN_UNDATED_ON_TODAY,)
    ).fetchall()
    return {
        "overdue": [to_dict(r) for r in overdue],
        "today": [to_dict(r) for r in due],
        "undated": [to_dict(r) for r in undated],
    }
