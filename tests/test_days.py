from datetime import date, datetime, timedelta

from lifemanager import days as d

MON = date(2026, 12, 21)  # A Monday.


def test_logical_day_before_cutoff_is_yesterday():
    assert d.logical_day(datetime(2026, 12, 21, 3, 59), 4) == date(2026, 12, 20)
    assert d.logical_day(datetime(2026, 12, 21, 4, 0), 4) == date(2026, 12, 21)


def test_mask_round_trip():
    mask = d.mask_from_days(["mon", "wed", "fri"])
    assert mask == 0b10101
    assert d.days_from_mask(mask) == ["mon", "wed", "fri"]
    assert d.is_scheduled(mask, MON) and not d.is_scheduled(mask, MON + timedelta(days=1))


def test_open_today_does_not_break_streak():
    done = {MON - timedelta(days=1), MON - timedelta(days=2)}
    assert d.current_streak(d.ALL_DAYS, done, MON, MON - timedelta(days=30)) == 2
    assert d.current_streak(d.ALL_DAYS, done | {MON}, MON, MON - timedelta(days=30)) == 3


def test_missed_day_breaks_streak():
    done = {MON - timedelta(days=1), MON - timedelta(days=3)}
    assert d.current_streak(d.ALL_DAYS, done, MON, MON - timedelta(days=30)) == 1


def test_unscheduled_days_are_skipped():
    mwf = d.mask_from_days(["mon", "wed", "fri"])
    # Fri 18th, Wed 16th, Mon 14th done; weekend and Tue/Thu not scheduled.
    done = {date(2026, 12, 18), date(2026, 12, 16), date(2026, 12, 14)}
    assert d.current_streak(mwf, done, MON, date(2026, 12, 1)) == 3


def test_best_streak():
    start = MON - timedelta(days=9)
    done = {start + timedelta(days=i) for i in (0, 1, 2, 3, 5, 6)}
    assert d.best_streak(d.ALL_DAYS, done, MON, start) == 4
