"""The known display faults from plan 4.4f (the others are tested in test_habit_cards.py)."""
from .conftest import TOKEN
from .test_web_page import api


def start(b, server, hash_, mobile=True):
    b.size(402, 874, mobile=True) if mobile else b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#" + hash_)


def test_phone_add_sheet_takes_a_date_and_notes(browser, server):
    b = browser
    start(b, server, "today")
    b.wait("document.querySelectorAll('#today-habits .habit-card').length > 0")
    b.errors.clear()
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    assert b.js("document.getElementById('add-date-row').hidden") is True
    b.js("document.querySelector('input[name=add-when][value=date]').click()")
    assert b.js("document.getElementById('add-date-row').hidden") is False
    assert b.js("document.getElementById('add-date').value") == "2026-12-23"  # Suggests the day after tomorrow.
    b.js("document.getElementById('add-date').value = ''; document.getElementById('add-title').value = 'Renew passport';"
         "document.getElementById('add-form').requestSubmit()")
    assert b.js("document.getElementById('add-error').textContent") == "Pick a date, or choose Anytime."
    b.js("document.getElementById('add-date').value = '2027-01-15';"
         "document.getElementById('add-notes').value = 'Photos and old passport';"
         "document.getElementById('add-form').requestSubmit()")
    b.wait("!document.getElementById('add-sheet').open")
    t = [x for x in api(server, "/tasks") if x["title"] == "Renew passport"][0]
    assert (t["due_day"], t["notes"]) == ("2027-01-15", "Photos and old passport")
    assert "Task added for" in b.js("document.getElementById('toast').textContent")
    # Both rows under the form are the full width of the sheet (the button one used to be narrower).
    widths = b.js("[...document.querySelectorAll('#add-sheet .sheet-alt')].map(r => Math.round(r.getBoundingClientRect().width))")
    assert len(set(widths)) == 1
    # Opening it again starts clean.
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    assert b.js("document.getElementById('add-date-row').hidden") is True
    assert b.js("document.getElementById('add-notes').value") == ""
    b.js("document.getElementById('add-sheet').close()")
    assert b.errors == []


def test_opening_habits_does_not_pile_up_reminder_listeners(browser, server):
    b = browser
    start(b, server, "today", mobile=False)
    b.wait("document.querySelectorAll('#today-habits .habit-card').length > 0")
    b.js("(() => { const s = document.getElementById('f-remind-on'); window.added = 0;"
         " const add = s.addEventListener; s.addEventListener = function (...a) { window.added++; return add.apply(this, a); }; })()")
    names = {h["id"]: h["name"] for h in api(server, "/habits")}
    for hid in (1, 2, 3, 1, 2):
        b.goto(server + f"/#habits/{hid}")
        b.wait(f"!document.getElementById('detail-body').hidden && document.getElementById('f-name').value === {names[hid]!r}")
    assert b.js("window.added") == 0
    b.js("document.getElementById('f-remind-on').click()")
    assert b.js("document.getElementById('f-remind').disabled") is False
    b.js("document.getElementById('f-remind-on').click()")
    assert b.js("document.getElementById('f-remind').disabled") is True


def test_tasks_badge_shows_whichever_page_opens_first(browser, server):
    b = browser
    api(server, "/tasks", "POST", {"title": "Due today", "due_day": "2026-12-21"})
    due = api(server, "/widget/today")["tasks_due"]
    for page in ("habits", "money", "settings"):
        b.size(1440, 900)
        b.goto("about:blank")
        b.goto(server + "/#" + page)
        b.wait("!document.getElementById('nav-badge').hidden")
        assert b.js("document.getElementById('nav-badge-n').textContent") == str(due), page
