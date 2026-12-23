"""Data for the Scriptable widget's grids (plan 4.3b, D25).

The widget draws Git-style grids: weeks in columns from Monday to Sunday. Every
list here starts on `history_start`, the Monday 15 weeks before this week's
Monday, and ends today, so a list has 106 to 112 values (16 weeks, the last one
partly done). The widget drops what it has no room for.
"""

from datetime import date, timedelta

from . import days as d
from .habits import list_habits

WEEKS = 16
PAGE_WEEKS = 26  # The habit cards on the web page (4.4a) show up to half a year.
TASKS = 6  # The large widget shows 3, extra large 6.


def history_start(today: date, weeks: int = WEEKS) -> date:
    return today - timedelta(days=today.weekday()) - timedelta(weeks=weeks - 1)


def histories(conn, today: date, weeks: int = WEEKS) -> dict:
    """Grid values for every active habit: {"start", "habits": {id: [0..1 | None]}, "planned", "done"}.

    A value is the share of the target done that day (capped at 1), or None when the day
    isn't planned or comes before the habit existed.
    """
    start = history_start(today, weeks)
    days = [start + timedelta(days=i) for i in range((today - start).days + 1)]
    counts: dict[tuple[int, str], int] = {
        (r[0], r[1]): r[2] for r in conn.execute(
            "SELECT habit_id, day, count FROM habit_log WHERE day BETWEEN ? AND ?",
            (start.isoformat(), today.isoformat()))
    }
    values_by_id, planned, done = {}, [0] * len(days), [0] * len(days)
    rows = list_habits(conn)
    for h in rows:
        # A habit made after midnight but before the day starts (4 AM) is stamped with the
        # next calendar day; it still counts from the app's today.
        created = min(date.fromisoformat(h["created_at"][:10]), today)
        values = []
        for i, day in enumerate(days):
            if day < created or not d.is_scheduled(h["days_mask"], day):
                values.append(None)  # Not planned, or before the habit existed.
                continue
            share = min(counts.get((h["id"], day.isoformat()), 0) / h["target"], 1)
            values.append(round(share, 2))
            planned[i] += 1
            done[i] += share >= 1
        values_by_id[h["id"]] = values
    return {"start": start, "rows": rows, "habits": values_by_id, "planned": planned, "done": done, "counts": counts}


def grids(conn, today: date) -> dict:
    hist = histories(conn, today)
    start, counts, planned, done = hist["start"], hist["counts"], hist["planned"], hist["done"]
    out = []
    for h in hist["rows"]:
        values = hist["habits"][h["id"]]
        count = counts.get((h["id"], today.isoformat()), 0)
        out.append({
            "id": h["id"], "slug": h["slug"], "name": h["name"], "picture": h["picture"], "color": h["color"],
            "target": h["target"], "count": count, "done": count >= h["target"],
            "scheduled": d.is_scheduled(h["days_mask"], today), "history": values,
        })
    overall = [round(done[i] / planned[i], 2) if planned[i] else None for i in range(len(planned))]
    t = today.isoformat()
    rows = conn.execute(
        "SELECT id, title, due_day FROM task WHERE done_at IS NULL AND (due_day IS NULL OR due_day <= ?)"
        " ORDER BY due_day IS NULL, due_day, id LIMIT ?", (t, TASKS)).fetchall()
    return {
        "habits": out,
        "history_start": start.isoformat(),
        "overall": overall,
        "tasks": [{"id": r[0], "title": r[1], "due_day": r[2]} for r in rows],
        # All pending tasks that aren't in the future, for "To do 7" above the first few.
        "tasks_pending": conn.execute("SELECT COUNT(*) FROM task WHERE done_at IS NULL"
                                      " AND (due_day IS NULL OR due_day <= ?)", (t,)).fetchone()[0],
    }
