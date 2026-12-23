import sqlite3

import pytest

from lifemanager.db import connect, migrate
from lifemanager.restore import RestoreError, main, restore


def habit_names(db):
    conn = sqlite3.connect(db)
    try:
        return [r[0] for r in conn.execute("SELECT name FROM habit ORDER BY id")]
    finally:
        conn.close()


def test_restore_replaces_db_keeps_safety_copy_and_drops_wal(tmp_path):
    import shutil
    backup = tmp_path / "backups" / "life-2026-12-20.db"
    migrate(backup)  # The backup: only the 3 demo habits.
    # Simulate a server that crashed: life.db plus a -wal file holding a recent change.
    live = tmp_path / "live" / "life.db"
    migrate(live)
    conn = connect(live)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA wal_autocheckpoint=0")
    conn.execute("INSERT INTO habit (slug, name, kind, created_at) VALUES ('new', 'New', 'check', 'x')")
    conn.commit()
    db = tmp_path / "life.db"
    for suffix in ("", "-wal", "-shm"):
        src = live.with_name(live.name + suffix)
        if src.exists():
            shutil.copy2(src, db.with_name(db.name + suffix))
    conn.close()
    assert (tmp_path / "life.db-wal").exists()

    safety = restore(db, backup, tmp_path / "backups")
    assert habit_names(db) == ["Workout", "Reading", "Studying"]
    assert "New" in habit_names(safety)  # The change in the -wal made it into the safety copy.
    assert not (tmp_path / "life.db-wal").exists()
    assert not (tmp_path / "life.db-shm").exists()


def test_in_use_database_gives_a_clear_error(tmp_path):
    db, backup = tmp_path / "life.db", tmp_path / "b.db"
    migrate(backup)
    migrate(db)
    conn = connect(db)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("INSERT INTO task (title, created_at) VALUES ('t', 'x')")
    conn.commit()  # The open connection keeps life.db-wal locked on Windows.
    try:
        with pytest.raises(RestoreError, match="server still running"):
            restore(db, backup, tmp_path / "backups")
    finally:
        conn.close()


def test_refuses_a_broken_or_foreign_file(tmp_path):
    db = tmp_path / "life.db"
    migrate(db)
    junk = tmp_path / "junk.db"
    junk.write_bytes(b"not a database at all" * 100)
    with pytest.raises(RestoreError):
        restore(db, junk, tmp_path)
    other = tmp_path / "other.db"
    sqlite3.connect(other).execute("CREATE TABLE x (a)").connection.close()
    with pytest.raises(RestoreError):
        restore(db, other, tmp_path)
    assert habit_names(db) == ["Workout", "Reading", "Studying"]  # Untouched.


def test_cli(tmp_path, capsys):
    db, backup = tmp_path / "life.db", tmp_path / "b.db"
    migrate(backup)
    assert main([str(backup), "--db", str(db)]) == 0
    assert main([str(tmp_path / "missing.db"), "--db", str(db)]) == 1
    assert "Restore stopped" in capsys.readouterr().out
