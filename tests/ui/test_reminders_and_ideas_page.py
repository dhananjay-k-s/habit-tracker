"""Due times on tasks, the Apple Reminders sync state, and Future updates (D28, D29)."""
from .conftest import TOKEN
from .test_web_page import api


def start(b, server, hash_, mobile=False):
    b.size(402, 874, mobile=True) if mobile else b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#" + hash_)


def test_tasks_take_and_show_a_time(browser, server):
    b = browser
    start(b, server, "tasks")
    b.wait("!document.getElementById('view-tasks').hidden")
    b.errors.clear()
    b.js("document.getElementById('task-title').value = 'Dentist';"
         "document.getElementById('task-due').value = '2026-12-21';"
         "document.getElementById('task-time').value = '16:30';"
         "document.getElementById('task-form').requestSubmit()")
    b.wait("[...document.querySelectorAll('#task-groups .task-title')].some(e => e.textContent === 'Dentist')")
    t = [x for x in api(server, "/tasks") if x["title"] == "Dentist"][0]
    assert (t["due_day"], t["due_time"]) == ("2026-12-21", "16:30")
    label = b.js("[...document.querySelectorAll('#task-groups .task')].find(e => e.textContent.includes('Dentist'))"
                 ".querySelector('.due').textContent")
    assert label.startswith("Today 4:30") or label == "Today 16:30"
    # A time without a day is not kept.
    b.js("document.getElementById('task-title').value = 'No day';"
         "document.getElementById('task-time').value = '09:00';"
         "document.getElementById('task-form').requestSubmit()")
    b.wait("[...document.querySelectorAll('#task-groups .task-title')].some(e => e.textContent === 'No day')")
    assert [x for x in api(server, "/tasks") if x["title"] == "No day"][0]["due_time"] is None
    # Editing keeps and changes the time.
    b.js("[...document.querySelectorAll('#task-groups .task-body')].find(e => e.textContent.includes('Dentist')).click()")
    b.wait("!!document.querySelector('.task-edit input[type=time]')")
    assert b.js("document.querySelector('.task-edit input[type=time]').value") == "16:30"
    b.js("document.querySelector('.task-edit input[type=time]').value = '17:15';"
         "document.querySelector('.task-edit').requestSubmit()")
    b.wait("!document.querySelector('.task-edit')")
    assert [x for x in api(server, "/tasks") if x["title"] == "Dentist"][0]["due_time"] == "17:15"
    assert b.errors == []


def test_phone_sheet_offers_a_time_only_with_a_day(browser, server):
    b = browser
    start(b, server, "today", mobile=True)
    b.wait("document.querySelectorAll('#today-habits .habit-card').length > 0")
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    assert b.js("document.getElementById('add-time-row').hidden") is False  # Today is chosen.
    b.js("document.querySelector('input[name=add-when][value=none]').click()")
    assert b.js("document.getElementById('add-time-row').hidden") is True
    b.js("document.querySelector('input[name=add-when][value=tomorrow]').click()")
    b.js("document.getElementById('add-title').value = 'Call the bank';"
         "document.getElementById('add-time').value = '11:00';"
         "document.getElementById('add-form').requestSubmit()")
    b.wait("!document.getElementById('add-sheet').open")
    t = [x for x in api(server, "/tasks") if x["title"] == "Call the bank"][0]
    assert (t["due_day"], t["due_time"]) == ("2026-12-22", "11:00")


def test_settings_says_how_the_reminders_sync_stands(browser, server):
    b = browser
    api(server, "/tasks", "POST", {"title": "Waiting for the phone"})
    start(b, server, "settings")
    b.wait("!!document.querySelector('#s-sync .sync-line')")
    text = b.js("document.getElementById('s-sync').textContent")
    assert "Not synced yet" in text and "waiting for the phone's next sync" in text
    api(server, "/reminders/sync", "POST", {"reminders": [{"id": "X1", "title": "From the phone"}], "complete": False})
    b.goto("about:blank")
    b.goto(server + "/#settings")
    b.wait("document.getElementById('s-sync').textContent.includes('Last synced today')")
    assert "From Reminders: 1 new." in b.js("document.getElementById('s-sync').textContent")
    api(server, "/reminders/sync", "POST", {"error": "Couldn't read Reminders: denied"})
    b.goto("about:blank")
    b.goto(server + "/#settings")
    b.wait("document.getElementById('s-sync').classList.contains('warn')")
    text = b.js("document.getElementById('s-sync').textContent")
    assert "couldn't read Reminders" in text and "Last synced today" in text


def test_future_updates_list(browser, server):
    b = browser
    start(b, server, "settings", mobile=True)
    b.wait("!document.getElementById('idea-empty').hidden")
    b.errors.clear()
    for text in ("Weekly summary", "Dark widget option"):
        b.js(f"document.getElementById('idea-text').value = {text!r}; document.getElementById('idea-form').requestSubmit()")
        b.wait(f"[...document.querySelectorAll('.idea-text')].some(e => e.textContent === {text!r})")
    assert b.js("document.getElementById('idea-empty').hidden") is True
    assert b.js("document.activeElement.id") == "idea-text"  # Ready for the next one.
    # Tick the first: it moves below the open one, struck through.
    b.js("document.querySelector('.idea .task-check').click()")
    b.wait("document.querySelector('.idea:last-child').classList.contains('done')")
    assert b.js("[...document.querySelectorAll('.idea-text')].map(e => e.textContent)") == ["Dark widget option", "Weekly summary"]
    # Edit in place.
    b.js("document.querySelector('.idea-edit').click()")
    b.js("const i = document.querySelector('.idea-input'); i.value = 'Dark widget background';"
         "i.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', bubbles: true}))")
    b.wait("[...document.querySelectorAll('.idea-text')].some(e => e.textContent === 'Dark widget background')")
    # Delete, then Undo.
    b.js("document.querySelector('.idea .danger-text').click()")
    b.wait("document.querySelectorAll('.idea').length === 1")
    b.js("document.querySelector('#toast button').click()")
    b.wait("document.querySelectorAll('.idea').length === 2")
    assert sorted(x["text"] for x in api(server, "/ideas")) == ["Dark widget background", "Weekly summary"]
    sideways = b.js("document.documentElement.scrollWidth - innerWidth")
    assert sideways <= 0
    assert b.errors == []
