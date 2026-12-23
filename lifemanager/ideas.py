"""Future updates (D29): a list in Settings of changes the owner wants in the next version."""

import sqlite3

from .db import now_iso
from .habits import NotFound


def to_dict(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "text": row["text"], "created_at": row["created_at"],
            "done": row["done_at"] is not None, "done_at": row["done_at"]}


def list_ideas(conn) -> list[dict]:
    """Open ones first, oldest first (the order they were noted); then done ones, newest first."""
    rows = conn.execute("SELECT * FROM idea ORDER BY done_at IS NOT NULL, done_at DESC, id").fetchall()
    return [to_dict(r) for r in rows]


def get(conn, idea_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM idea WHERE id = ?", (idea_id,)).fetchone()
    if not row:
        raise NotFound("Unknown idea")
    return row


def create(conn, text: str) -> dict:
    with conn:
        cur = conn.execute("INSERT INTO idea (text, created_at) VALUES (?, ?)", (text, now_iso()))
    return to_dict(get(conn, cur.lastrowid))


def update(conn, idea_id: int, changes: dict) -> dict:
    row = get(conn, idea_id)
    with conn:
        if changes.get("text") is not None:
            conn.execute("UPDATE idea SET text = ? WHERE id = ?", (changes["text"], idea_id))
        if changes.get("done") is not None:
            done_at = (row["done_at"] or now_iso()) if changes["done"] else None
            conn.execute("UPDATE idea SET done_at = ? WHERE id = ?", (done_at, idea_id))
    return to_dict(get(conn, idea_id))


def delete(conn, idea_id: int) -> None:
    get(conn, idea_id)
    with conn:
        conn.execute("DELETE FROM idea WHERE id = ?", (idea_id,))
