"""Money basics (plan 4.1 d–h, m). Made-up amounts only."""
import sqlite3
from datetime import datetime

import pytest

from lifemanager.db import MIGRATIONS, connect, migrate
from lifemanager.money import Invalid, parse_amount

M = "/api/v1/money"


def ids(client):
    cats = client.get(f"{M}/categories").json()
    methods = client.get(f"{M}/methods").json()
    by = {(c["kind"], c["name"]): c["id"] for c in cats}
    return by, {m["name"]: m["id"] for m in methods}


def add(client, **body):
    return client.post(f"{M}/entries", json=body)


# ---- d, e: tables and starting data ---------------------------------------------

def test_starting_categories_methods_and_currency(client):
    cats = client.get(f"{M}/categories").json()
    assert [c["name"] for c in cats if c["kind"] == "expense"] == [
        "Food", "Groceries", "Travel", "Bills", "Shopping", "Fun", "Home", "Health", "Other"]
    assert [c["name"] for c in cats if c["kind"] == "income"] == ["Salary", "Other"]
    assert all(c["picture"] and c["color"].startswith("#") for c in cats)
    assert [m["name"] for m in client.get(f"{M}/methods").json()] == ["UPI", "Cash", "Card", "Bank"]
    assert client.get("/api/v1/settings").json() == {"currency": "INR"}


def test_upgrade_keeps_habits_and_tasks(tmp_path):
    db = tmp_path / "v2.db"
    conn = connect(db)
    for i, m in enumerate(MIGRATIONS[:2]):
        conn.executescript("BEGIN;" + m + f"; PRAGMA user_version = {i + 1}; COMMIT;")
    conn.execute("INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at)"
                 " VALUES ('walk', 'Walk', 'check', 1, 127, 0, 'x')")
    conn.execute("INSERT INTO task (title, created_at) VALUES ('Old task', 'x')")
    conn.commit()
    cols = {"habit": "id, slug, name, kind, target, days_mask, sort, archived_at, created_at, remind_at", "task": "id, title, notes, due_day, done_at, created_at"}
    before = [tuple(map(tuple, conn.execute(f"SELECT {c} FROM {t}").fetchall())) for t, c in cols.items()]
    conn.close()
    migrate(db)
    conn = connect(db)
    # Later migrations may add columns (6: picture, colour; 7: task sync); the old ones keep their values.
    assert [tuple(map(tuple, conn.execute(f"SELECT {c} FROM {t}").fetchall())) for t, c in cols.items()] == before
    assert conn.execute("SELECT COUNT(*) FROM category").fetchone()[0] == 11
    conn.close()


def test_database_refuses_bad_rows_directly(settings, client):
    conn = sqlite3.connect(settings.db_path)
    with pytest.raises(sqlite3.IntegrityError):  # Zero or negative paise.
        conn.execute("INSERT INTO money_entry (kind, amount, day, category_id, created_at, updated_at)"
                     " VALUES ('expense', 0, '2026-12-21', 1, 'x', 'x')")
    with pytest.raises(sqlite3.IntegrityError):  # A transfer with a category.
        conn.execute("INSERT INTO money_entry (kind, amount, day, category_id, method_id, to_method_id,"
                     " created_at, updated_at) VALUES ('transfer', 5, '2026-12-21', 1, 1, 2, 'x', 'x')")
    conn.close()


# ---- f: rules ---------------------------------------------------------------------

@pytest.mark.parametrize("text,paise", [("180", 18000), ("99.5", 9950), ("99.50", 9950), (".75", 75),
                                        ("1,20,000", 12000000), ("₹ 2,500.05", 250005), ("0.01", 1)])
def test_amounts_become_paise(text, paise):
    assert parse_amount(text) == paise
    assert isinstance(parse_amount(text), int)


@pytest.mark.parametrize("text", ["", "abc", "-5", "0", "0.00", "1.234", "1e3", "12.", "1.2.3", "100000000000000"])
def test_bad_amounts_are_refused(text):
    with pytest.raises(Invalid):
        parse_amount(text)


def test_entry_rules(client):
    cat, meth = ids(client)
    food, salary = cat[("expense", "Food")], cat[("income", "Salary")]
    ok = add(client, kind="expense", amount="180", category_id=food, method_id=meth["UPI"], description="Lunch")
    assert ok.status_code == 201
    e = ok.json()
    assert (e["amount"], e["day"], e["category"]["name"], e["method"]) == (18000, "2026-12-21", "Food", "UPI")

    bad = [
        dict(kind="expense", amount="10", category_id=salary),                    # income category
        dict(kind="income", amount="10", category_id=food),                       # expense category
        dict(kind="refund", amount="10", category_id=salary),
        dict(kind="expense", amount="10"),                                        # no category
        dict(kind="transfer", amount="10", method_id=meth["Bank"], to_method_id=meth["Bank"]),
        dict(kind="transfer", amount="10", method_id=meth["Bank"]),
        dict(kind="transfer", amount="10", method_id=meth["Bank"], to_method_id=meth["Cash"], category_id=food),
        dict(kind="expense", amount="10", category_id=food, to_method_id=meth["Cash"]),
        dict(kind="expense", amount="10.123", category_id=food),
        dict(kind="expense", amount="10", category_id=food, day="2026-12-22"),    # future
        dict(kind="expense", amount="10", category_id=9999),                      # unknown
        dict(kind="expense", amount=10, category_id=food),                        # a number, not text
    ]
    for body in bad:
        r = add(client, **body)
        assert r.status_code == 422, (body, r.text)
    assert add(client, kind="transfer", amount="500", method_id=meth["Bank"], to_method_id=meth["Cash"]).status_code == 201
    assert add(client, kind="expense", amount="1", category_id=food, day="2026-01-05").status_code == 201  # Past is fine.


def test_day_defaults_to_the_app_day_before_4am(client, clock):
    clock.now = datetime(2026, 12, 22, 1, 30)  # 1:30 AM Tuesday still counts as Monday.
    cat, _ = ids(client)
    assert add(client, amount="40", category_id=cat[("expense", "Food")]).json()["day"] == "2026-12-21"


def test_spending_is_expenses_minus_refunds_and_ignores_transfers(client):
    cat, meth = ids(client)
    food, shop, sal = cat[("expense", "Food")], cat[("expense", "Shopping")], cat[("income", "Salary")]
    add(client, kind="expense", amount="180", category_id=food)
    add(client, kind="expense", amount="2,000", category_id=shop)
    add(client, kind="refund", amount="500", category_id=shop)
    add(client, kind="income", amount="52,000", category_id=sal)
    add(client, kind="transfer", amount="1,000", method_id=meth["Bank"], to_method_id=meth["Cash"])
    add(client, kind="expense", amount="99.99", category_id=food, day="2026-11-30")  # Last month.
    money_today = client.get("/api/v1/today").json()["money"]
    assert money_today["spent_today"] == 18000 + 200000 - 50000
    assert money_today["spent_month"] == 168000 and money_today["month"] == "2026-12"
    assert money_today["currency"] == "INR" and len(money_today["today_entries"]) == 5
    page = client.get(f"{M}/entries", params={"start": "2026-12-01", "end": "2026-12-31"}).json()
    assert page["totals"] == {"spent": 168000, "income": 5200000} and page["total"] == 5


def test_today_keeps_its_existing_fields(client):
    body = client.get("/api/v1/today").json()
    assert {"day", "updated_at", "habits", "not_scheduled", "tasks", "money"} <= body.keys()


# ---- g: entries API --------------------------------------------------------------

def test_filters_search_and_pages(client):
    cat, meth = ids(client)
    food, travel = cat[("expense", "Food")], cat[("expense", "Travel")]
    for i in range(7):
        add(client, amount=str(10 + i), category_id=food, method_id=meth["UPI"], description=f"Snack {i}",
            day=f"2026-12-{10 + i:02d}")
    add(client, amount="500", category_id=travel, method_id=meth["Cash"], description="Bus pass", note="monthly 50%_off")
    get = lambda **p: client.get(f"{M}/entries", params=p).json()  # noqa: E731
    assert get(category_id=travel)["total"] == 1
    assert get(method_id=meth["UPI"])["total"] == 7
    assert [e["description"] for e in get(q="bus")["entries"]] == ["Bus pass"]
    assert get(q="travel")["total"] == 1  # Category names match too.
    assert get(q="50%_")["total"] == 1 and get(q="%")["total"] == 1 and get(q="_")["total"] == 1
    assert get(q="nothing like this")["total"] == 0
    p1 = get(limit=3)
    assert len(p1["entries"]) == 3 and p1["next_offset"] == 3 and p1["total"] == 8
    days = [e["day"] for e in p1["entries"]]
    assert days == sorted(days, reverse=True)  # Newest first.
    last = get(limit=3, offset=6)
    assert len(last["entries"]) == 2 and last["next_offset"] is None
    assert get(start="2026-12-12", end="2026-12-13")["total"] == 2


def test_edit_and_delete(client):
    cat, meth = ids(client)
    e = add(client, amount="180", category_id=cat[("expense", "Food")], method_id=meth["UPI"]).json()
    r = client.patch(f"{M}/entries/{e['id']}", json={"amount": "200.5", "description": "Dinner"}).json()
    assert (r["amount"], r["description"], r["category"]["name"]) == (20050, "Dinner", "Food")
    assert client.patch(f"{M}/entries/{e['id']}", json={"category_id": cat[("income", "Salary")]}).status_code == 422
    t = client.patch(f"{M}/entries/{e['id']}", json={"kind": "transfer", "method_id": meth["Bank"],
                                                    "to_method_id": meth["Cash"]}).json()
    assert (t["kind"], t["category"], t["to_method"]) == ("transfer", None, "Cash")
    assert client.patch(f"{M}/entries/{e['id']}", json={"day": "2027-01-01"}).status_code == 422
    assert client.delete(f"{M}/entries/{e['id']}").status_code == 204
    assert client.delete(f"{M}/entries/{e['id']}").status_code == 404
    assert client.patch(f"{M}/entries/{e['id']}", json={"note": "x"}).status_code == 404


# ---- h: categories, methods, settings -----------------------------------------------

def test_categories_and_methods_can_be_renamed_added_reordered_and_hidden(client):
    cat, meth = ids(client)
    food = cat[("expense", "Food")]
    add(client, amount="50", category_id=food)
    assert client.patch(f"{M}/categories/{food}", json={"name": "Eating out", "sort": 20}).json()["name"] == "Eating out"
    new = client.post(f"{M}/categories", json={"name": "Pets", "picture": "house", "color": "#123abc"}).json()
    assert (new["kind"], new["sort"]) == ("expense", 21)  # After Food, moved to 20.
    assert client.post(f"{M}/categories", json={"name": "Bad", "color": "red"}).status_code == 422
    assert client.post(f"{M}/categories", json={"name": "Bad", "picture": "../x"}).status_code == 422
    # Used categories are hidden, never deleted, and old entries keep them.
    client.patch(f"{M}/categories/{food}", json={"archived": True})
    assert food not in [c["id"] for c in client.get(f"{M}/categories").json()]
    assert food in [c["id"] for c in client.get(f"{M}/categories", params={"include_archived": True}).json()]
    assert client.get(f"{M}/entries").json()["entries"][0]["category"]["name"] == "Eating out"
    assert add(client, amount="5", category_id=food).status_code == 422  # Hidden: not for new entries.

    m = client.post(f"{M}/methods", json={"name": "Wallet"}).json()
    assert m["sort"] == 4
    client.patch(f"{M}/methods/{meth['Card']}", json={"archived": True, "name": "Old card"})
    assert [x["name"] for x in client.get(f"{M}/methods").json()] == ["UPI", "Cash", "Bank", "Wallet"]
    assert client.patch(f"{M}/methods/999", json={"name": "x"}).status_code == 404


def test_currency_setting(client):
    assert client.patch("/api/v1/settings", json={"currency": "USD"}).json() == {"currency": "USD"}
    assert client.get("/api/v1/today").json()["money"]["currency"] == "USD"
    for bad in ["usd", "US", "DOLLARS", ""]:
        assert client.patch("/api/v1/settings", json={"currency": bad}).status_code == 422


def test_money_needs_the_token(client):
    for path in (f"{M}/entries", f"{M}/categories", f"{M}/methods", "/api/v1/settings"):
        assert client.get(path, headers={"Authorization": "Bearer wrong"}).status_code == 401


# ---- n: accounts with balances (D23) ------------------------------------------------

def balances(client, include_archived=False):
    q = "?include_archived=true" if include_archived else ""
    return {m["name"]: m["balance"] for m in client.get(f"{M}/methods{q}").json()}


def test_upgrade_to_accounts_keeps_money_entries(tmp_path):
    db = tmp_path / "v3.db"
    conn = connect(db)
    for i, m in enumerate(MIGRATIONS[:3]):
        conn.executescript("BEGIN;" + m + f"; PRAGMA user_version = {i + 1}; COMMIT;")
    conn.execute("INSERT INTO money_entry (kind, amount, day, category_id, method_id, created_at, updated_at)"
                 " VALUES ('expense', 18000, '2026-12-21', 1, 1, 'x', 'x')")
    conn.commit()
    before = conn.execute("SELECT * FROM money_entry").fetchall()
    conn.close()
    migrate(db)
    conn = connect(db)
    assert conn.execute("SELECT * FROM money_entry").fetchall() == before
    assert conn.execute("SELECT opening_balance FROM payment_method WHERE id = 1").fetchone()[0] == 0
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(MIGRATIONS)
    conn.close()


def test_balances_follow_every_kind_of_entry(client):
    cat, meth = ids(client)
    assert set(balances(client).values()) == {0}
    add(client, kind="income", amount="50,000", category_id=cat[("income", "Salary")], method_id=meth["Bank"])
    add(client, kind="expense", amount="180", category_id=cat[("expense", "Food")], method_id=meth["UPI"])
    add(client, kind="refund", amount="80", category_id=cat[("expense", "Food")], method_id=meth["UPI"])
    add(client, kind="transfer", amount="2,000.50", method_id=meth["Bank"], to_method_id=meth["Cash"])
    add(client, kind="expense", amount="99", category_id=cat[("expense", "Fun")])  # No account: no balance moves.
    assert balances(client) == {"UPI": -10000, "Cash": 200050, "Card": 0, "Bank": 5000000 - 200050}


def test_setting_the_balance_now_keeps_the_entries(client):
    cat, meth = ids(client)
    add(client, kind="expense", amount="500", category_id=cat[("expense", "Travel")], method_id=meth["Bank"])
    r = client.patch(f"{M}/methods/{meth['Bank']}", json={"balance": "12,500"})
    assert r.status_code == 200
    assert (r.json()["balance"], r.json()["opening_balance"]) == (1250000, 1300000)
    add(client, kind="expense", amount="100", category_id=cat[("expense", "Travel")], method_id=meth["Bank"])
    assert balances(client)["Bank"] == 1240000
    # A credit card can be owed money; a balance may be zero or negative.
    assert client.patch(f"{M}/methods/{meth['Card']}", json={"balance": "-2,000"}).json()["balance"] == -200000
    assert client.patch(f"{M}/methods/{meth['Card']}", json={"balance": "0"}).json()["balance"] == 0
    for bad in ("abc", "1.234", "--5"):
        assert client.patch(f"{M}/methods/{meth['Card']}", json={"balance": bad}).status_code == 422
    # A new account can start with a balance; a hidden one keeps its balance.
    new = client.post(f"{M}/methods", json={"name": "Savings", "balance": "1,00,000"}).json()
    assert new["balance"] == 10000000
    client.patch(f"{M}/methods/{new['id']}", json={"archived": True})
    assert "Savings" not in balances(client)
    assert balances(client, include_archived=True)["Savings"] == 10000000
