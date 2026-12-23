"""Every page at phone and desktop widths, light and dark: no sideways scroll, no errors (plan 4.4g).

402 and 502 px are an iPhone 17 at 100% and 80% text; 1440 and 1920 px are laptop and desktop
screens. A long habit name and a long task title are added first, since those caused overflow before.
"""
import pytest

from .conftest import TOKEN
from .test_web_page import api

PAGES = ["today", "habits", "habits/1", "tasks", "money", "settings"]
READY = {
    "today": "document.querySelectorAll('#today-habits .gc').length > 0",
    "habits": "document.querySelectorAll('#habit-list .gc').length > 0",
    # On the phone the habit is a sheet that slides in: wait until it has arrived.
    "habits/1": "!document.getElementById('detail-body').hidden && document.querySelectorAll('#heatmap .cell').length > 0"
                " && (innerWidth >= 900 || document.getElementById('habit-detail').getBoundingClientRect().left === 0)",
    "tasks": "document.querySelectorAll('#task-groups .task').length > 0",
    "money": "!document.getElementById('m-empty').hidden || document.querySelectorAll('#m-entries .entry').length > 0",
    "settings": "document.querySelectorAll('#s-methods li').length > 0",
}


@pytest.fixture(scope="module")
def long_names(server):
    api(server, "/habits", "POST", {"name": "No phone for the first hour after waking up each day", "kind": "check"})
    api(server, "/habits", "POST", {"name": "Drink water", "kind": "count", "target": 8})
    api(server, "/tasks", "POST", {"title": "Renew the vehicle insurance before the policy runs out at the end of the month",
                                   "due_day": "2026-12-21", "notes": "Compare at least three quotes first"})


@pytest.mark.parametrize("scheme", ["light", "dark"])
@pytest.mark.parametrize("width,height,mobile", [(402, 874, True), (502, 1092, True), (1440, 900, False), (1920, 1080, False)])
def test_every_page_fits_without_errors(browser, server, long_names, scheme, width, height, mobile):
    b = browser
    b.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": scheme}]})
    b.size(width, height, mobile=mobile)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    for page in PAGES:
        b.errors.clear()
        b.goto("about:blank")
        b.goto(f"{server}/#{page}")
        b.wait(f"!document.getElementById('view-{page.split('/')[0]}').hidden && ({READY[page]})")
        b.wait("document.fonts.status === 'loaded'")
        sideways = b.js("document.documentElement.scrollWidth - window.innerWidth")
        assert sideways <= 0, f"{page} at {width}px ({scheme}) scrolls sideways by {sideways}px"
        # Nothing visible pokes out past the right edge either. Rows that scroll sideways on
        # purpose (accounts, pictures) clip their contents, so what's inside them doesn't count.
        wide = b.js("""[...document.querySelectorAll('.view:not([hidden]) *')].filter(e => {
            const r = e.getBoundingClientRect();
            if (!r.width || r.right <= innerWidth + 1 || getComputedStyle(e).position === 'fixed') return false;
            for (let p = e.parentElement; p && p !== document.body; p = p.parentElement)
              if (getComputedStyle(p).overflowX !== 'visible') return false;
            return true; }).map(e => e.className || e.tagName).slice(0, 5)""")
        assert wide == [], f"{page} at {width}px ({scheme}): {wide}"
        assert b.errors == [], f"{page} at {width}px ({scheme}): {b.errors}"
    b.send("Emulation.setEmulatedMedia", {"features": []})
