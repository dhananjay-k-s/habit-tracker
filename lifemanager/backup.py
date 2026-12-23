"""Daily SQLite backups with a retention limit."""

import shutil
import sqlite3
from datetime import date
from pathlib import Path


def backup_now(db_path: Path, backup_dir: Path, keep: int, today: date | None = None,
               force: bool = False) -> Path | None:
    """Copy the database to backup_dir/life-YYYY-MM-DD.db once a day; keep the newest `keep`."""
    if not db_path.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    target = backup_dir / f"life-{(today or date.today()).isoformat()}.db"
    made = None
    if force or not target.exists():
        src = sqlite3.connect(db_path)
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)  # Consistent copy even while the server writes.
        finally:
            dst.close()
            src.close()
        made = target
    _prune(backup_dir, keep)
    return made


def _prune(folder: Path, keep: int) -> None:
    for old in sorted(folder.glob("life-*.db"), reverse=True)[keep:]:
        old.unlink()


class CopyFolderMissing(Exception):
    """The off-laptop folder isn't there (USB drive unplugged, OneDrive not set up)."""


def copy_backups(backup_dir: Path, copy_dir: Path, keep: int) -> list[Path]:
    """Copy daily backups that the off-laptop folder doesn't have yet (plan 4.2f, 3.4),
    newest `keep` only, and keep the newest `keep` there. The folder is never created:
    a missing drive must not turn into a folder on the laptop."""
    if not copy_dir.is_dir():
        raise CopyFolderMissing(f"Backup copy folder not found: {copy_dir}")
    copied = []
    for src in sorted(backup_dir.glob("life-*.db"), reverse=True)[:keep]:
        dst = copy_dir / src.name
        # copy2 keeps the modified time, so a backup redone the same day (scripts\backup-now.ps1)
        # differs in time even when SQLite's page-sized file keeps the same size.
        if dst.exists() and (dst.stat().st_size, dst.stat().st_mtime_ns) == (src.stat().st_size, src.stat().st_mtime_ns):
            continue
        part = dst.with_name(dst.name + ".part")  # Sync tools never see half a file under the real name.
        shutil.copy2(src, part)
        part.replace(dst)
        copied.append(dst)
    _prune(copy_dir, keep)
    return copied
