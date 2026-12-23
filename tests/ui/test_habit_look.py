"""Picture and colour in the habit form (plan 4.3a)."""
from .conftest import TOKEN
from .test_web_page import api


def test_new_habit_guesses_then_owner_picks(browser, server):
    b = browser
    b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#habits/new")
    b.wait("document.querySelectorAll('#f-pics input').length > 20")
    b.errors.clear()
    assert b.js("document.querySelectorAll('#f-pics input:checked, #f-colors input:checked').length") == 0
    b.js("document.getElementById('f-name').value = 'Drink water'")
    b.js("document.querySelector('#habit-form button[type=submit], #f-save').click()")
    b.wait("location.hash.startsWith('#habits/') && location.hash !== '#habits/new'")
    made = [h for h in api(server, "/habits") if h["name"] == "Drink water"][0]
    assert (made["picture"], made["color"]) == ("droplet", "#2dd4bf")
    # Its form shows the guess; pick a trophy and pink.
    b.wait("document.querySelector('#f-pics input:checked')?.value === 'droplet'")
    assert b.js("document.querySelector('#f-colors input:checked').getAttribute('aria-label')") == "Teal"
    b.js("document.querySelector('#f-pics input[value=trophy]').click()")
    b.js("document.querySelector('#f-colors input[aria-label=Pink]').click()")
    b.js("document.getElementById('f-save').click()")
    b.wait("document.getElementById('toast').textContent.includes('Saved')")
    made = [h for h in api(server, "/habits") if h["name"] == "Drink water"][0]
    assert (made["picture"], made["color"]) == ("trophy", "#ff6b9a")
    assert b.errors == []
