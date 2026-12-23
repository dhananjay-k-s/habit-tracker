"""Money page totals, chart, budgets and export in headless Chrome (plan 4.2). Made-up amounts only."""
from .conftest import TOKEN
from .test_web_page import api


def open_money(b, server, width=1440, mobile=False):
    b.size(width, 900 if not mobile else 874, mobile=mobile)
    b.goto(server + "/")
    b.js(f"localStorage.setItem('lm_token', '{TOKEN}')")
    b.goto(server + "/#money")
    b.wait("document.getElementById('m-month').textContent !== ''")
    b.errors.clear()


def seed(server):
    cats = {(c["kind"], c["name"]): c["id"] for c in api(server, "/money/categories")}
    acc = {m["name"]: m["id"] for m in api(server, "/money/methods")}
    for kind, amt, cat, day in (("income", "40,000", ("income", "Salary"), "2026-12-01"),
                                ("expense", "3,000", ("expense", "Bills"), "2026-12-02"),
                                ("expense", "900", ("expense", "Food"), "2026-12-21"),
                                ("expense", "250", ("expense", "Travel"), "2026-11-10")):
        api(server, "/money/entries", "POST", {"kind": kind, "amount": amt, "day": day,
                                               "category_id": cats[cat], "method_id": acc["Bank"]})
    return cats


def test_periods_category_bars_and_trend(browser, server):
    b = browser
    seed(server)
    open_money(b, server)
    assert b.js("document.getElementById('m-month').textContent") == "December 2026"
    names = b.js("[...document.querySelectorAll('#m-cat-bars .cat-bar-name')].map(n => n.textContent)")
    assert names[:2] == ["Bills", "Food"]  # Largest first.
    assert "Bills: ₹3,000" in b.js("document.querySelector('#m-cat-bars .cat-bar').getAttribute('aria-label')")
    # Tapping a category bar filters the entries.
    b.js("document.querySelectorAll('#m-cat-bars .cat-bar')[1].click()")
    b.wait("[...document.querySelectorAll('#m-entries .entry-meta')].every(m => m.textContent.startsWith('Food'))")
    b.js("document.querySelectorAll('#m-cat-bars .cat-bar')[1].click()")
    b.wait("document.getElementById('m-cat').value === ''")
    # Week: Mon 21 – Sun 27 Dec; stepping back a week.
    b.js("document.querySelector('input[name=m-period][value=week]').click()")
    b.wait("document.getElementById('m-month').textContent === '21 – 27 Dec'")
    assert b.js("document.getElementById('money-period').textContent") == "This week"
    assert b.js("document.getElementById('m-next').disabled") is True
    b.js("document.getElementById('m-prev').click()")
    b.wait("document.getElementById('m-month').textContent === '14 – 20 Dec'")
    b.js("document.querySelector('input[name=m-period][value=day]').click()")
    b.wait("document.getElementById('money-period').textContent === 'Past day'")
    # The 12-month chart: November's bar opens November.
    assert b.js("document.querySelectorAll('#m-trend .trend-bar').length") == 12
    b.js("[...document.querySelectorAll('#m-trend .trend-bar')].find(x => x.getAttribute('aria-label').startsWith('November 2026')).click()")
    b.wait("document.getElementById('m-month').textContent === 'November 2026'")
    assert b.js("document.getElementById('m-spent').textContent") == "₹250"
    assert b.js("document.querySelectorAll('#m-trend-table tr').length") == 12
    assert b.errors == []


def test_budgets_set_warn_and_show_on_today(browser, server):
    b = browser
    open_money(b, server)
    b.wait("document.getElementById('m-month').textContent === 'December 2026'")
    b.js("document.getElementById('m-budget-edit').click()")
    b.wait("document.getElementById('budget-sheet').open")
    for name, limit in (("Bills", "2,500"), ("Food", "1,000")):
        b.js(f"document.querySelector('#budget-rows input[aria-label=\"Monthly limit for {name}\"]').value = '{limit}'")
    b.js("document.querySelector('#budget-form button[type=submit]').click()")
    b.wait("!document.getElementById('budget-sheet').open && document.querySelectorAll('#m-budgets .budget').length === 2")
    words = b.js("[...document.querySelectorAll('#m-budgets .budget')].map(x => x.className + '|' + x.querySelector('.budget-word').textContent)")
    assert words == ["budget near|Near the limit · ₹100 left", "budget over|Over by ₹500"]  # Category order.
    assert {x["category"]["name"]: x["limit"] for x in api(server, "/money/budgets?month=2026-12")} == {"Food": 100000, "Bills": 250000}
    # Today: the month line uses the budgets; desktop lists the two warnings.
    b.goto(server + "/#today")
    b.wait("document.getElementById('spent-month').textContent.includes(' of ')")
    assert b.js("document.getElementById('spent-month').textContent") == "December: ₹3,900 of ₹3,500"
    assert "Over the month's budgets by ₹400" in b.js("document.getElementById('spend-budget-word').textContent")
    assert b.js("[...document.querySelectorAll('#budget-alerts .budget-name')].map(x => x.textContent)") == ["Bills", "Food"]
    # Removing a limit (empty box).
    b.goto(server + "/#money")
    b.wait("document.querySelectorAll('#m-budgets .budget').length === 2")
    b.js("document.getElementById('m-budget-edit').click()")
    b.wait("document.getElementById('budget-sheet').open")
    b.js("document.querySelector('#budget-rows input[aria-label=\"Monthly limit for Food\"]').value = ''")
    b.js("document.querySelector('#budget-form button[type=submit]').click()")
    b.wait("document.querySelectorAll('#m-budgets .budget').length === 1")
    assert b.errors == []


def test_phone_order_and_export(browser, server):
    b = browser
    open_money(b, server, 402, mobile=True)
    tops = b.js("['.money-stats', '.accounts', '#h-by-cat', '#h-budgets', '.money-list', '#h-trend']"
                ".map(s => document.querySelector(s).getBoundingClientRect().top)")
    assert tops == sorted(tops)
    b.goto(server + "/#settings")
    b.wait("document.getElementById('x-end').value === '2026-12-21'")
    assert b.js("document.getElementById('x-start').value") == "2026-12-01"
    b.send("Browser.setDownloadBehavior", {"behavior": "deny"})
    b.js("document.getElementById('x-go').click()")
    b.wait("document.getElementById('toast').textContent.includes('life-manager-money-2026-12-01-to-2026-12-21.csv')")
    assert b.errors == []
