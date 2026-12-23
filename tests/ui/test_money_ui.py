"""Money screens in headless Chrome (plan 4.1 i–m). Made-up amounts only."""
import time

from .conftest import TOKEN
from .test_web_page import api


def phone(b, server, hash_="#today"):
    b.size(402, 874, mobile=True)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/" + hash_)
    b.wait("document.querySelectorAll('.view:not([hidden])').length === 1")
    b.errors.clear()


def tap_keys(b, digits):
    for k in digits:
        label = {".": "Decimal point"}.get(k, k)
        b.js(f"document.querySelector('#e-keypad .key[aria-label=\"{label}\"]').click()")


def pick(b, name, value_text):
    b.js(f"[...document.querySelectorAll('input[name={name}]')].find(i => i.parentElement.textContent.trim() === '{value_text}').click()")


def entries(server, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return api(server, f"/money/entries?{q}")


def test_add_an_expense_on_the_phone_in_a_few_taps(browser, server):
    b = browser
    phone(b, server)
    # Phone order on Today: spending card, then tasks, then habits.
    order = b.js("[...document.querySelectorAll('.today-grid h2')].map(h => h.textContent)")
    assert order[:3] == ["Spent today", "To do today", "Habits"]
    b.wait("document.getElementById('spent-today').textContent === '₹0'")

    b.js("document.getElementById('add-expense').click()")
    b.wait("document.getElementById('entry-sheet').open")
    assert b.js("document.getElementById('e-amount').readOnly") is True  # Number pad, no iOS keyboard.
    tap_keys(b, "180")
    assert b.js("document.getElementById('e-amount').value") == "180"
    pick(b, "e-cat", "Food")
    b.js("document.getElementById('e-desc').value = 'Lunch'")
    b.js("document.querySelector('#entry-form button[type=submit]').click()")
    b.wait("!document.getElementById('entry-sheet').open")
    b.wait("document.getElementById('spent-today').textContent === '₹180'")
    e = [x for x in entries(server, q="Lunch")["entries"]][0]
    assert (e["amount"], e["category"]["name"], e["method"], e["day"]) == (18000, "Food", "UPI", "2026-12-21")
    assert b.js("document.getElementById('spent-month').textContent").startswith("December: ₹180")
    assert b.errors == []


def test_save_add_another_and_remembered_choices(browser, server):
    b = browser
    phone(b, server)
    b.js("document.getElementById('add-expense').click()")
    b.wait("document.getElementById('entry-sheet').open")
    pick(b, "e-cat", "Groceries")
    pick(b, "e-method", "Cash")
    for amount, desc in (("1250.5", "Veg A"), ("40", "Veg B")):
        tap_keys(b, amount)
        b.js(f"document.getElementById('e-desc').value = '{desc}'")
        b.js("document.getElementById('entry-again').click()")
        b.wait("document.getElementById('e-amount').value === ''")
    assert b.js("document.getElementById('entry-sheet').open")
    assert b.js("document.getElementById('e-amount').value") == ""
    b.js("document.getElementById('entry-cancel').click()")
    got = sorted((e["description"], e["amount"], e["method"]) for e in entries(server, q="Veg")["entries"])
    assert got == [("Veg A", 125050, "Cash"), ("Veg B", 4000, "Cash")]
    # Next time the sheet opens on the same category and method.
    b.js("document.getElementById('add-expense').click()")
    b.wait("document.getElementById('entry-sheet').open")
    chosen = b.js("[...document.querySelectorAll('input[name=e-cat]:checked, input[name=e-method]:checked')]"
                  ".map(i => i.parentElement.textContent.trim())")
    assert chosen == ["Groceries", "Cash"]
    b.js("document.getElementById('entry-cancel').click()")
    assert b.errors == []


def test_number_pad_refuses_a_third_decimal_and_groups_lakhs(browser, server):
    b = browser
    phone(b, server)
    b.js("document.getElementById('add-expense').click()")
    b.wait("document.getElementById('entry-sheet').open")
    tap_keys(b, "120000.555")
    assert b.js("document.getElementById('e-amount').value") == "1,20,000.55"
    b.js("document.querySelector('#e-keypad .key[aria-label=\"Delete last digit\"]').click()")
    assert b.js("document.getElementById('e-amount').value") == "1,20,000.5"
    b.js("document.getElementById('entry-cancel').click()")


def test_edit_and_delete_with_undo_on_the_money_page(browser, server):
    b = browser
    phone(b, server, "#money")
    b.wait("document.querySelectorAll('#m-entries .entry').length > 0")
    b.js("[...document.querySelectorAll('#m-entries .entry-main')].find(x => x.textContent.includes('Lunch')).click()")
    b.wait("document.getElementById('entry-sheet').open && document.getElementById('entry-title').textContent === 'Edit entry'")
    assert b.js("document.getElementById('e-amount').value") == "180"
    b.js("document.querySelector('#e-keypad .key[aria-label=\"Delete last digit\"]').click()")  # 180 -> 18
    tap_keys(b, "5")                                                                              # -> 185
    b.js("document.querySelector('#entry-form button[type=submit]').click()")
    b.wait("!document.getElementById('entry-sheet').open")
    lunch = entries(server, q="Lunch")["entries"][0]
    assert lunch["amount"] == 18500

    b.wait("[...document.querySelectorAll('#m-entries .entry-main')].some(x => x.textContent.includes('Lunch'))")
    b.js("[...document.querySelectorAll('#m-entries .entry-main')].find(x => x.textContent.includes('Lunch')).click()")
    b.wait("document.getElementById('entry-sheet').open")
    b.js("document.getElementById('entry-delete').click()")
    b.wait("!document.getElementById('entry-sheet').open")
    assert entries(server, q="Lunch")["total"] == 0
    b.wait("document.querySelector('#toast .toast-btn') !== null")
    b.js("document.querySelector('#toast .toast-btn').click()")  # Undo.
    b.wait("[...document.querySelectorAll('#m-entries .entry-main')].some(x => x.textContent.includes('Lunch'))")
    back = entries(server, q="Lunch")["entries"][0]
    assert (back["amount"], back["category"]["name"], back["day"]) == (18500, "Food", "2026-12-21")
    assert b.errors == []


def test_search_filters_and_months_on_desktop(browser, server):
    b = browser
    b.size(1440, 900)
    b.goto(server + "/#money")
    b.wait("document.querySelectorAll('#m-entries .entry').length > 0")
    b.errors.clear()
    assert b.js("document.getElementById('m-month').textContent") == "December 2026"
    assert b.js("document.getElementById('m-next').disabled") is True  # No future months.
    b.js("{ const q = document.getElementById('m-q'); q.value = 'veg'; q.dispatchEvent(new Event('input')) }")
    b.wait("!document.getElementById('m-note').hidden")  # Search covers all months.
    b.wait("[...document.querySelectorAll('#m-entries .entry-title')].map(t => t.textContent).sort().join() === 'Veg A,Veg B'")
    b.js("{ const q = document.getElementById('m-q'); q.value = ''; q.dispatchEvent(new Event('input')) }")
    b.wait("document.getElementById('m-note').hidden")
    b.js("{ const s = document.getElementById('m-method'); s.value = [...s.options].find(o => o.text === 'Cash').value;"
         "s.dispatchEvent(new Event('change')) }")
    b.wait("[...document.querySelectorAll('#m-entries .entry-meta')].every(m => m.textContent.includes('Cash'))")
    b.js("{ const s = document.getElementById('m-method'); s.value = ''; s.dispatchEvent(new Event('change')) }")
    b.js("document.getElementById('m-prev').click()")
    b.wait("document.getElementById('m-month').textContent === 'November 2026'")
    b.wait("!document.getElementById('m-empty').hidden")
    assert "Nothing for November 2026" in b.js("document.getElementById('m-empty').textContent")
    assert b.errors == []


def test_desktop_dialog_works_by_keyboard_and_records_a_transfer(browser, server):
    b = browser
    b.size(1440, 900)
    b.goto(server + "/")  # A fresh page: back on the current month.
    b.goto(server + "/#money")
    b.wait("!document.getElementById('view-money').hidden")
    b.errors.clear()
    b.js("document.getElementById('nav-new').click()")  # On Money, "New" opens the entry dialog directly.
    b.wait("document.getElementById('entry-sheet').open && document.activeElement.id === 'e-amount'")
    assert b.js("getComputedStyle(document.getElementById('e-keypad')).display") == "none"
    b.send("Input.insertText", {"text": "1000"})
    pick(b, "e-kind", "Transfer")
    pick(b, "e-method", "Bank")
    pick(b, "e-to", "Cash")
    assert b.js("document.getElementById('e-cats').hidden") is True
    b.js("document.getElementById('e-amount').focus()")
    for t in ("keyDown", "keyUp"):  # Enter submits the form.
        b.send("Input.dispatchKeyEvent", {"type": t, "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13,
                                          **({"text": "\r"} if t == "keyDown" else {})})
    b.wait("!document.getElementById('entry-sheet').open")
    t = entries(server, kind="transfer")["entries"][0]
    assert (t["amount"], t["method"], t["to_method"], t["category"]) == (100000, "Bank", "Cash", None)
    b.wait("[...document.querySelectorAll('#m-entries .entry-meta')].some(m => m.textContent === 'Bank → Cash')")
    assert b.errors == []


def test_plus_offers_expense_outside_money(browser, server):
    b = browser
    phone(b, server, "#tasks")
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('add-sheet').open")
    b.js("document.getElementById('add-money').click()")
    b.wait("document.getElementById('entry-sheet').open && !document.getElementById('add-sheet').open")
    b.js("document.getElementById('entry-cancel').click()")
    b.goto(server + "/#money")
    b.wait("!document.getElementById('view-money').hidden")
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('entry-sheet').open && !document.getElementById('add-sheet').open")
    b.js("document.getElementById('entry-cancel').click()")


def test_settings_rename_hide_add_and_currency(browser, server):
    b = browser
    phone(b, server, "#settings")
    b.wait("document.querySelectorAll('#s-cats-expense .set-row').length === 9")
    # Rename Fun -> Movies.
    b.js("{ const i = [...document.querySelectorAll('#s-cats-expense input')].find(i => i.value === 'Fun');"
         "i.value = 'Movies'; i.dispatchEvent(new Event('change')) }")
    b.wait("[...document.querySelectorAll('#s-cats-expense input')].some(i => i.value === 'Movies')")
    # Hide Health; it leaves the entry sheet but stays listed as hidden here.
    b.js("[...document.querySelectorAll('#s-cats-expense .set-row')].find(r => r.querySelector('input').value === 'Health')"
         ".querySelector('.btn').click()")
    b.wait("document.querySelector('#s-cats-expense .set-row.archived input')?.value === 'Health'")
    # Add a payment method.
    b.js("{ const f = document.querySelector('.set-add[data-add=method]'); f.querySelector('input').value = 'Wallet';"
         "f.requestSubmit() }")
    b.wait("[...document.querySelectorAll('#s-methods input')].some(i => i.value === 'Wallet')")
    # Currency: confirm the warning, then amounts use $.
    b.js("{ window.confirm = () => true; const s = document.getElementById('s-currency'); s.value = 'USD';"
         "s.dispatchEvent(new Event('change')) }")
    b.wait("document.getElementById('toast').textContent.includes('Currency set to USD')")
    assert api(server, "/settings")["currency"] == "USD"
    b.goto(server + "/#today")
    b.wait("document.getElementById('spent-today').textContent.startsWith('$')")
    b.js("document.getElementById('add-expense').click()")
    b.wait("document.getElementById('entry-sheet').open")
    names = b.js("[...document.querySelectorAll('#e-cats .cat-tile')].map(t => t.textContent)")
    assert "Movies" in names and "Health" not in names
    assert b.js("document.getElementById('e-sym').textContent") == "$"
    b.js("document.getElementById('entry-cancel').click()")
    # Put the currency back for the other tests.
    b.goto(server + "/#settings")
    b.wait("document.getElementById('s-currency').value === 'USD'")
    b.js("{ window.confirm = () => true; const s = document.getElementById('s-currency'); s.value = 'INR';"
         "s.dispatchEvent(new Event('change')) }")
    b.wait("document.getElementById('toast').textContent.includes('Currency set to INR')")
    assert b.errors == []


def test_sign_out_is_in_settings(browser, server):
    b = browser
    phone(b, server, "#settings")
    b.js("window.confirm = () => true; document.getElementById('logout').click()")
    b.wait("!document.getElementById('login').hidden")
    assert b.js("localStorage.getItem('lm_token')") is None


def test_money_page_photo_and_today_entries_on_desktop(browser, server):
    b = browser
    b.size(1440, 900)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#money")
    b.wait("(getComputedStyle(document.querySelector('.bg-photo.show') || document.body).backgroundImage || '')"
           ".includes('money-desktop.webp')")
    b.goto(server + "/#today")
    b.wait("document.querySelectorAll('#today-entries .entry').length > 0")
    assert b.js("getComputedStyle(document.getElementById('today-entries')).display") != "none"
    # Wide screens: habits on the left, spending and tasks on the right.
    left = b.js("document.querySelector('.today-main').getBoundingClientRect().left")
    right = b.js("document.querySelector('.today-side').getBoundingClientRect().left")
    assert left < right
    time.sleep(0.3)
    b.screenshot("desktop-today-money")


def test_accounts_show_balances_set_in_settings(browser, server):
    b = browser
    phone(b, server, "#settings")
    b.wait("document.querySelectorAll('#s-methods .bal-input').length >= 4")
    b.js("{ const i = document.querySelector('#s-methods input[aria-label=\"Balance of Bank now\"]');"
         "i.value = '25,000'; i.dispatchEvent(new Event('change')) }")
    b.wait("document.getElementById('toast').textContent === 'Bank: ₹25,000'")
    b.js("{ const i = document.querySelector('#s-methods input[aria-label=\"Balance of Card now\"]');"
         "i.value = '-2,000'; i.dispatchEvent(new Event('change')) }")
    b.wait("document.getElementById('toast').textContent === 'Card: -₹2,000'")
    # Spend 500 from Bank; its card on Money drops to 24,500.
    b.goto(server + "/#money")
    b.wait("document.querySelectorAll('#m-accounts .acct').length >= 5")
    b.js("document.getElementById('nav-add').click()")
    b.wait("document.getElementById('entry-sheet').open")
    assert b.js("document.getElementById('e-from-label').textContent") == "Paid from"
    b.js("document.getElementById('e-refund').click()")
    assert b.js("document.getElementById('e-from-label').textContent") == "Refunded to"
    b.js("document.getElementById('e-refund').click()")
    tap_keys(b, "500")
    pick(b, "e-method", "Bank")
    b.js("document.querySelector('#entry-form button[type=submit]').click()")
    b.wait("!document.getElementById('entry-sheet').open")
    card = lambda name: (f"[...document.querySelectorAll('#m-accounts .acct')]"
                         f".find(c => c.querySelector('.acct-name').textContent === '{name}')")
    b.wait(f"{card('Bank')}.querySelector('.acct-bal').textContent === '₹24,500'")
    assert b.js(f"{card('Card')}.querySelector('.acct-bal').classList.contains('neg')")
    # Tapping an account filters the list to it.
    b.js(f"{card('Bank')}.click()")
    b.wait(f"{card('Bank')}.getAttribute('aria-pressed') === 'true'")
    b.wait("[...document.querySelectorAll('#m-entries .entry-meta')].every(m => m.textContent.includes('Bank'))")
    b.js(f"{card('All accounts')}.click()")
    b.wait("document.getElementById('m-method').value === ''")
    assert b.errors == []
