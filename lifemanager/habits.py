"""Habits and their daily logs."""

import re
import sqlite3
import unicodedata
from datetime import date, timedelta

from . import days as d
from .db import now_iso


class NotFound(Exception):
    pass


def slugify(name: str) -> str:
    text = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:40].strip("-") or "habit"


def unique_slug(conn: sqlite3.Connection, base: str) -> str:
    slug, n = base, 2
    while conn.execute("SELECT 1 FROM habit WHERE slug = ?", (slug,)).fetchone():
        slug, n = f"{base}-{n}", n + 1
    return slug


# Picture and colour guessed from a new habit's name (the same rules as migration 6).
GUESSES = [
    (("workout", "exercise", "gym", "run", "walk", "push"), "flexed_biceps", "#ff7a45"),
    (("read",), "open_book", "#4da3ff"),
    (("stud", "learn", "course"), "graduation_cap", "#a78bfa"),
    (("water",), "droplet", "#2dd4bf"),
    (("medit", "yoga", "breath"), "person_in_lotus_position", "#ff6b9a"),
    (("sleep", "bed"), "crescent_moon", "#8b9cff"),
    (("phone", "screen", "social"), "mobile_phone_off", "#9ca3af"),
]
DEFAULT_LOOK = ("fire", "#d4af37")


def guess_look(name: str) -> tuple[str, str]:
    low = name.lower()
    for words, picture, color in GUESSES:
        if any(w in low for w in words):
            return picture, color
    return DEFAULT_LOOK


def to_dict(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "slug": row["slug"],
        "name": row["name"],
        "kind": row["kind"],
        "target": row["target"],
        "days": d.days_from_mask(row["days_mask"]),
        "sort": row["sort"],
        "archived": row["archived_at"] is not None,
        "remind_at": row["remind_at"],
        "picture": row["picture"],
        "color": row["color"],
        "created_at": row["created_at"],
    }


def list_habits(conn: sqlite3.Connection, include_archived: bool = False) -> list[sqlite3.Row]:
    sql = "SELECT * FROM habit"
    if not include_archived:
        sql += " WHERE archived_at IS NULL"
    return conn.execute(sql + " ORDER BY sort, id").fetchall()


def get(conn: sqlite3.Connection, habit_id: int) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM habit WHERE id = ?", (habit_id,)).fetchone()
    if not row:
        raise NotFound("Unknown habit")
    return row


def get_by_slug(conn: sqlite3.Connection, slug: str) -> sqlite3.Row:
    row = conn.execute(
        "SELECT * FROM habit WHERE slug = ? AND archived_at IS NULL", (slug.lower(),)
    ).fetchone()
    if not row:
        raise NotFound("Unknown habit")
    return row


def create(conn, name: str, kind: str, target: int, days: list[str], slug: str | None,
           remind_at: str | None = None, picture: str | None = None, color: str | None = None) -> sqlite3.Row:
    target = 1 if kind == "check" else target
    guess = guess_look(name)
    picture, color = picture or guess[0], color or guess[1]
    with conn:
        final_slug = unique_slug(conn, slugify(slug or name))
        sort = conn.execute("SELECT COALESCE(MAX(sort), -1) + 1 FROM habit").fetchone()[0]
        cur = conn.execute(
            "INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at, remind_at, picture, color)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (final_slug, name, kind, target, d.mask_from_days(days), sort, now_iso(), remind_at, picture, color),
        )
    return get(conn, cur.lastrowid)


def update(conn, habit_id: int, changes: dict) -> sqlite3.Row:
    row = get(conn, habit_id)
    fields: dict = {}
    if "name" in changes:
        fields["name"] = changes["name"]
    if "kind" in changes:
        fields["kind"] = changes["kind"]
    if "target" in changes:
        fields["target"] = changes["target"]
    if fields.get("kind", row["kind"]) == "check":
        fields["target"] = 1
    if "days" in changes:
        fields["days_mask"] = d.mask_from_days(changes["days"])
    if "sort" in changes:
        fields["sort"] = changes["sort"]
    for key in ("picture", "color"):
        if changes.get(key):
            fields[key] = changes[key]
    if "remind_at" in changes:
        fields["remind_at"] = changes["remind_at"]  # None turns the reminder off.
    if "archived" in changes:
        fields["archived_at"] = now_iso() if changes["archived"] else None
    if fields:
        cols = ", ".join(f"{k} = ?" for k in fields)
        with conn:
            conn.execute(f"UPDATE habit SET {cols} WHERE id = ?", (*fields.values(), habit_id))
    return get(conn, habit_id)


def get_count(conn, habit_id: int, day: date) -> int:
    row = conn.execute(
        "SELECT count FROM habit_log WHERE habit_id = ? AND day = ?", (habit_id, day.isoformat())
    ).fetchone()
    return row["count"] if row else 0


def set_count(conn, habit: sqlite3.Row, day: date, count: int) -> int:
    """Store an exact count. Check habits are capped at 1; zero removes the log."""
    count = max(0, count)
    if habit["kind"] == "check":
        count = min(count, 1)
    with conn:
        if count == 0:
            conn.execute(
                "DELETE FROM habit_log WHERE habit_id = ? AND day = ?", (habit["id"], day.isoformat())
            )
        else:
            conn.execute(
                "INSERT INTO habit_log (habit_id, day, count, updated_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (habit_id, day) DO UPDATE SET count = excluded.count,"
                " updated_at = excluded.updated_at",
                (habit["id"], day.isoformat(), count, now_iso()),
            )
    return count


def add(conn, habit: sqlite3.Row, day: date, delta: int) -> int:
    return set_count(conn, habit, day, get_count(conn, habit["id"], day) + delta)


def done_days(conn, habit: sqlite3.Row) -> set[date]:
    rows = conn.execute(
        "SELECT day FROM habit_log WHERE habit_id = ? AND count >= ?", (habit["id"], habit["target"])
    ).fetchall()
    return {date.fromisoformat(r["day"]) for r in rows}


def streaks(conn, habit: sqlite3.Row, today: date) -> tuple[int, int]:
    done = done_days(conn, habit)
    start = date.fromisoformat(habit["created_at"][:10])
    if done:
        start = min(start, min(done))
    mask = habit["days_mask"]
    return d.current_streak(mask, done, today, start), d.best_streak(mask, done, today, start)


def progress(conn, habit: sqlite3.Row, today: date) -> dict:
    count = get_count(conn, habit["id"], today)
    current, best = streaks(conn, habit, today)
    return {
        **to_dict(habit),
        "count": count,
        "done": count >= habit["target"],
        "scheduled": d.is_scheduled(habit["days_mask"], today),
        "streak": current,
        "best_streak": best,
        "week": history(conn, habit, today, 7, with_streaks=False)["days"],
    }


def history(conn, habit: sqlite3.Row, today: date, num_days: int,
            with_streaks: bool = True) -> dict:
    first = today - timedelta(days=num_days - 1)
    rows = conn.execute(
        "SELECT day, count FROM habit_log WHERE habit_id = ? AND day BETWEEN ? AND ?",
        (habit["id"], first.isoformat(), today.isoformat()),
    ).fetchall()
    counts = {r["day"]: r["count"] for r in rows}
    out = []
    for i in range(num_days):
        day = first + timedelta(days=i)
        c = counts.get(day.isoformat(), 0)
        out.append(
            {
                "day": day.isoformat(),
                "count": c,
                "done": c >= habit["target"],
                "scheduled": d.is_scheduled(habit["days_mask"], day),
            }
        )
    if not with_streaks:
        return {"days": out}
    current, best = streaks(conn, habit, today)
    return {"habit": to_dict(habit), "days": out, "streak": current, "best_streak": best}
