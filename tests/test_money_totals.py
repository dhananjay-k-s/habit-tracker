"""Totals, budgets and export (plan 4.2 a, c, d, e). Made-up amounts only.

The sample month, worked by hand (December 2026; today is Mon 21 Dec, 10:00):

  income   1 Dec  Salary          50,000.00   Bank
  expense  5 Dec  Bills            3,900.00   Bank
  expense 20 Dec  Food               180.00   UPI
  expense 21 Dec  Food               420.50   UPI
  refund  21 Dec  Food               100.50   UPI     -> Food spent 180 + 420.50 - 100.50 = 500.00
  transfer 21 Dec Bank -> Cash     2,000.00           -> neither spending nor income
  expense  1 Dec at 1 AM (the app's day is still 30 Nov, D8)  Fun  999.00 -> November

  December: income 50,000.00; spent 3,900 + 500 = 4,400.00; left 45,600.00
  By category: Bills 3,900.00, Food 500.00
  Week of Mon 21 Dec: spent 420.50 - 100.50 = 320.00. Day 20 Dec: 180.00
  November: spent 999.00
"""
from datetime import datetime

import pytest

from lifemanager.money import budget_state

M = "/api/v1/money"


@pytest.fixture
def sample(client, clock):
    cats = {(c["kind"], c["name"]): c["id"] for c in client.get(f"{M}/categories").json()}
    acc = {m["name"]: m["id"] for m in client.get(f"{M}/methods").json()}

    def add(kind, amount, day=None, cat=None, method=None, to=None):
        body = {"kind": kind, "amount": amount, "method_id": acc.get(method), "to_method_id": acc.get(to)}
        if cat:
            body["category_id"] = cats[("income" if kind == "income" else "expense", cat)]
        if day:
            body["day"] = day
        r = client.post(f"{M}/entries", json=body)
        assert r.status_code == 201, r.text
        return r.json()

    now = clock.now
    clock.now = datetime(2026, 12, 1, 1, 0)  # 1 AM on 1 Dec: the app's day is 30 Nov.
    assert add("expense", "999", cat="Fun", method="Cash")["day"] == "2026-11-30"
    clock.now = now
    add("income", "50,000", "2026-12-01", "Salary", "Bank")
    add("expense", "3,900", "2026-12-05", "Bills", "Bank")
    add("expense", "180", "2026-12-20", "Food", "UPI")
    add("expense", "420.50", "2026-12-21", "Food", "UPI")
    add("refund", "100.50", "2026-12-21", "Food", "UPI")
    add("transfer", "2,000", "2026-12-21", method="Bank", to="Cash")
    return cats


def test_month_totals_match_the_hand_worked_sample(client, sample):
    s = client.get(f"{M}/summary?period=month").json()
    assert (s["start"], s["end"]) == ("2026-12-01", "2026-12-31")
    assert (s["income"], s["spent"], s["left"]) == (5000000, 440000, 4560000)
    assert [(c["name"], c["spent"]) for c in s["by_category"]] == [("Bills", 390000), ("Food", 50000)]
    assert s["previous"] == {"start": "2026-11-01", "end": "2026-11-30", "income": 0, "spent": 99900}
    # The entry list agrees with the summary.
    t = client.get(f"{M}/entries?start=2026-12-01&end=2026-12-31").json()["totals"]
    assert (t["income"], t["spent"]) == (5000000, 440000)


def test_week_and_day_totals(client, sample):
    w = client.get(f"{M}/summary?period=week").json()
    assert (w["start"], w["end"], w["spent"], w["income"]) == ("2026-12-21", "2026-12-27", 32000, 0)
    assert w["previous"]["spent"] == 18000  # Mon 14 – Sun 20 Dec: the 180 on the 20th.
    d = client.get(f"{M}/summary?period=day&day=2026-12-20").json()
    assert (d["start"], d["end"], d["spent"]) == ("2026-12-20", "2026-12-20", 18000)
    assert client.get(f"{M}/summary?period=year").status_code == 422


def test_twelve_month_trend(client, sample):
    t = client.get(f"{M}/trend").json()
    assert len(t) == 12 and t[0]["month"] == "2026-01" and t[-1]["month"] == "2026-12"
    assert t[-1] == {"month": "2026-12", "spent": 440000, "income": 5000000}
    assert t[-2] == {"month": "2026-11", "spent": 99900, "income": 0}
    assert all(m["spent"] == 0 for m in t[:-2])


@pytest.mark.parametrize("spent,state", [(89, "ok"), (90, "near"), (100, "near"), (101, "over")])
def test_budget_warns_at_90_and_over_100_percent(spent, state):
    assert budget_state(spent * 100, 100 * 100) == state


def test_budget_states_through_the_api(client, sample):
    food = sample[("expense", "Food")]
    # Food spent 500.00: 555.56 is 89.99%, 555.55 is 90.00%, 500 is 100%, 495.04 is 101%.
    for limit, state in (("555.56", "ok"), ("555.55", "near"), ("500", "near"), ("495.04", "over")):
        b = client.put(f"{M}/budgets/{food}", json={"month": "2026-12", "amount": limit}).json()
        assert [(x["category"]["name"], x["spent"], x["state"]) for x in b] == [("Food", 50000, state)]


def test_budgets_carry_forward_and_can_end(client, sample):
    cats = sample
    food, fun = cats[("expense", "Food")], cats[("expense", "Fun")]
    client.put(f"{M}/budgets/{food}", json={"month": "2026-10", "amount": "8,000"})
    client.put(f"{M}/budgets/{fun}", json={"month": "2026-12", "amount": "1,000"})
    dec = {b["category"]["name"]: b for b in client.get(f"{M}/budgets?month=2026-12").json()}
    assert (dec["Food"]["limit"], dec["Food"]["from_month"], dec["Food"]["own"]) == (800000, "2026-10", False)
    assert dec["Fun"]["own"] is True
    assert [b["category"]["name"] for b in client.get(f"{M}/budgets?month=2026-11").json()] == ["Food"]
    # A new limit from a later month; earlier months keep the old one.
    client.put(f"{M}/budgets/{food}", json={"month": "2027-01", "amount": "9,000"})
    assert client.get(f"{M}/budgets?month=2027-03").json()[0]["limit"] == 900000
    assert client.get(f"{M}/budgets?month=2026-12").json()[0]["limit"] == 800000
    # Removing from 2027-02 on stops the carry-forward but keeps the past.
    client.put(f"{M}/budgets/{food}", json={"month": "2027-02", "amount": None})
    assert [b["category"]["name"] for b in client.get(f"{M}/budgets?month=2027-05").json()] == ["Fun"]
    assert client.get(f"{M}/budgets?month=2027-01").json()[0]["limit"] == 900000
    # Rules.
    salary = cats[("income", "Salary")]
    assert client.put(f"{M}/budgets/{salary}", json={"month": "2026-12", "amount": "1"}).status_code == 422
    assert client.put(f"{M}/budgets/{food}", json={"month": "2026-13", "amount": "1"}).status_code == 422
    assert client.put(f"{M}/budgets/{food}", json={"month": "2026-12", "amount": "0"}).status_code == 422
    assert client.put(f"{M}/budgets/9999", json={"month": "2026-12", "amount": "1"}).status_code == 404


def test_today_month_line_and_alerts(client, sample):
    cats = sample
    m = client.get("/api/v1/today").json()["money"]
    assert m["budget"] is None and m["budget_alerts"] == []
    client.put(f"{M}/budgets/{cats[('expense', 'Food')]}", json={"month": "2026-12", "amount": "520"})
    client.put(f"{M}/budgets/{cats[('expense', 'Bills')]}", json={"month": "2026-12", "amount": "3,000"})
    client.put(f"{M}/budgets/{cats[('expense', 'Fun')]}", json={"month": "2026-12", "amount": "2,000"})
    m = client.get("/api/v1/today").json()["money"]
    assert m["spent_month"] == 440000
    assert m["budget"] == {"limit": 552000, "state": "ok"}  # 4,400 of 5,520 = 79.7%.
    # Over first (Bills 130%), then near (Food 96%); Fun (0%) isn't a warning.
    assert [(a["category"]["name"], a["state"]) for a in m["budget_alerts"]] == [("Bills", "over"), ("Food", "near")]


def test_csv_export_is_safe_for_spreadsheets(client, sample):
    acc = {m["name"]: m["id"] for m in client.get(f"{M}/methods").json()}
    client.post(f"{M}/entries", json={"kind": "expense", "amount": "1", "day": "2026-12-21",
                                      "category_id": sample[("expense", "Fun")], "method_id": acc["Cash"],
                                      "description": "=HYPERLINK(\"http://example.invalid\")",
                                      "note": "@SUM(1)"})
    client.patch(f"{M}/methods/{acc['Cash']}", json={"name": "+Cash"})
    r = client.get(f"{M}/export.csv?start=2026-12-01&end=2026-12-31")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/csv")
    assert 'filename="life-manager-money-2026-12-01-to-2026-12-31.csv"' in r.headers["content-disposition"]
    import csv, io
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))
    assert rows[0] == ["Date", "Kind", "Amount", "Currency", "Category", "Account", "To account", "Description", "Note"]
    assert len(rows) == 1 + 7  # The 30 Nov entry is outside the range.
    assert rows[1] == ["2026-12-01", "income", "50000.00", "INR", "Salary", "Bank", "", "", ""]
    assert ["2026-12-21", "refund", "100.50", "INR", "Food", "UPI", "", "", ""] in rows
    assert ["2026-12-21", "transfer", "2000.00", "INR", "", "Bank", "'+Cash", "", ""] in rows
    last = rows[-1]
    assert (last[5], last[7], last[8]) == ("'+Cash", "'=HYPERLINK(\"http://example.invalid\")", "'@SUM(1)")
    assert client.get(f"{M}/export.csv", headers={"Authorization": "Bearer wrong"}).status_code == 401
