"""Habit reminders (D21). The server only works out *when* reminders are due; the
phone (the Scriptable widget script) schedules them as local notifications, so
they still arrive while the laptop sleeps and nothing leaves the home network."""

import sqlite3
from datetime import date, datetime, time, timedelta

from . import days as d
from . import habits

LOOKAHEAD_DAYS = 2  # Today and tomorrow, so reminders survive a day with the laptop asleep.


def fire_time(day: date, remind_at: str, day_starts_at_hour: int) -> datetime:
    """When a reminder for logical `day` fires. Times before the day-start hour
    belong to the end of that day (01:00 with a 4 AM start is the next calendar date)."""
    hh, mm = (int(x) for x in remind_at.split(":"))
    at = datetime.combine(day, time(hh, mm))
    return at + timedelta(days=1) if hh < day_starts_at_hour else at


def upcoming(conn: sqlite3.Connection, today: date, now: datetime, day_starts_at_hour: int) -> list[dict]:
    """Reminders still to fire: scheduled days only, skipping habits already done
    today and times already past. `id` is stable, so the phone can match them up."""
    out = []
    for h in habits.list_habits(conn):
        if not h["remind_at"]:
            continue
        for offset in range(LOOKAHEAD_DAYS):
            day = today + timedelta(days=offset)
            if not d.is_scheduled(h["days_mask"], day):
                continue
            if offset == 0 and habits.get_count(conn, h["id"], day) >= h["target"]:
                continue
            at = fire_time(day, h["remind_at"], day_starts_at_hour)
            if at <= now:
                continue
            out.append({
                "id": f"lm-{h['id']}-{day.isoformat()}",
                "habit_id": h["id"],
                "slug": h["slug"],
                "day": day.isoformat(),
                "at": at.isoformat(timespec="minutes"),
                "title": h["name"],
                "body": f"Time for {h['name']}. Tap to open Life Manager.",
            })
    return sorted(out, key=lambda r: r["at"])
