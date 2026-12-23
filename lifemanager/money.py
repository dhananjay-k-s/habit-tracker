"""Money: entries, categories, payment methods and settings (plan 4.1, D22).

Amounts are whole paise (1 rupee = 100 paise) and are never floats. Spending is
expenses minus refunds; transfers move money between methods and count as
neither spending nor income.
"""

import csv
import io
import re
import sqlite3
from datetime import date, timedelta

from .db import now_iso
from .habits import NotFound

KINDS = ("expense", "income", "refund", "transfer")
MAX_PAISE = 99_99_99_999_99  # ₹99,99,99,999.99, far above anything real.
PAGE_SIZE = 50


class Invalid(Exception):
    """A rule was broken; the message is shown to the owner as it is."""


# ---- Amounts -------------------------------------------------------------------

AMOUNT_RE = re.compile(r"^(\d+)(?:\.(\d{1,2}))?$")


def parse_amount(text: str) -> int:
    """Typed text to paise: "180" -> 18000, "1,20,000.5" -> 12000050.
    Refuses negatives, zero, more than two decimals and anything that isn't a number."""
    cleaned = re.sub(r"[\s,₹]", "", str(text))
    if cleaned.startswith("."):
        cleaned = "0" + cleaned
    m = AMOUNT_RE.match(cleaned)
    if not m:
        if re.match(r"^\d+\.\d{3,}$", cleaned):
            raise Invalid("Use at most two decimal places")
        raise Invalid("Enter an amount, like 180 or 99.50")
    paise = int(m.group(1)) * 100 + int((m.group(2) or "0").ljust(2, "0"))
    if paise <= 0:
        raise Invalid("The amount must be more than zero")
    if paise > MAX_PAISE:
        raise Invalid("That amount is too large")
    return paise


SIGNED_RE = re.compile(r"^([-−]?)(\d+)(?:\.(\d{1,2}))?$")


def parse_balance(text: str) -> int:
    """An account balance to paise. Unlike an amount it may be zero or negative
    ("-2,500" for a credit card that is owed)."""
    cleaned = re.sub(r"[\s,₹]", "", str(text))
    cleaned = re.sub(r"^([-−]?)\.", r"\g<1>0.", cleaned)
    m = SIGNED_RE.match(cleaned)
    if not m:
        if re.match(r"^[-−]?\d+\.\d{3,}$", cleaned):
            raise Invalid("Use at most two decimal places")
        raise Invalid("Enter a balance, like 12,500 or -2,000")
    paise = int(m.group(2)) * 100 + int((m.group(3) or "0").ljust(2, "0"))
    if paise > MAX_PAISE:
        raise Invalid("That balance is too large")
    return -paise if m.group(1) else paise


# ---- Settings --------------------------------------------------------------------

def get_settings(conn) -> dict:
    return {row["key"]: row["value"] for row in conn.execute("SELECT key, value FROM setting")}


def set_setting(conn, key: str, value: str) -> None:
    with conn:
        conn.execute("INSERT INTO setting (key, value) VALUES (?, ?)"
                     " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


# ---- Categories and methods --------------------------------------------------------

def category_dict(row) -> dict:
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "picture": row["picture"],
            "color": row["color"], "sort": row["sort"], "archived": row["archived_at"] is not None}


def method_dict(row, balances: dict | None = None) -> dict:
    """An account (payment method, D23). `balance` is in paise, as of now."""
    d = {"id": row["id"], "name": row["name"], "sort": row["sort"], "archived": row["archived_at"] is not None,
         "opening_balance": row["opening_balance"]}
    if balances is not None:
        d["balance"] = row["opening_balance"] + balances.get(row["id"], 0)
    return d


# Money each entry moves into (+) or out of (−) the account in method_id.
MOVEMENT_SQL = """
SELECT account, SUM(change) FROM (
    SELECT method_id AS account,
           CASE WHEN kind IN ('income', 'refund') THEN amount ELSE -amount END AS change
    FROM money_entry WHERE method_id IS NOT NULL
    UNION ALL
    SELECT to_method_id, amount FROM money_entry WHERE kind = 'transfer'
) GROUP BY account
"""


def movements(conn) -> dict[int, int]:
    """For each account, the total its entries moved in (+) or out (−), in paise."""
    return {row[0]: row[1] for row in conn.execute(MOVEMENT_SQL)}


def _list(conn, table: str, include_archived: bool) -> list[sqlite3.Row]:
    where = "" if include_archived else " WHERE archived_at IS NULL"
    order = " ORDER BY kind DESC, sort, id" if table == "category" else " ORDER BY sort, id"
    return conn.execute(f"SELECT * FROM {table}{where}{order}").fetchall()


def list_categories(conn, include_archived=False):
    return _list(conn, "category", include_archived)


def list_methods(conn, include_archived=False):
    return _list(conn, "payment_method", include_archived)


def _get(conn, table: str, row_id: int, what: str) -> sqlite3.Row:
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?", (row_id,)).fetchone()
    if not row:
        raise NotFound(f"Unknown {what}")
    return row


def get_category(conn, cid):
    return _get(conn, "category", cid, "category")


def get_method(conn, mid):
    return _get(conn, "payment_method", mid, "payment method")


def _next_sort(conn, table: str, where: str = "", args: tuple = ()) -> int:
    return conn.execute(f"SELECT COALESCE(MAX(sort), -1) + 1 FROM {table}{where}", args).fetchone()[0]


def create_category(conn, name: str, kind: str, picture: str, color: str):
    with conn:
        sort = _next_sort(conn, "category", " WHERE kind = ?", (kind,))
        cur = conn.execute("INSERT INTO category (name, kind, picture, color, sort, created_at)"
                           " VALUES (?, ?, ?, ?, ?, ?)", (name, kind, picture, color, sort, now_iso()))
    return get_category(conn, cur.lastrowid)


def create_method(conn, name: str, balance: str | None = None):
    opening = parse_balance(balance) if balance not in (None, "") else 0
    with conn:
        cur = conn.execute("INSERT INTO payment_method (name, sort, opening_balance, created_at) VALUES (?, ?, ?, ?)",
                           (name, _next_sort(conn, "payment_method"), opening, now_iso()))
    return get_method(conn, cur.lastrowid)


def _update(conn, table: str, row_id: int, changes: dict, allowed: tuple) -> None:
    fields = {k: v for k, v in changes.items() if k in allowed}
    if "archived" in changes:  # Hidden, never deleted: old entries keep their category.
        fields["archived_at"] = now_iso() if changes["archived"] else None
    if fields:
        cols = ", ".join(f"{k} = ?" for k in fields)
        with conn:
            conn.execute(f"UPDATE {table} SET {cols} WHERE id = ?", (*fields.values(), row_id))


def update_category(conn, cid: int, changes: dict):
    get_category(conn, cid)
    _update(conn, "category", cid, changes, ("name", "picture", "color", "sort"))
    return get_category(conn, cid)


def update_method(conn, mid: int, changes: dict):
    get_method(conn, mid)
    changes = dict(changes)
    if changes.get("balance") not in (None, ""):
        # The owner types the balance they see today; keep the entries and set the start to match.
        changes["opening_balance"] = parse_balance(changes.pop("balance")) - movements(conn).get(mid, 0)
    _update(conn, "payment_method", mid, changes, ("name", "sort", "opening_balance"))
    return get_method(conn, mid)


# ---- Entries ---------------------------------------------------------------------

ENTRY_SELECT = """
SELECT e.*, c.name AS category_name, c.picture AS category_picture, c.color AS category_color,
       m.name AS method_name, t.name AS to_method_name
FROM money_entry e
LEFT JOIN category c ON c.id = e.category_id
LEFT JOIN payment_method m ON m.id = e.method_id
LEFT JOIN payment_method t ON t.id = e.to_method_id
"""


def entry_dict(row) -> dict:
    return {
        "id": row["id"], "kind": row["kind"], "amount": row["amount"], "day": row["day"],
        "category_id": row["category_id"], "method_id": row["method_id"], "to_method_id": row["to_method_id"],
        "description": row["description"], "note": row["note"],
        "category": None if row["category_id"] is None else
        {"id": row["category_id"], "name": row["category_name"], "picture": row["category_picture"],
         "color": row["category_color"]},
        "method": row["method_name"], "to_method": row["to_method_name"],
        "created_at": row["created_at"], "updated_at": row["updated_at"],
    }


def get_entry(conn, eid: int) -> sqlite3.Row:
    row = conn.execute(ENTRY_SELECT + " WHERE e.id = ?", (eid,)).fetchone()
    if not row:
        raise NotFound("Unknown entry")
    return row


def check_entry(conn, e: dict, today: date, new: bool) -> None:
    """The rules for a whole entry (plan 4.1f). `new` refuses hidden categories and methods."""
    try:
        _check_entry(conn, e, today, new)
    except NotFound as err:  # An unknown category or method is a bad entry, not a missing page.
        raise Invalid(str(err)) from None


def _check_entry(conn, e: dict, today: date, new: bool) -> None:
    if e["kind"] not in KINDS:
        raise Invalid("Unknown kind of entry")
    if date.fromisoformat(e["day"]) > today:
        raise Invalid("The date can't be in the future")
    if e["kind"] == "transfer":
        if e.get("category_id") is not None:
            raise Invalid("A transfer has no category")
        if e.get("method_id") is None or e.get("to_method_id") is None:
            raise Invalid("A transfer needs a 'from' and a 'to' payment method")
        if e["method_id"] == e["to_method_id"]:
            raise Invalid("Transfer between two different payment methods")
    else:
        if e.get("to_method_id") is not None:
            raise Invalid("Only a transfer has a 'to' payment method")
        if e.get("category_id") is None:
            raise Invalid("Choose a category")
        cat = get_category(conn, e["category_id"])
        need = "income" if e["kind"] == "income" else "expense"
        if cat["kind"] != need:
            raise Invalid(f"{'Income' if need == 'income' else 'An expense or refund'} needs an {need} category")
        if new and cat["archived_at"]:
            raise Invalid("That category is hidden")
    for key in ("method_id", "to_method_id"):
        if e.get(key) is not None:
            m = get_method(conn, e[key])
            if new and m["archived_at"]:
                raise Invalid("That payment method is hidden")


def create_entry(conn, data: dict, today: date) -> sqlite3.Row:
    e = {"category_id": None, "method_id": None, "to_method_id": None, "description": "", "note": "", **data}
    day = e.get("day") or today
    e["day"] = day.isoformat() if isinstance(day, date) else day  # Defaults to the app's day (4 AM rule).
    check_entry(conn, e, today, new=True)
    stamp = now_iso()
    with conn:
        cur = conn.execute(
            "INSERT INTO money_entry (kind, amount, day, category_id, method_id, to_method_id,"
            " description, note, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (e["kind"], e["amount"], e["day"], e["category_id"], e["method_id"], e["to_method_id"],
             e["description"], e["note"], stamp, stamp))
    return get_entry(conn, cur.lastrowid)


FIELDS = ("kind", "amount", "day", "category_id", "method_id", "to_method_id", "description", "note")


def update_entry(conn, eid: int, changes: dict, today: date) -> sqlite3.Row:
    row = get_entry(conn, eid)
    e = {k: row[k] for k in FIELDS}
    if "day" in changes and isinstance(changes["day"], date):
        changes = {**changes, "day": changes["day"].isoformat()}
    e.update({k: v for k, v in changes.items() if k in FIELDS})
    if e["kind"] == "transfer" and "kind" in changes:
        e["category_id"] = changes.get("category_id")  # Switching to a transfer drops the category.
    if e["kind"] != "transfer" and "kind" in changes:
        e["to_method_id"] = changes.get("to_method_id")
    check_entry(conn, e, today, new=False)
    with conn:
        conn.execute(
            "UPDATE money_entry SET kind = ?, amount = ?, day = ?, category_id = ?, method_id = ?,"
            " to_method_id = ?, description = ?, note = ?, updated_at = ? WHERE id = ?",
            (*(e[k] for k in FIELDS), now_iso(), eid))
    return get_entry(conn, eid)


def delete_entry(conn, eid: int) -> None:
    get_entry(conn, eid)
    with conn:
        conn.execute("DELETE FROM money_entry WHERE id = ?", (eid,))


def _filters(f: dict) -> tuple[str, list]:
    where, args = [], []
    if f.get("start"):
        where.append("e.day >= ?"); args.append(f["start"].isoformat())
    if f.get("end"):
        where.append("e.day <= ?"); args.append(f["end"].isoformat())
    if f.get("category_id"):
        where.append("e.category_id = ?"); args.append(f["category_id"])
    if f.get("method_id"):
        where.append("(e.method_id = ? OR e.to_method_id = ?)"); args += [f["method_id"]] * 2
    if f.get("kind"):
        where.append("e.kind = ?"); args.append(f["kind"])
    if f.get("q"):
        like = "%" + f["q"].replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        where.append("(e.description LIKE ? ESCAPE '\\' OR e.note LIKE ? ESCAPE '\\' OR c.name LIKE ? ESCAPE '\\')")
        args += [like] * 3
    return (" WHERE " + " AND ".join(where)) if where else "", args


def list_entries(conn, f: dict, offset: int = 0, limit: int = PAGE_SIZE) -> dict:
    where, args = _filters(f)
    rows = conn.execute(ENTRY_SELECT + where + " ORDER BY e.day DESC, e.id DESC LIMIT ? OFFSET ?",
                        (*args, limit + 1, offset)).fetchall()
    totals = conn.execute(
        "SELECT COUNT(*) AS n,"
        " COALESCE(SUM(CASE e.kind WHEN 'expense' THEN e.amount WHEN 'refund' THEN -e.amount END), 0) AS spent,"
        " COALESCE(SUM(CASE WHEN e.kind = 'income' THEN e.amount END), 0) AS income"
        " FROM money_entry e LEFT JOIN category c ON c.id = e.category_id" + where, args).fetchone()
    more = len(rows) > limit
    return {
        "entries": [entry_dict(r) for r in rows[:limit]],
        "total": totals["n"],
        "next_offset": offset + limit if more else None,
        "totals": {"spent": totals["spent"], "income": totals["income"]},
    }


def spent(conn, start: date, end: date) -> int:
    """Expenses minus refunds from start to end, inclusive."""
    return conn.execute(
        "SELECT COALESCE(SUM(CASE kind WHEN 'expense' THEN amount WHEN 'refund' THEN -amount END), 0)"
        " FROM money_entry WHERE day BETWEEN ? AND ?", (start.isoformat(), end.isoformat())).fetchone()[0]


def for_today(conn, today: date) -> dict:
    """The `money` field of /today (plan 4.1m, 4.2d). Fields are only ever added."""
    month_start = today.replace(day=1)
    month = month_start.strftime("%Y-%m")
    rows = conn.execute(ENTRY_SELECT + " WHERE e.day = ? ORDER BY e.id DESC", (today.isoformat(),)).fetchall()
    spent_month = spent(conn, month_start, today)
    plan = budgets(conn, month)
    limit = sum(b["limit"] for b in plan)
    warn = sorted((b for b in plan if b["state"] != "ok"), key=lambda b: b["spent"] / b["limit"], reverse=True)
    return {
        "currency": get_settings(conn).get("currency", "INR"),
        "spent_today": spent(conn, today, today),
        "month": month,
        "spent_month": spent_month,
        "today_entries": [entry_dict(r) for r in rows],
        # The month line "₹20,380 of ₹25,500": all spending against the sum of the limits.
        "budget": {"limit": limit, "state": budget_state(spent_month, limit)} if limit else None,
        "budget_alerts": warn[:2],
    }


# ---- Periods and summaries (plan 4.2a, b) ------------------------------------------

PERIODS = ("day", "week", "month")


def month_bounds(d: date) -> tuple[date, date]:
    start = d.replace(day=1)
    nxt = (start + timedelta(days=32)).replace(day=1)
    return start, nxt - timedelta(days=1)


def period_range(period: str, anchor: date) -> tuple[date, date]:
    """The day, the week (Monday to Sunday) or the month that holds `anchor`."""
    if period == "day":
        return anchor, anchor
    if period == "week":
        start = anchor - timedelta(days=anchor.weekday())
        return start, start + timedelta(days=6)
    if period == "month":
        return month_bounds(anchor)
    raise Invalid("Period must be day, week or month")


def _income(conn, start: date, end: date) -> int:
    return conn.execute("SELECT COALESCE(SUM(amount), 0) FROM money_entry WHERE kind = 'income'"
                        " AND day BETWEEN ? AND ?", (start.isoformat(), end.isoformat())).fetchone()[0]


def summary(conn, period: str, anchor: date) -> dict:
    """Income, spending, what is left and spending by category for one period, and the
    period before it. Transfers count as neither; refunds reduce their category."""
    start, end = period_range(period, anchor)
    prev_start, prev_end = period_range(period, start - timedelta(days=1))
    rows = conn.execute(
        "SELECT c.id, c.name, c.picture, c.color,"
        " SUM(CASE e.kind WHEN 'expense' THEN e.amount ELSE -e.amount END) AS spent"
        " FROM money_entry e JOIN category c ON c.id = e.category_id"
        " WHERE e.kind IN ('expense', 'refund') AND e.day BETWEEN ? AND ?"
        " GROUP BY c.id HAVING spent != 0 ORDER BY spent DESC, c.sort",
        (start.isoformat(), end.isoformat())).fetchall()
    income, out = _income(conn, start, end), spent(conn, start, end)
    return {
        "period": period, "start": start.isoformat(), "end": end.isoformat(),
        "income": income, "spent": out, "left": income - out,
        "by_category": [{"id": r["id"], "name": r["name"], "picture": r["picture"], "color": r["color"],
                         "spent": r["spent"]} for r in rows],
        "previous": {"start": prev_start.isoformat(), "end": prev_end.isoformat(),
                     "income": _income(conn, prev_start, prev_end), "spent": spent(conn, prev_start, prev_end)},
    }


def trend(conn, last_month: date, months: int = 12) -> list[dict]:
    """Spending and income for each of the `months` months up to the one holding
    `last_month`, oldest first, with empty months as zero."""
    first = last_month.replace(day=1)
    for _ in range(months - 1):
        first = (first - timedelta(days=1)).replace(day=1)
    end = month_bounds(last_month)[1]
    got = {r[0]: (r[1], r[2]) for r in conn.execute(
        "SELECT substr(day, 1, 7),"
        " COALESCE(SUM(CASE kind WHEN 'expense' THEN amount WHEN 'refund' THEN -amount END), 0),"
        " COALESCE(SUM(CASE WHEN kind = 'income' THEN amount END), 0)"
        " FROM money_entry WHERE day BETWEEN ? AND ? GROUP BY 1", (first.isoformat(), end.isoformat()))}
    out, m = [], first
    for _ in range(months):
        key = m.strftime("%Y-%m")
        s, i = got.get(key, (0, 0))
        out.append({"month": key, "spent": s, "income": i})
        m = month_bounds(m)[1] + timedelta(days=1)
    return out


# ---- Budgets (plan 4.2c) ------------------------------------------------------------

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def budget_state(spent_: int, limit: int) -> str:
    """'over' above 100%, 'near' from 90% up to 100%, else 'ok'. Whole-number maths, no floats."""
    if spent_ > limit:
        return "over"
    if spent_ * 10 >= limit * 9:
        return "near"
    return "ok"


def _month(month: str) -> date:
    if not MONTH_RE.match(month or ""):
        raise Invalid("Month must look like 2026-12")
    return date(int(month[:4]), int(month[5:]), 1)


def budgets(conn, month: str) -> list[dict]:
    """Each expense category's limit for `month`: its own, or else the latest earlier one.
    A limit of 0 means "no limit from that month on" and is left out."""
    start, end = month_bounds(_month(month))
    rows = conn.execute(
        "SELECT c.id, c.name, c.picture, c.color, c.archived_at, b.amount, b.month AS from_month,"
        " COALESCE((SELECT SUM(CASE e.kind WHEN 'expense' THEN e.amount ELSE -e.amount END)"
        "   FROM money_entry e WHERE e.category_id = c.id AND e.kind IN ('expense', 'refund')"
        "   AND e.day BETWEEN ? AND ?), 0) AS spent"
        " FROM category c JOIN budget b ON b.category_id = c.id"
        " WHERE c.kind = 'expense' AND b.month = (SELECT MAX(month) FROM budget"
        "   WHERE category_id = c.id AND month <= ?)"
        " ORDER BY c.sort, c.id", (start.isoformat(), end.isoformat(), month)).fetchall()
    return [{
        "category": {"id": r["id"], "name": r["name"], "picture": r["picture"], "color": r["color"],
                     "archived": r["archived_at"] is not None},
        "limit": r["amount"], "spent": r["spent"], "left": r["amount"] - r["spent"],
        "state": budget_state(r["spent"], r["amount"]),
        "from_month": r["from_month"], "own": r["from_month"] == month,
    } for r in rows if r["amount"] > 0]


def set_budget(conn, category_id: int, month: str, amount: str | None) -> None:
    """Set a category's monthly limit from `month` on. `amount` None removes it from
    `month` on: the row is deleted, or set to 0 when an earlier limit would carry on."""
    _month(month)
    cat = get_category(conn, category_id)
    if cat["kind"] != "expense":
        raise Invalid("Budgets are for spending categories")
    with conn:
        if amount not in (None, ""):
            conn.execute("INSERT INTO budget (category_id, month, amount) VALUES (?, ?, ?)"
                         " ON CONFLICT(category_id, month) DO UPDATE SET amount = excluded.amount",
                         (category_id, month, parse_amount(amount)))
            return
        conn.execute("DELETE FROM budget WHERE category_id = ? AND month = ?", (category_id, month))
        earlier = conn.execute("SELECT amount FROM budget WHERE category_id = ? AND month < ?"
                               " ORDER BY month DESC LIMIT 1", (category_id, month)).fetchone()
        if earlier and earlier[0] > 0:
            conn.execute("INSERT INTO budget (category_id, month, amount) VALUES (?, ?, 0)", (category_id, month))


# ---- CSV export (plan 4.2e) -----------------------------------------------------------

CSV_HEADER = ["Date", "Kind", "Amount", "Currency", "Category", "Account", "To account", "Description", "Note"]


def _cell(text: str) -> str:
    """A spreadsheet runs a cell starting with = + - @ (or a tab or return) as a formula.
    A leading apostrophe makes it plain text."""
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def export_csv(conn, start: date | None, end: date | None) -> str:
    where, args = _filters({"start": start, "end": end})
    rows = conn.execute(ENTRY_SELECT + where + " ORDER BY e.day, e.id", args).fetchall()
    currency = get_settings(conn).get("currency", "INR")
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_HEADER)
    for r in rows:
        w.writerow([r["day"], r["kind"], f"{r['amount'] // 100}.{r['amount'] % 100:02d}", currency,
                    *(_cell(r[k] or "") for k in ("category_name", "method_name", "to_method_name",
                                                   "description", "note"))])
    return buf.getvalue()
