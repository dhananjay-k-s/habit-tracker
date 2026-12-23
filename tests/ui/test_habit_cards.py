"""Habit cards with a picture, the habit's colour, a Git-style grid and a big tick (plan 4.4a).

Each test module gets its own server (module-scoped fixture), so these can change data freely.
"""
from .conftest import TOKEN
from .test_web_page import api

LONG = "No phone for the first hour after waking up every single morning"


def open_page(b, server, hash_, width=1440, height=900, mobile=False):
    b.size(width, height, mobile=mobile)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#" + hash_)
    b.wait("document.querySelectorAll('.view:not([hidden]) .habit-card .gc').length > 0")
    b.errors.clear()


def card(b, name):
    return (f"[...document.querySelectorAll('.habit-card')]"
            f".find(c => c.querySelector('.hc-title').textContent === {name!r})")


def test_cards_show_picture_streak_and_a_grid_in_the_habits_colour(browser, server):
    b = browser
    api(server, "/log/workout", "POST")
    open_page(b, server, "today")
    c = card(b, "Workout")
    assert b.js(f"{c}.querySelector('.hc-pic img').getAttribute('src')") == "/static/pictures/flexed_biceps.png"
    assert b.js(f"{c}.querySelector('.hc-streak').textContent") == "1 day streak"
    # Done: the tick is filled with the habit's colour (orange), with a dark tick mark.
    assert b.js(f"getComputedStyle({c}.querySelector('.check')).backgroundColor") == "rgb(255, 122, 69)"
    # The grid: whole weeks only, Monday at the top, today outlined and done.
    n = b.js(f"{c}.querySelectorAll('.gc').length")
    weeks = b.js(f"Number(getComputedStyle({c}.querySelector('.hc-grid')).getPropertyValue('--weeks'))")
    assert 4 <= weeks <= 26 and n == (weeks - 1) * 7 + 1  # 2026-12-21 is a Monday: one cell in this week.
    assert b.js(f"{c}.querySelector('.gc.t').classList.contains('d')") is True
    label = b.js(f"{c}.querySelector('.hc-grid').getAttribute('aria-label')")
    assert label.startswith("Workout, last ") and "done on 1 of 1 planned days" in label
    assert b.errors == []


def test_the_grid_follows_the_card_width(browser, server):
    b = browser
    open_page(b, server, "habits", 402, 874, mobile=True)
    narrow = b.js("Number(getComputedStyle(document.querySelector('#habit-list .hc-grid')).getPropertyValue('--weeks'))")
    b.size(1440, 900)
    b.goto(server + "/#today")
    weeks = "Number(getComputedStyle(document.querySelector('#today-habits .hc-grid')).getPropertyValue('--weeks'))"
    b.wait(f"!document.getElementById('view-today').hidden && {weeks} >= 12")  # Desktop: two cards side by side.
    assert narrow >= 20  # Phone: one card across the screen.
    # Cells stay square and never spill out of the card.
    box = b.js("(() => { const g = document.querySelector('#today-habits .hc-grid'), c = g.closest('.habit-card');"
               " const a = g.getBoundingClientRect(), r = c.getBoundingClientRect(), cell = g.firstElementChild.getBoundingClientRect();"
               " return {right: a.right, cardRight: r.right, w: cell.width, h: cell.height}; })()")
    assert box["right"] <= box["cardRight"] and abs(box["w"] - box["h"]) < 0.5


def test_counted_habit_adds_one_and_can_take_one_off(browser, server):
    b = browser
    water = api(server, "/habits", "POST", {"name": "Drink water", "kind": "count", "target": 8})
    open_page(b, server, "today")
    c = card(b, "Drink water")
    assert b.js(f"{c}.querySelector('.count-sub')") is None  # Nothing to take off yet.
    assert b.js(f"{c}.querySelector('.count-add').getAttribute('aria-label')") == "Add one to Drink water: 0 of 8 so far"
    b.js(f"{c}.querySelector('.count-add').click()")
    b.wait(f"{c}?.querySelector('.hc-meta').textContent.includes('1 of 8')")
    b.js(f"{c}.querySelector('.count-sub').click()")
    b.wait(f"{c}?.querySelector('.hc-meta').textContent.includes('0 of 8')")
    assert [h for h in api(server, "/today")["habits"] if h["id"] == water["id"]][0]["count"] == 0
    assert b.errors == []


def test_a_long_name_never_widens_the_phone_page(browser, server):
    b = browser
    api(server, "/habits", "POST", {"name": LONG[:60], "kind": "check"})
    for width in (375, 402, 440, 502):
        open_page(b, server, "today", width, 900, mobile=True)
        assert b.js("document.documentElement.scrollWidth") == width, width
        b.goto(server + "/#habits")
        b.wait("document.querySelectorAll('#habit-list .gc').length > 0")
        assert b.js("document.documentElement.scrollWidth") == width, width


def test_habits_page_cards_tick_and_reorder_from_the_form(browser, server):
    b = browser
    open_page(b, server, "habits")
    names = lambda: b.js("[...document.querySelectorAll('#habit-list .hc-title')].map(t => t.textContent)")
    first = names()[0]
    assert b.js("document.getElementById('habits-sub').textContent").endswith("done today")
    # Ticking on the Habits page works like Today.
    b.js("document.querySelector('#habit-list .check[aria-pressed=false]').click()")
    b.wait("document.getElementById('toast').textContent.includes('done')")
    # The second habit moves up from its form; the cards follow.
    b.js("document.querySelectorAll('#habit-list .hc-title')[1].click()")
    b.wait("!document.getElementById('order-field').hidden && !document.getElementById('f-up').disabled")
    second = names()[1]
    b.js("document.getElementById('f-up').click()")
    b.wait(f"[...document.querySelectorAll('#habit-list .hc-title')].map(t => t.textContent)[0] === {second!r}")
    assert names()[1] == first
    # The selected habit's card is marked, and the Shortcut address waits under Advanced.
    assert b.js("document.querySelector('#habit-list .habit-card.selected .hc-title').textContent") == second
    assert b.js("document.getElementById('url-field').tagName") == "DETAILS"
    assert b.js("document.getElementById('url-field').open") is False
    # Only one + on the phone's Habits page: the tab bar's.
    b.size(402, 874, mobile=True)
    b.goto(server + "/#habits")
    b.wait("document.querySelectorAll('#habit-list .gc').length > 0")
    assert b.js("[...document.querySelectorAll('#view-habits a.btn.primary')].filter(a => a.offsetParent).length") == 0
    assert b.errors == []
