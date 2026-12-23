"""Accessibility checks in the real page (plan 2.12): names for every control, keyboard use."""

from .conftest import TOKEN

# Every visible, focusable control must have a name a screen reader can announce.
UNNAMED = r"""(() => {
  const nameOf = (e) => {
    if (e.getAttribute('aria-label')) return e.getAttribute('aria-label');
    const by = e.getAttribute('aria-labelledby');
    if (by) return by.split(' ').map(id => document.getElementById(id)?.textContent || '').join(' ');
    if (e.labels && e.labels.length) return [...e.labels].map(l => l.textContent).join(' ');
    if (e.title) return e.title;
    return e.textContent;
  };
  const shown = (e) => e.getClientRects().length > 0 && getComputedStyle(e).visibility !== 'hidden'
    && !e.closest('[hidden],[aria-hidden=true]');
  return [...document.querySelectorAll('button, a[href], input, textarea, select, [role=img]')]
    .filter(shown)
    .filter(e => !(nameOf(e) || '').trim())
    .map(e => e.outerHTML.slice(0, 120));
})()"""


def test_every_control_has_an_accessible_name_on_every_screen(signed_in, server):
    b = signed_in
    screens = {
        "today": "#today",
        "habit detail": "#habits/1",
        "new habit": "#habits/new",
        "tasks": "#tasks",
        "money": "#money",
        "settings": "#settings",
    }
    b.js("fetch('/api/v1/tasks', {method: 'POST', headers: {'Authorization': 'Bearer %s',"
         " 'Content-Type': 'application/json'}, body: JSON.stringify({title: 'Pay rent', due_day: '2026-12-21'})})" % TOKEN)
    for name, hash_ in screens.items():
        b.goto(server + "/" + hash_)
        b.wait("document.querySelectorAll('.view:not([hidden])').length === 1")
        b.wait("!document.querySelector('.view:not([hidden])').textContent.includes('Loading')")
        import time; time.sleep(0.4)
        assert b.js(UNNAMED) == [], f"unnamed controls on {name}"
    # The inline task editor too.
    b.js("document.querySelector('.task-body').click()")
    b.wait("document.querySelector('.task-edit') !== null")
    assert b.js(UNNAMED) == [], "unnamed controls in the task editor"
    # The money entry dialog, in each kind.
    b.goto(server + "/#money")
    b.wait("!document.getElementById('view-money').hidden")
    b.js("document.getElementById('nav-new').click()")
    b.wait("document.getElementById('entry-sheet').open")
    for kind in ("expense", "income", "transfer"):
        b.js(f"document.querySelector('input[name=e-kind][value={kind}]').click()")
        assert b.js(UNNAMED) == [], f"unnamed controls in the entry dialog ({kind})"
    b.js("document.getElementById('entry-sheet').close()")
    assert b.errors == []


def press(b, key, code, vk, shift=False):
    mods = 8 if shift else 0
    for t in ("keyDown", "keyUp"):
        b.send("Input.dispatchKeyEvent", {"type": t, "key": key, "code": code,
                                          "windowsVirtualKeyCode": vk, "modifiers": mods,
                                          **({"text": " "} if key == " " and t == "keyDown" else {})})


def test_keyboard_reaches_main_controls_with_a_visible_focus_ring(signed_in, server):
    b = signed_in
    b.js("document.activeElement && document.activeElement.blur(); window.focus()")
    seen = []
    for _ in range(40):
        press(b, "Tab", "Tab", 9)
        seen.append(b.js("(() => { const e = document.activeElement;"
                         " const s = getComputedStyle(e);"
                         " return {tag: e.tagName, cls: e.className && e.className.baseVal === undefined ? e.className : '',"
                         " view: e.dataset ? e.dataset.view || '' : '',"
                         # A ring is an outline, or (for text fields) a focus glow on the field or its bar.
                         " ring: (s.outlineStyle !== 'none' && s.outlineWidth !== '0px')"
                         "   || s.boxShadow !== 'none' || getComputedStyle(e.parentElement).boxShadow.includes('rgb')}; })()"))
    views = {s["view"] for s in seen}
    assert {"today", "habits", "tasks"} <= views, "nav links not reachable by Tab"
    checks = [s for s in seen if "check" in s["cls"].split()]
    assert checks, "habit check buttons not reachable by Tab"
    no_ring = [s for s in seen if s["tag"] in ("A", "BUTTON", "INPUT") and not s["ring"]]
    assert not no_ring, f"focused controls with no visible ring: {no_ring}"

    # Space on a focused check button ticks the habit.
    b.js("document.querySelector('.check[aria-pressed=false]').focus()")
    press(b, " ", "Space", 32)
    b.wait("document.querySelectorAll('.check[aria-pressed=true]').length === 1")
    assert b.errors == []


def test_escape_closes_the_mobile_habit_sheet(browser, server):
    b = browser
    b.size(390, 844, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#habits/1")
    b.wait("document.getElementById('habit-detail').classList.contains('open')")
    b.errors.clear()
    press(b, "Escape", "Escape", 27)
    b.wait("!document.getElementById('habit-detail').classList.contains('open') && location.hash === '#habits'")
    assert b.errors == []


def test_a_habit_grid_has_its_name_before_it_is_drawn(signed_in, server):
    """The grid is drawn once it has a width; until then it must still be named (it was not,
    which made the check above fail now and then)."""
    b = signed_in
    b.goto(server + "/#today")
    b.wait("!document.getElementById('view-today').hidden")
    label = b.js("habitGrid({id: 99, name: 'Walk', history: [1, 0, null, 1, 1, 0, 1]}).getAttribute('aria-label')")
    assert label == "Walk, last 1 week: done on 4 of 6 planned days"
