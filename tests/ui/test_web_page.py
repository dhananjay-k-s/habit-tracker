"""End-to-end checks of the web page in headless Chrome (plan 2.11)."""

import json
import urllib.request

from .conftest import TOKEN


def api(server, path, method="GET", body=None):
    headers = {"Authorization": f"Bearer {TOKEN}"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    req = urllib.request.Request(server + "/api/v1" + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req) as r:
        return json.load(r)


def visible(b, element_id):
    return b.js(f"(() => {{ const e = document.getElementById('{element_id}');"
                f" return !!e && !e.hidden && e.getClientRects().length > 0; }})()")


def test_sign_in_rejects_a_wrong_token_then_accepts_the_right_one(browser, server):
    browser.size(1440, 900)
    browser.goto(server + "/")
    browser.js("localStorage.clear()")
    browser.goto(server + "/")
    browser.wait("!document.getElementById('login').hidden")
    assert not visible(browser, "app")

    browser.js("document.getElementById('token-input').value = 'wrong';"
               "document.getElementById('login-form').requestSubmit()")
    browser.wait("!document.getElementById('login-error').hidden")
    assert "wasn't accepted" in browser.js("document.getElementById('login-error').textContent")
    assert browser.js("localStorage.getItem('lm_token')") is None
    browser.errors.clear()  # Chrome logs the deliberate 401 above as a failed request.

    browser.js(f"document.getElementById('token-input').value = '{TOKEN}';"
               "document.getElementById('login-form').requestSubmit()")
    browser.wait("!document.getElementById('app').hidden && !document.getElementById('view-today').hidden")
    assert browser.js("document.querySelectorAll('.habit-card').length") == 3
    browser.screenshot("desktop-today")
    assert browser.errors == []


def test_ticking_a_habit_saves_it_and_offers_undo(signed_in, server):
    b = signed_in
    b.js("document.querySelector('.check[aria-pressed=false]').click()")
    b.wait("document.querySelectorAll('.check[aria-pressed=true]').length === 1")
    assert "done" in b.wait("document.getElementById('toast').classList.contains('show')"
                            " && document.getElementById('toast').textContent")
    assert sum(a["done"] for a in api(server, "/widget/today")["activities"]) == 1
    assert b.js("document.getElementById('hero-sub').textContent") == "1 of 3 habits done. Keep going."

    b.js("document.querySelector('#toast .toast-btn').click()")  # Undo.
    b.wait("document.querySelectorAll('.check[aria-pressed=true]').length === 0")
    assert sum(a["done"] for a in api(server, "/widget/today")["activities"]) == 0
    assert b.errors == []


def test_adding_a_task_for_today(signed_in, server):
    b = signed_in
    b.js("document.getElementById('quick-task-title').value = 'Buy milk';"
         "document.getElementById('quick-task').requestSubmit()")
    b.wait("[...document.querySelectorAll('#today-tasks .task-title')].some(t => t.textContent === 'Buy milk')")
    tasks = api(server, "/tasks")
    assert [t["title"] for t in tasks] == ["Buy milk"] and tasks[0]["due_day"] == "2026-12-21"
    assert b.js("document.getElementById('nav-badge-n').textContent") == "1"

    b.js("[...document.querySelectorAll('#today-tasks .task')].find(t => t.textContent.includes('Buy milk'))"
         ".querySelector('.task-check').click()")
    b.wait("document.querySelectorAll('#today-tasks .task.done').length === 1"
           " || ![...document.querySelectorAll('#today-tasks .task-title')].some(t => t.textContent === 'Buy milk')")
    assert api(server, "/tasks?status=done")[0]["title"] == "Buy milk"
    assert b.errors == []


def test_desktop_layout_has_a_sidebar_and_side_by_side_habit_detail(signed_in, server):
    b = signed_in
    nav = b.js("(() => { const r = document.querySelector('.nav').getBoundingClientRect();"
               " return {left: r.left, top: r.top, width: r.width, height: r.height}; })()")
    # Floating glass sidebar: inset from the edges, full height, narrow.
    assert 0 < nav["left"] <= 16 and 0 < nav["top"] <= 16 and nav["width"] < 300 and nav["height"] >= 860
    b.goto(server + "/#habits")
    b.wait("location.hash.startsWith('#habits/')")  # Desktop selects the first habit.
    b.wait("!document.getElementById('detail-body').hidden && document.querySelectorAll('#heatmap .cell').length > 70")
    list_r = b.js("document.querySelector('.list-col').getBoundingClientRect().right")
    detail_l = b.js("document.getElementById('habit-detail').getBoundingClientRect().left")
    assert detail_l > list_r  # Side by side.
    b.screenshot("desktop-habits")
    assert b.errors == []


def test_mobile_layout_has_a_bottom_tab_bar_and_a_full_screen_habit_sheet(browser, server):
    b = browser
    b.size(390, 844, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#today")
    b.wait("document.querySelectorAll('.habit-card').length > 0")
    b.errors.clear()
    nav = b.js("(() => { const r = document.querySelector('.nav').getBoundingClientRect();"
               " const a = document.getElementById('nav-add').getBoundingClientRect();"
               " return {left: r.left, right: r.right, bottom: r.bottom, top: r.top, addLeft: a.left, addRight: a.right,"
               " addW: a.width, addBottom: a.bottom}; })()")
    # Floating tab bar near the bottom, with the gold + button beside it, all on screen.
    assert nav["left"] > 0 and nav["top"] > 700 and 800 < nav["bottom"] < 844
    assert nav["addLeft"] > nav["right"] and nav["addRight"] < 390 and nav["addW"] >= 48
    b.screenshot("mobile-today")

    b.goto(server + "/#habits")
    b.wait("document.querySelectorAll('#habit-list .habit-card').length === 3")
    assert b.js("location.hash") == "#habits"  # Mobile doesn't auto-select.
    b.js("document.querySelector('#habit-list .hc-title').click()")
    b.wait("document.getElementById('habit-detail').classList.contains('open')")
    b.wait("document.querySelectorAll('#heatmap .cell').length > 70")
    b.wait("document.getElementById('habit-detail').getBoundingClientRect().left === 0")  # Slide-in done.
    sheet = b.js("(() => { const r = document.getElementById('habit-detail').getBoundingClientRect();"
                 " return {left: r.left, top: r.top, width: r.width}; })()")
    assert sheet["width"] == 390 and sheet["top"] == 0
    b.screenshot("mobile-habit-sheet")
    b.js("document.querySelector('#habit-detail .back').click()")
    b.wait("!document.getElementById('habit-detail').classList.contains('open')")
    assert b.errors == []


def test_add_sheet_adds_a_task_for_tomorrow_on_mobile(browser, server):
    b = browser
    b.size(390, 844, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#today")
    b.wait("document.querySelectorAll('.habit-card').length > 0")
    b.errors.clear()
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    b.wait("Math.abs(document.getElementById('add-sheet').getBoundingClientRect().bottom - 844) < 2")  # Slide-up done.
    sheet = b.js("(() => { const r = document.getElementById('add-sheet').getBoundingClientRect();"
                 " return {bottom: r.bottom, width: r.width}; })()")
    assert sheet["width"] == 390 and abs(sheet["bottom"] - 844) < 2  # A bottom sheet.
    b.js("document.getElementById('add-title').value = 'Call the bank';"
         "document.querySelector('input[name=add-when][value=tomorrow]').click();"
         "document.getElementById('add-form').requestSubmit()")
    b.wait("!document.getElementById('add-sheet').open")
    task = [t for t in api(server, "/tasks") if t["title"] == "Call the bank"][0]
    assert task["due_day"] == "2026-12-22"
    # "New habit" in the sheet goes to the habit form and closes the sheet.
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    b.js("document.getElementById('add-habit').click()")
    b.wait("location.hash === '#habits/new' && !document.getElementById('add-sheet').open")
    assert b.errors == []


def test_all_done_lights_up_the_summary(signed_in, server):
    b = signed_in
    assert not b.js("document.getElementById('hero').classList.contains('all-done')")
    for _ in range(3):
        n = b.js("document.querySelectorAll('.habit-card .check[aria-pressed=true]').length")
        b.js("document.querySelector('.habit-card .check[aria-pressed=false]').click()")
        b.wait(f"document.querySelectorAll('.habit-card .check[aria-pressed=true]').length === {n + 1}")
    b.wait("document.getElementById('hero').classList.contains('all-done')")
    # The banner changes (4.4b): its own heading and line.
    assert b.js("document.getElementById('greeting').textContent") == "All done today"
    assert b.js("document.getElementById('hero-sub').textContent") == "All 3 habits done. Well done."
    # The gold edge fades in over 0.6 s.
    b.wait("getComputedStyle(document.getElementById('hero')).borderTopColor !=="
           " getComputedStyle(document.querySelector('.spend-card')).borderTopColor")
    b.screenshot("desktop-all-done")
    for _ in range(3):  # Leave the shared server as it was.
        b.js("document.querySelector('.habit-card .check[aria-pressed=true]').click()")
        b.wait("!document.getElementById('hero').classList.contains('all-done')")
    assert b.js("document.getElementById('greeting').textContent").startswith("Good ")
    assert b.errors == []


def test_tab_bar_comes_back_after_leaving_a_habit_sheet_directly(browser, server):
    b = browser
    b.size(390, 844, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#habits/1")
    b.wait("document.getElementById('habit-detail').classList.contains('open')")
    b.js("location.hash = '#today'")  # e.g. the back gesture to Today
    b.wait("!document.getElementById('view-today').hidden")
    assert b.js("getComputedStyle(document.querySelector('.nav')).display") != "none"
    assert b.js("getComputedStyle(document.getElementById('nav-add')).display") != "none"


def test_setting_and_clearing_a_reminder_in_the_habit_form(signed_in, server):
    b = signed_in
    b.goto(server + "/#habits/2")
    b.wait("!document.getElementById('detail-body').hidden && document.getElementById('f-name').value === 'Reading'")
    assert b.js("document.getElementById('f-remind').disabled") is True
    b.js("document.getElementById('f-remind-on').click()")
    assert b.js("document.getElementById('f-remind').disabled") is False
    b.js("const t = document.getElementById('f-remind'); t.value = '21:15';"
         "document.getElementById('habit-form').requestSubmit()")
    b.wait("[...document.querySelectorAll('#habit-list .remind')].some(r => r.textContent === '21:15')")
    assert [h["remind_at"] for h in api(server, "/habits") if h["slug"] == "reading"] == ["21:15"]

    b.goto(server + "/#today")  # The card shows the bell and time.
    b.wait("[...document.querySelectorAll('.habit-card .remind')].some(r => r.textContent === '21:15')")

    b.goto(server + "/#habits/2")
    b.wait("document.getElementById('f-remind-on').checked")
    b.js("document.getElementById('f-remind-on').click(); document.getElementById('habit-form').requestSubmit()")
    b.wait("document.querySelectorAll('#habit-list .habit-card').length === 3 && !document.querySelector('#habit-list .remind')")
    assert [h["remind_at"] for h in api(server, "/habits") if h["slug"] == "reading"] == [None]
    assert b.errors == []


SHOWN_PHOTO = ("(() => { const l = document.querySelector('.bg-photo.show');"
               " return l ? getComputedStyle(l).backgroundImage : ''; })()")


def test_each_page_has_its_photo_in_the_right_crop(browser, server):
    b = browser
    b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    hour = b.js("new Date().getHours()")
    today = "morning" if 4 <= hour < 12 else "afternoon" if hour < 17 and hour >= 12 else "evening" if 17 <= hour < 20 else "night"
    for hash_, name in (("#today", today), ("#habits", "habits"), ("#tasks", "tasks")):
        b.goto(server + "/" + hash_)
        b.wait(f"({SHOWN_PHOTO}).includes('/static/bg/{name}-desktop.webp')", timeout=15)
        assert b.js("document.getElementById('bg').classList.contains('has-photo')")
    b.size(402, 874, mobile=True)  # Crossing the breakpoint switches to the phone crop.
    b.wait(f"({SHOWN_PHOTO}).includes('/static/bg/tasks-phone.webp')", timeout=15)
    assert b.errors == []


def test_missing_photo_leaves_the_plain_background(browser, server):
    b = browser
    b.size(1440, 900)
    b.send("Network.enable")
    b.send("Network.setBlockedURLs", {"urls": ["*/static/bg/*"]})
    try:
        b.goto(server + "/")
        b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
        b.goto(server + "/#tasks")
        b.wait("document.querySelectorAll('#view-tasks:not([hidden])').length === 1")
        import time; time.sleep(0.5)
        assert not b.js("document.getElementById('bg').classList.contains('has-photo')")
        assert b.js("getComputedStyle(document.getElementById('bg')).backgroundColor") != "rgba(0, 0, 0, 0)"
    finally:
        b.send("Network.setBlockedURLs", {"urls": []})
        b.errors.clear()  # The blocked requests are logged as failures on purpose.
    # Once the photo can load again, the same page tries again (the minute timer or a
    # route change calls setBackground) instead of staying plain until a reload.
    b.send("Network.setCacheDisabled", {"cacheDisabled": True})
    b.js("window.dispatchEvent(new HashChangeEvent('hashchange'))")
    b.wait(f"({SHOWN_PHOTO}).includes('/static/bg/tasks-desktop.webp')", timeout=15)
    b.send("Network.setCacheDisabled", {"cacheDisabled": False})
