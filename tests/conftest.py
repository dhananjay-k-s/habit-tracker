import sys
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from lifemanager.config import Settings  # noqa: E402
from lifemanager.main import create_app  # noqa: E402

AUTH = {"Authorization": "Bearer test-token"}


class Clock:
    """A clock the tests can move. Starts Monday 2026-12-21 10:00."""

    def __init__(self):
        self.now = datetime(2026, 12, 21, 10, 0)

    def __call__(self):
        return self.now


@pytest.fixture()
def clock():
    return Clock()


@pytest.fixture()
def settings(tmp_path):
    return Settings(token="test-token", db_path=tmp_path / "life.db",
                    backup_dir=tmp_path / "backups")


@pytest.fixture()
def client(settings, clock):
    return TestClient(create_app(settings, clock=clock), headers=AUTH)
