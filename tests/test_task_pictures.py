"""Task pictures from words in the title (plan 4.4c). Runs app.js's rules in Node."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).parents[1] / "lifemanager" / "static" / "app.js"
NODE = shutil.which("node")


def pictures(titles):
    src = APP.read_text(encoding="utf-8")
    rules = src[src.index("const TASK_PICTURES"):src.index("function taskItem")]
    code = rules + f";console.log(JSON.stringify({json.dumps(titles)}.map(taskPicture)))"
    out = subprocess.run([NODE, "-e", code], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr
    return dict(zip(titles, json.loads(out.stdout)))


pytestmark = pytest.mark.skipif(not NODE, reason="Node is not installed")


def test_the_mockup_tasks_get_their_pictures():
    assert pictures(["Pay electricity bill", "Submit project report", "Buy groceries", "Call the dentist",
                     "Renew vehicle insurance", "Buy a birthday gift", "Read system design chapter"]) == {
        "Pay electricity bill": "light_bulb", "Submit project report": "bookmark_tabs",
        "Buy groceries": "shopping_cart", "Call the dentist": "pill", "Renew vehicle insurance": "automobile",
        "Buy a birthday gift": "wrapped_gift", "Read system design chapter": "open_book"}


def test_only_whole_words_match():
    # "car" isn't "card", "work" isn't "workout", "order" isn't "ordinary".
    got = pictures(["Workout plan", "Cards for Diwali", "Ordinary thing", "Scary film night", "Carpool"])
    assert got["Workout plan"] == got["Cards for Diwali"] == got["Ordinary thing"] == got["Carpool"] == "bookmark_tabs"
    assert got["Scary film night"] == "clapper_board"


def test_plurals_stems_and_order():
    got = pictures(["Pay the bills", "Book the train tickets", "Pay rent", "Pay credit card", "Celebration dinner",
                    "Weekly groceries", "BUY MILK"])
    assert got == {"Pay the bills": "light_bulb", "Book the train tickets": "oncoming_bus", "Pay rent": "house",
                   "Pay credit card": "coin", "Celebration dinner": "pot_of_food", "Weekly groceries": "shopping_cart",
                   "BUY MILK": "shopping_cart"}


def test_every_picture_named_exists():
    src = APP.read_text(encoding="utf-8")
    rules = src[src.index("const TASK_PICTURES"):src.index("function taskItem")]
    import re
    names = set(re.findall(r'\["(\w+)", "', rules)) | {"bookmark_tabs"}
    folder = APP.parent / "pictures"
    assert all((folder / f"{n}.png").exists() for n in names), names
