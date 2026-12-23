"""Tick animation and streak celebrations (plan 4.4d). Today is Mon 21 Dec 2026."""
from datetime import date, timedelta

from .conftest import TOKEN
from .test_web_page import api


def streak_habit(server, name, days):
    h = api(server, "/habits", "POST", {"name": name, "kind": "check"})
    for d in range(1, days + 1):
        api(server, f"/habits/{h['id']}/log/{date(2026, 12, 21) - timedelta(days=d)}", "PUT", {"count": 1})
    return h


def open_today(b, server, calm=False):
    b.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-reduced-motion", "value": "reduce" if calm else ""}]})
    b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#today")
    b.wait("document.querySelectorAll('#today-habits .habit-card').length > 0")
    b.errors.clear()


def tick(b, name):
    b.js(f"[...document.querySelectorAll('#today-habits .habit-card')].find(c => c.querySelector('.hc-title')"
         f".textContent === {name!r}).querySelector('.check').click()")


def test_the_tick_pops_in_under_400ms(browser, server):
    b = browser
    open_today(b, server)
    tick(b, "Workout")
    b.wait("!!document.querySelector('#today-habits .check.pop[aria-pressed=true]')")
    ms = b.js("parseFloat(getComputedStyle(document.querySelector('.check.pop')).animationDuration) * 1000")
    assert 0 < ms < 400
    assert b.js("document.querySelector('#today-habits .gc.t.pop') !== null")  # Today's square pops too.
    assert b.js("document.getElementById('celebrate')") is None  # 1 day: nothing to celebrate.
    tick(b, "Workout")  # Undo: no pop.
    b.wait("!document.querySelector('#today-habits .check.pop')")
    assert b.errors == []


def test_seven_days_in_a_row_is_celebrated(browser, server):
    b = browser
    streak_habit(server, "Stretch", 6)
    open_today(b, server)
    tick(b, "Stretch")
    b.wait("!!document.getElementById('celebrate')")
    text = b.js("document.getElementById('celebrate').textContent")
    assert "A week in a row!" in text and "Stretch: 7 days without a miss." in text
    assert b.js("document.getElementById('celebrate').getAttribute('role')") == "status"
    assert b.js("document.querySelectorAll('#celebrate .confetti').length") > 10
    b.screenshot("celebrate-7")
    b.js("document.getElementById('celebrate').click()")  # Tap to close.
    assert b.js("document.getElementById('celebrate')") is None
    assert b.errors == []


def test_reduce_motion_keeps_the_message_without_movement(browser, server):
    b = browser
    streak_habit(server, "Journal", 29)
    open_today(b, server, calm=True)
    tick(b, "Journal")
    b.wait("!!document.getElementById('celebrate')")
    assert "30 days in a row!" in b.js("document.getElementById('celebrate').textContent")
    assert b.js("document.querySelectorAll('#celebrate .confetti').length") == 0
    assert b.js("getComputedStyle(document.querySelector('.check[aria-pressed=true]')).animationName") == "none"
    b.send("Emulation.setEmulatedMedia", {"features": []})
    assert b.errors == []
