"""Settings, read from environment variables. Nothing secret lives in code."""

import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    token: str = ""
    db_path: Path = Path("data/life.db")
    backup_dir: Path = Path("data/backups")
    backup_keep: int = 14
    backup_check_seconds: float = 3600  # How often a running server checks for today's backup.
    backup_copy_dir: Path | None = None  # Optional folder off the laptop (USB or OneDrive), 4.2f.
    day_starts_at_hour: int = 4
    seed_demo_habits: bool = True

    @classmethod
    def from_env(cls) -> "Settings":
        db_path = Path(os.environ.get("LM_DB_PATH", "data/life.db"))
        return cls(
            token=os.environ.get("LM_TOKEN", "").strip(),
            db_path=db_path,
            backup_dir=Path(os.environ.get("LM_BACKUP_DIR", str(db_path.parent / "backups"))),
            backup_keep=int(os.environ.get("LM_BACKUP_KEEP", "14")),
            backup_check_seconds=float(os.environ.get("LM_BACKUP_CHECK_SECONDS", "3600")),
            backup_copy_dir=Path(v) if (v := os.environ.get("LM_BACKUP_COPY_DIR", "").strip()) else None,
            day_starts_at_hour=int(os.environ.get("LM_DAY_STARTS_AT_HOUR", "4")),
        )


def load_dotenv(path: Path) -> None:
    """Load KEY=VALUE lines into os.environ without overriding existing values."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())
