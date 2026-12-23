"""Task rows with pictures, and the Tasks page heading (plan 4.4c)."""
from .conftest import TOKEN
from .test_web_page import api


def test_task_rows_show_a_picture_and_the_page_says_how_many_are_due(browser, server):
    b = browser
    api(server, "/tasks", "POST", {"title": "Buy groceries", "due_day": "2026-12-21"})
    api(server, "/tasks", "POST", {"title": "Call the dentist", "due_day": "2026-12-22"})
    api(server, "/tasks", "POST", {"title": "Something else"})
    b.size(402, 874, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#tasks")
    b.wait("document.querySelectorAll('#task-groups .task').length === 3")
    b.errors.clear()
    pics = b.js("Object.fromEntries([...document.querySelectorAll('#task-groups .task')].map(t =>"
                " [t.querySelector('.task-title').textContent, t.querySelector('.task-pic').getAttribute('src')]))")
    assert pics == {"Buy groceries": "/static/pictures/shopping_cart.png",
                    "Call the dentist": "/static/pictures/pill.png",
                    "Something else": "/static/pictures/bookmark_tabs.png"}
    assert b.js("document.querySelector('.task-pic').alt") == ""  # Decoration: the title says it all.
    assert b.js("document.getElementById('tasks-sub').textContent") == "1 to do today"
    groups = b.js("[...document.querySelectorAll('#task-groups .group-title')].map(g => g.firstChild.textContent)")
    assert groups == ["Today", "Upcoming", "Anytime"]  # Tomorrow is under Upcoming, as in the mockup.
    assert b.js("document.querySelector('#task-groups .task-group:nth-child(2) .due').textContent") == "Tomorrow"
    assert b.errors == []
