"""Restore data/life.db from a backup. The server must be stopped first
(scripts\\restore-backup.ps1 does that).

    python -m lifemanager.restore <backup file> [--db data/life.db]
"""

import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path


class RestoreError(Exception):
    pass


def check_backup(path: Path) -> None:
    """Fail unless `path` is an intact Life Manager database."""
    if not path.is_file():
        raise RestoreError(f"No such backup: {path}")
    try:
        conn = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True)
        try:
            ok = conn.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        finally:
            conn.close()
    except sqlite3.DatabaseError as e:
        raise RestoreError(f"{path.name} is not a readable database: {e}") from None
    if ok != "ok":
        raise RestoreError(f"{path.name} failed the integrity check: {ok}")
    if not {"habit", "habit_log", "task"} <= tables:
        raise RestoreError(f"{path.name} is not a Life Manager database")


def restore(db_path: Path, backup_path: Path, safety_dir: Path) -> Path | None:
    """Replace db_path with backup_path. Returns the safety copy of the old database
    (None if there was no database). WAL-safe: the safety copy uses the SQLite backup
    API, and leftover -wal/-shm files are removed so they can't be replayed onto the
    restored file."""
    check_backup(backup_path)
    safety = None
    if db_path.exists():
        safety_dir.mkdir(parents=True, exist_ok=True)
        safety = safety_dir / f"pre-restore-{datetime.now():%Y-%m-%d-%H%M%S}.db"
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(safety)
        try:
            src.backup(dst)  # Includes anything still in the -wal file.
        finally:
            dst.close()
            src.close()
    try:
        for suffix in ("-wal", "-shm"):
            leftover = db_path.with_name(db_path.name + suffix)
            if leftover.exists():
                leftover.unlink()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(backup_path, db_path)
    except PermissionError:
        raise RestoreError(
            "The database is in use. Is the server still running? Stop it and try again"
            + (f" (the current data was saved as {safety.name})." if safety else ".")
        ) from None
    return safety


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("backup", type=Path)
    ap.add_argument("--db", type=Path, default=Path("data/life.db"))
    args = ap.parse_args(argv)
    try:
        safety = restore(args.db, args.backup, args.db.parent / "backups")
    except RestoreError as e:
        print(f"Restore stopped: {e}")
        return 1
    print(f"Restored {args.backup.name} to {args.db}.")
    if safety:
        print(f"The previous database was saved as {safety}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
