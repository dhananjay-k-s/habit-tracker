"""4.2f: daily backups also go to an optional folder off the laptop. Made-up money data only."""
import logging
import sqlite3
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from lifemanager.backup import CopyFolderMissing, backup_now, copy_backups
from lifemanager.config import Settings
from lifemanager.main import create_app, daily_backup
from lifemanager.restore import restore


def names(d):
    return sorted(p.name for p in d.glob("life-*.db"))


def test_copies_new_backups_and_keeps_the_newest(tmp_path):
    src, dst = tmp_path / "b", tmp_path / "usb"
    src.mkdir(), dst.mkdir()
    for day in range(1, 6):
        (src / f"life-2026-12-0{day}.db").write_bytes(b"x" * day)
    assert len(copy_backups(src, dst, keep=3)) == 3
    assert names(dst) == ["life-2026-12-03.db", "life-2026-12-04.db", "life-2026-12-05.db"]
    assert copy_backups(src, dst, keep=3) == []  # Nothing new.
    (src / "life-2026-12-06.db").write_bytes(b"y")
    assert [p.name for p in copy_backups(src, dst, keep=3)] == ["life-2026-12-06.db"]
    assert names(dst) == ["life-2026-12-04.db", "life-2026-12-05.db", "life-2026-12-06.db"]
    assert not list(dst.glob("*.part"))


def test_missing_folder_is_never_created(tmp_path):
    with pytest.raises(CopyFolderMissing):
        copy_backups(tmp_path, tmp_path / "E-drive-unplugged", keep=14)
    assert not (tmp_path / "E-drive-unplugged").exists()


def test_server_copies_and_a_missing_folder_only_warns(tmp_path, clock, caplog):
    usb = tmp_path / "usb"
    s = Settings(token="t", db_path=tmp_path / "life.db", backup_dir=tmp_path / "b", backup_copy_dir=usb)
    caplog.set_level(logging.WARNING)
    app = create_app(s, clock=clock)  # Startup backup; the folder isn't there yet.
    assert "Backup copy folder not found" in caplog.text
    assert TestClient(app).get("/api/v1/health").status_code == 200
    usb.mkdir()  # Drive plugged in: the next check copies what is missing.
    clock.now += timedelta(days=1)
    daily_backup(s, clock)
    assert names(usb) == ["life-2026-12-21.db", "life-2026-12-22.db"]


def test_backup_with_money_restores_into_a_test_folder(tmp_path, clock):
    s = Settings(token="t", db_path=tmp_path / "live" / "life.db", backup_dir=tmp_path / "b",
                 backup_copy_dir=tmp_path / "usb")
    (tmp_path / "usb").mkdir()
    c = TestClient(create_app(s, clock=clock), headers={"Authorization": "Bearer t"})
    food = next(x["id"] for x in c.get("/api/v1/money/categories").json() if x["name"] == "Food")
    bank = next(x["id"] for x in c.get("/api/v1/money/methods").json() if x["name"] == "Bank")
    c.patch(f"/api/v1/money/methods/{bank}", json={"balance": "10,000"})
    c.post("/api/v1/money/entries", json={"kind": "expense", "amount": "180.50", "category_id": food,
                                          "method_id": bank, "description": "Made-up lunch"})
    c.put(f"/api/v1/money/budgets/{food}", json={"month": "2026-12", "amount": "8,000"})
    backup_now(s.db_path, s.backup_dir, 14, today=clock.now.date(), force=True)
    copy_backups(s.backup_dir, s.backup_copy_dir, 14)

    target = tmp_path / "restore-test" / "life.db"  # Restore the off-laptop copy somewhere harmless.
    target.parent.mkdir()
    restore(target, tmp_path / "usb" / "life-2026-12-21.db", tmp_path / "restore-test")
    conn = sqlite3.connect(target)
    assert conn.execute("SELECT kind, amount, description FROM money_entry").fetchall() == [
        ("expense", 18050, "Made-up lunch")]
    assert conn.execute("SELECT amount FROM budget").fetchall() == [(800000,)]
    conn.close()
    c2 = TestClient(create_app(Settings(token="t", db_path=target, backup_dir=tmp_path / "rb"), clock=clock),
                    headers={"Authorization": "Bearer t"})
    bal = {m["name"]: m["balance"] for m in c2.get("/api/v1/money/methods").json()}
    assert bal["Bank"] == 1000000 - 18050
