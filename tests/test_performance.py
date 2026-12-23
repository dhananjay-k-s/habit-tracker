"""N4: /today answers in under 100 ms with years of data: 15 habits and ~3 years of logs,
plus (4.1) ~3 years of made-up money entries, about 6 a day."""
import random
import statistics
import time
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from lifemanager.config import Settings
from lifemanager.db import connect
from lifemanager.main import create_app

HABITS, DAYS, ENTRIES_PER_DAY = 15, 3 * 365, 6


@pytest.fixture(scope="module")
def big_client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("perf")
    s = Settings(token="t", db_path=tmp / "life.db", backup_dir=tmp / "b", seed_demo_habits=False)
    clock = lambda: datetime(2026, 12, 21, 12, 0)  # noqa: E731
    app = create_app(s, clock=clock)
    rng = random.Random(1)
    start = date(2026, 12, 21) - timedelta(days=DAYS)
    conn = connect(s.db_path)
    with conn:
        for h in range(HABITS):
            kind, target = ("count", 8) if h % 5 == 0 else ("check", 1)
            mask = 127 if h % 3 else 0b0010101
            cur = conn.execute(
                "INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at) VALUES (?,?,?,?,?,?,?)",
                (f"h{h}", f"Habit {h}", kind, target, mask, h, start.isoformat() + "T08:00:00"))
            rows = [(cur.lastrowid, (start + timedelta(days=i)).isoformat(), rng.randint(1, target), "x")
                    for i in range(DAYS + 1) if rng.random() < 0.85]
            conn.executemany("INSERT INTO habit_log (habit_id, day, count, updated_at) VALUES (?,?,?,?)", rows)
        for i in range(300):
            conn.execute("INSERT INTO task (title, due_day, done_at, created_at) VALUES (?,?,?,?)",
                         (f"Task {i}", (start + timedelta(days=i * 3)).isoformat(), "x" if i % 4 else None, "x"))
        cats = [r[0] for r in conn.execute("SELECT id FROM category WHERE kind = 'expense'")]
        income = conn.execute("SELECT id FROM category WHERE kind = 'income' ORDER BY id").fetchone()[0]
        methods = [r[0] for r in conn.execute("SELECT id FROM payment_method")]
        rows = []
        for i in range(DAYS + 1):
            day = (start + timedelta(days=i)).isoformat()
            for _ in range(rng.randint(0, ENTRIES_PER_DAY * 2)):
                rows.append(("expense", rng.randint(500, 300000), day, rng.choice(cats), rng.choice(methods), "Made-up"))
            if day.endswith("-01"):
                rows.append(("income", 5000000, day, income, methods[-1], "Made-up salary"))
        conn.executemany(
            "INSERT INTO money_entry (kind, amount, day, category_id, method_id, description, created_at, updated_at)"
            " VALUES (?,?,?,?,?,?,'x','x')", rows)
        for i, c in enumerate(cats):  # A budget per category, changed every few months.
            for month in ("2024-01", "2025-03", "2026-06"):
                conn.execute("INSERT INTO budget (category_id, month, amount) VALUES (?, ?, ?)", (c, month, 500000 + i))
    conn.close()
    return TestClient(app, headers={"Authorization": "Bearer t"})


def timed(client, path, runs=15):
    client.get(path)  # Warm up.
    times = []
    for _ in range(runs):
        t = time.perf_counter()
        assert client.get(path).status_code == 200
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def test_today_is_fast_with_three_years_of_data(big_client):
    ms = timed(big_client, "/api/v1/today")
    print(f"\n/today median: {ms:.1f} ms")
    assert ms < 100


def test_money_pages_are_fast(big_client):
    assert big_client.get("/api/v1/money/entries?limit=1").json()["total"] > 6000
    assert timed(big_client, "/api/v1/money/entries?start=2026-12-01&end=2026-12-31") < 100
    assert timed(big_client, "/api/v1/money/entries?q=salary") < 100
    for path in ("/money/summary?period=month", "/money/summary?period=week", "/money/trend",
                 "/money/budgets", "/money/methods"):
        assert timed(big_client, "/api/v1" + path) < 100, path
    assert big_client.get("/api/v1/today").json()["money"]["budget"]["limit"] > 0


def test_widget_and_history_are_fast(big_client):
    assert timed(big_client, "/api/v1/widget/today") < 100
    assert timed(big_client, "/api/v1/habits/1/history?days=84") < 100
