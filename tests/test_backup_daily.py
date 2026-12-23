import time
from datetime import datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from lifemanager.config import Settings
from lifemanager.main import create_app, daily_backup


def names(d: Path) -> list[str]:
    return sorted(p.name for p in d.glob("life-*.db"))


def test_daily_backup_uses_the_clock_and_skips_done_days(settings, clock):
    create_app(settings, clock=clock)  # Startup backup for 2026-12-21.
    assert names(settings.backup_dir) == ["life-2026-12-21.db"]
    assert daily_backup(settings, clock) is None  # Same day: skipped.
    clock.now += timedelta(days=1)
    assert daily_backup(settings, clock) is not None
    assert names(settings.backup_dir) == ["life-2026-12-21.db", "life-2026-12-22.db"]


def test_running_server_makes_a_backup_when_the_day_changes(tmp_path, clock):
    s = Settings(token="t", db_path=tmp_path / "life.db", backup_dir=tmp_path / "b",
                 backup_check_seconds=0.05)
    app = create_app(s, clock=clock)
    with TestClient(app):  # Runs the lifespan, so the background check is active.
        clock.now = datetime(2026, 12, 23, 9, 0)  # Two days later, server still up.
        deadline = time.time() + 5
        while "life-2026-12-23.db" not in names(s.backup_dir) and time.time() < deadline:
            time.sleep(0.05)
    assert names(s.backup_dir) == ["life-2026-12-21.db", "life-2026-12-23.db"]


def test_backup_failure_does_not_raise(tmp_path, clock):
    s = Settings(token="t", db_path=tmp_path / "life.db", backup_dir=tmp_path / "b")
    create_app(s, clock=clock)
    blocker = tmp_path / "blocked"  # A file where the backup folder should be.
    blocker.write_text("not a folder")
    bad = Settings(token="t", db_path=s.db_path, backup_dir=blocker)
    assert daily_backup(bad, clock) is None
