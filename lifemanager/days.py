"""Day rules: the logical day, weekday schedules and streaks. No database here."""

from datetime import date, datetime, timedelta

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
ALL_DAYS = 127


def logical_day(now: datetime, day_starts_at_hour: int) -> date:
    """The day a moment belongs to: before the cut-off hour it is still yesterday."""
    return (now - timedelta(hours=day_starts_at_hour)).date()


def mask_from_days(days: list[str]) -> int:
    mask = 0
    for d in days:
        mask |= 1 << WEEKDAYS.index(d)
    return mask


def days_from_mask(mask: int) -> list[str]:
    return [d for i, d in enumerate(WEEKDAYS) if mask & (1 << i)]


def is_scheduled(mask: int, day: date) -> bool:
    return bool(mask & (1 << day.weekday()))


def current_streak(mask: int, done: set[date], today: date, start: date) -> int:
    """Consecutive scheduled days done, ending today (or yesterday if today is open)."""
    streak = 0
    day = today
    if is_scheduled(mask, today) and today not in done:
        day = today - timedelta(days=1)  # Today is not over yet: don't break the streak.
    while day >= start:
        if is_scheduled(mask, day):
            if day in done:
                streak += 1
            else:
                break
        day -= timedelta(days=1)
    return streak


def best_streak(mask: int, done: set[date], today: date, start: date) -> int:
    best = run = 0
    day = start
    while day <= today:
        if is_scheduled(mask, day):
            if day in done:
                run += 1
                best = max(best, run)
            elif day != today:  # An unfinished today doesn't end a run.
                run = 0
        day += timedelta(days=1)
    return best
