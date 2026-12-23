"""Empty pages get a picture, one sentence and one button; no blank panels (plan 4.4e)."""
from .conftest import TOKEN
from .test_web_page import api


def empty_parts(b, box_id):
    return b.js(f"(() => {{ const e = document.getElementById('{box_id}');"
                " return {shown: !e.hidden && e.offsetParent !== null, pics: e.querySelectorAll('img.empty-pic').length,"
                " text: e.querySelector('p')?.textContent, buttons: [...e.querySelectorAll('a.btn, button.btn')].map(x => x.textContent)}; })()")


def test_with_nothing_at_all_every_page_says_what_to_do(browser, server):
    b = browser
    for h in api(server, "/habits"):
        api(server, f"/habits/{h['id']}", "PATCH", {"archived": True})
    b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#today")
    b.wait("!document.getElementById('today-empty').hidden")
    b.errors.clear()
    assert empty_parts(b, "today-empty") == {"shown": True, "pics": 1, "buttons": ["Add a habit"],
                                             "text": "Start with one small thing you want to do every day."}
    assert empty_parts(b, "tasks-empty") == {"shown": True, "pics": 1, "buttons": ["Add a task"],
                                             "text": "Nothing to do today. All clear."}
    b.js("document.querySelector('#tasks-empty button').click()")
    assert b.js("document.activeElement.id") == "quick-task-title"

    b.goto(server + "/#habits")
    b.wait("!document.getElementById('habits-empty').hidden")
    assert empty_parts(b, "habits-empty")["buttons"] == ["Add a habit"]
    assert b.js("document.getElementById('habit-detail').hidden") is True  # No blank panel beside it.
    b.js("document.querySelector('#habits-empty a').click()")
    b.wait("location.hash === '#habits/new' && !document.getElementById('habit-detail').hidden")

    b.goto(server + "/#tasks")
    b.wait("!document.getElementById('tasks-page-empty').hidden")
    assert empty_parts(b, "tasks-page-empty") == {"shown": True, "pics": 1, "buttons": ["Add a task"],
                                                  "text": "No open tasks. You're all caught up."}
    b.js("document.querySelector('#tasks-page-empty button').click()")
    assert b.js("document.activeElement.id") == "task-title"
    b.js("document.querySelector('input[name=tfilter][value=done]').click()")
    b.wait("document.querySelector('#tasks-page-empty p')?.textContent === 'Tasks you complete show up here.'")
    b.js("document.querySelector('#tasks-page-empty button').click()")
    b.wait("document.querySelector('input[name=tfilter][value=open]').checked")

    b.goto(server + "/#money")
    b.wait("!document.getElementById('m-empty').hidden")
    assert b.js("document.querySelectorAll('#m-empty img').length") == 1
    assert b.js("[...document.querySelectorAll('#m-empty button')].map(x => x.textContent)") == ["Add an entry"]
    assert b.errors == []


def test_a_rest_day_says_so_on_today(browser, server):
    b = browser
    api(server, "/habits", "POST", {"name": "Long run", "kind": "check", "days": ["sun"]})  # Today is a Monday.
    b.size(402, 874, mobile=True)
    b.goto(server + "/#today")
    b.wait("document.querySelector('#today-empty p')?.textContent === 'Nothing planned today. Enjoy the rest.'")
    assert empty_parts(b, "today-empty")["shown"] is True
    assert b.js("document.querySelector('#today-empty img').getAttribute('src')").endswith("crescent_moon.png")
    # On Today the task button goes to the quick-add field just above it.
    b.js("document.querySelector('#tasks-empty button').click()")
    assert b.js("document.activeElement.id") == "quick-task-title"
