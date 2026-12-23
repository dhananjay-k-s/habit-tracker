"""Connecting the widget script (Phase 5b): the laptop's address and the token live in the
iPhone's Keychain, not in the script, so the copy in this repository holds nothing personal
and new versions can be pasted over the old one with no editing."""
import re
from pathlib import Path

from tests.test_widget_grid import grid_reply
from tests.test_widget_script import run

SCRIPT = Path(__file__).parents[1] / "iphone/today-widget.js"
KEYS = {"life-manager-server": "https://laptop.local:8443", "life-manager-token": "test-token"}


def test_the_copy_in_the_repository_holds_no_address_or_token():
    lines = SCRIPT.read_text(encoding="utf-8").splitlines()
    assert lines[6].startswith('const SERVER_HERE = "PASTE_SERVER_HERE";')
    assert lines[7].startswith('const TOKEN_HERE = "PASTE_TOKEN_HERE";')
    assert not re.search(r"https://[a-z0-9-]+\.local:8443", SCRIPT.read_text(encoding="utf-8").replace("your-laptop", ""))


def test_not_set_up_the_widget_says_how_and_asks_nothing(tmp_path):
    r = run(tmp_path, body=grid_reply(), keychain={})
    assert r["calls"] == [] and r["alerts"] == []
    assert "Run this script once in Scriptable to connect" in r["texts"]


def test_first_run_in_the_app_asks_once_and_remembers(tmp_path):
    r = run(tmp_path, body=grid_reply(), keychain={}, inWidget=False,
            typed=[["https://laptop.local:8443/ ", " test-token "]])
    ask = r["alerts"][0]
    assert ask["title"] == "Connect to Life Manager"
    assert [f["secure"] for f in ask["fields"]] == [False, True]  # The token is typed hidden.
    assert r["keychain"] == KEYS  # Trailing slash and spaces trimmed.
    assert r["calls"][0]["path"].startswith("/widget/today")
    assert r["requests"][0].startswith("https://laptop.local:8443/api/v1/")


def test_a_bad_address_is_not_saved(tmp_path):
    r = run(tmp_path, body=grid_reply(), keychain={}, inWidget=False, typed=[["laptop.local", "test-token"]])
    assert r["keychain"] == {} and r["calls"] == []
    assert r["alerts"][1]["title"] == "Not saved"


def test_cancel_leaves_it_unset(tmp_path):
    r = run(tmp_path, body=grid_reply(), keychain={}, inWidget=False, choices=[1])
    assert r["keychain"] == {} and r["calls"] == []


def test_values_filled_in_at_the_top_are_saved_too(tmp_path):
    src = SCRIPT.read_text(encoding="utf-8").replace('"PASTE_SERVER_HERE";', '"https://laptop.local:8443";', 1) \
        .replace('"PASTE_TOKEN_HERE";', '"test-token";', 1)
    copy = tmp_path / "filled.js"
    copy.write_text(src, encoding="utf-8")
    r = run(tmp_path, body=grid_reply(), keychain={}, script=str(copy))
    assert r["keychain"] == KEYS and r["calls"]


def test_a_refused_token_can_be_put_right_in_the_app(tmp_path):
    r = run(tmp_path, body=grid_reply(), status=401, inWidget=False, typed=[["https://laptop.local:8443", "new-token"]],
            cache=grid_reply())
    assert "didn't accept the token" in r["alerts"][0]["message"]
    assert r["keychain"]["life-manager-token"] == "new-token"


def test_a_tap_before_setup_says_what_to_do(tmp_path):
    r = run(tmp_path, body=grid_reply(), keychain={}, inWidget=False, inApp=True, query={"sync": "1"}, choices=[1, 0])
    assert r["alerts"][-1]["message"].startswith("This script isn't connected yet")
