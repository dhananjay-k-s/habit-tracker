"""No personal detail in any tracked file (Phase 5b).

The details are listed in the git-ignored .env as LM_PRIVATE_WORDS (see .env.example).
Without that line (a fresh copy, or another computer) there is nothing to check.
"""
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BINARY = {".png", ".jpg", ".jpeg", ".webp", ".ico", ".pyc"}


def private_words() -> list[str]:
    env = ROOT / ".env"
    if not env.exists():
        return []
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        if line.startswith("LM_PRIVATE_WORDS="):
            return [w.strip() for w in line.split("=", 1)[1].split(",") if w.strip()]
    return []


def test_no_tracked_file_holds_a_personal_detail():
    words = private_words()
    if not words:
        pytest.skip("No LM_PRIVATE_WORDS in .env")
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split("\n")
    found = []
    for name in filter(None, files):
        path = ROOT / name
        if path.suffix.lower() in BINARY or not path.exists():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore").lower()
        found += [(name, w) for w in words if w.lower() in text]
    assert found == [], f"Personal details in tracked files: {found}"


def test_the_example_env_holds_only_made_up_values():
    example = (ROOT / ".env.example").read_text(encoding="utf-8").lower()
    for w in private_words():
        assert w.lower() not in example
    token = next((l.split("=", 1)[1] for l in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines()
                  if l.startswith("LM_TOKEN=")), "") if (ROOT / ".env").exists() else ""
    assert not token or token not in (ROOT / ".env.example").read_text(encoding="utf-8")
