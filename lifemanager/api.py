"""HTTP routes for /api/v1. Every route except /health needs the bearer token."""

import hmac
import sqlite3
from datetime import date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from . import days as d
from . import reminders
from . import apple_reminders, habits, ideas, money, tasks, widget
from .db import connect

DayName = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)]
Slug = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")]
RemindAt = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]  # "HH:MM"


Picture = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{0,40}$")]
Colour = Annotated[str, StringConstraints(pattern=r"^(#[0-9a-fA-F]{6})?$")]


class HabitCreate(BaseModel):
    name: Name
    kind: Literal["check", "count"] = "check"
    target: int = Field(1, ge=1, le=1000)
    days: list[DayName] = Field(default_factory=lambda: list(d.WEEKDAYS), min_length=1)
    slug: Slug | None = None
    remind_at: RemindAt | None = None
    picture: Picture | None = None  # Guessed from the name when left out (4.3a).
    color: Colour | None = None


class HabitUpdate(BaseModel):
    name: Name | None = None
    kind: Literal["check", "count"] | None = None
    target: int | None = Field(None, ge=1, le=1000)
    days: list[DayName] | None = Field(None, min_length=1)
    sort: int | None = None
    archived: bool | None = None
    remind_at: RemindAt | None = None  # Send null to turn the reminder off.
    picture: Picture | None = None
    color: Colour | None = None


class LogSet(BaseModel):
    count: int = Field(ge=0, le=1000)


DueTime = Annotated[str, StringConstraints(pattern=r"^([01][0-9]|2[0-3]):[0-5][0-9]$")]


class TaskCreate(BaseModel):
    title: Title
    notes: Notes = ""
    due_day: date | None = None
    due_time: DueTime | None = None  # Only kept with a due_day.


class TaskUpdate(BaseModel):
    title: Title | None = None
    notes: Notes | None = None
    due_day: date | None = None
    due_time: DueTime | None = None
    done: bool | None = None


# ---- Apple Reminders sync (D28) -------------------------------------------------
# Long titles and notes are shortened, not refused, so one odd reminder never stops a sync.

class ReminderIn(BaseModel):
    id: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    title: Annotated[str, StringConstraints(max_length=20000)] = ""
    notes: Annotated[str, StringConstraints(max_length=200000)] = ""
    due_day: date | None = None
    due_time: DueTime | None = None
    done: bool = False
    completed_at: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")] | None = None


class Created(BaseModel):
    task_id: int
    reminder_id: Annotated[str, StringConstraints(min_length=1, max_length=300)]
    version: str | None = None


class Updated(BaseModel):
    task_id: int
    version: str | None = None


class Applied(BaseModel):
    created: list[Created] = Field(default_factory=list, max_length=5000)
    updated: list[Updated] = Field(default_factory=list, max_length=5000)
    missing: list[int] = Field(default_factory=list, max_length=5000)
    removed: list[Annotated[str, StringConstraints(max_length=300)]] = Field(default_factory=list, max_length=5000)


class SyncIn(BaseModel):
    reminders: list[ReminderIn] = Field(default_factory=list, max_length=10000)
    complete: bool = False  # True when the phone read every open reminder.
    applied: Applied = Field(default_factory=Applied)
    error: Annotated[str, StringConstraints(max_length=1000)] | None = None


# ---- Future updates (D29) -------------------------------------------------------

IdeaText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]


class IdeaIn(BaseModel):
    text: IdeaText


class IdeaUpdate(BaseModel):
    text: IdeaText | None = None
    done: bool | None = None


# ---- Money models (plan 4.1) ------------------------------------------------------

EntryKind = Literal["expense", "income", "refund", "transfer"]
AmountText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, max_length=120)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class EntryCreate(BaseModel):
    kind: EntryKind = "expense"
    amount: AmountText  # Typed text, e.g. "180" or "1,20,000.50"; turned into paise on the server.
    day: date | None = None
    category_id: int | None = None
    method_id: int | None = None
    to_method_id: int | None = None
    description: Description = ""
    note: Notes = ""


class EntryUpdate(BaseModel):
    kind: EntryKind | None = None
    amount: AmountText | None = None
    day: date | None = None
    category_id: int | None = None
    method_id: int | None = None
    to_method_id: int | None = None
    description: Description | None = None
    note: Notes | None = None


class CategoryCreate(BaseModel):
    name: Name
    kind: Literal["expense", "income"] = "expense"
    picture: Picture = ""
    color: Colour = ""


class CategoryUpdate(BaseModel):
    name: Name | None = None
    picture: Picture | None = None
    color: Colour | None = None
    sort: int | None = None
    archived: bool | None = None


class MethodCreate(BaseModel):
    name: Name
    balance: str | None = Field(None, max_length=24)  # Balance now, may be negative.


class MethodUpdate(BaseModel):
    name: Name | None = None
    balance: str | None = Field(None, max_length=24)
    sort: int | None = None
    archived: bool | None = None


class SettingsUpdate(BaseModel):
    currency: Currency | None = None


def require_token(request: Request, authorization: str = Header(default="")) -> None:
    token = request.app.state.settings.token
    if not token:
        raise HTTPException(status_code=503, detail="Server has no token configured")
    if not hmac.compare_digest(authorization.encode(), f"Bearer {token}".encode()):
        raise HTTPException(status_code=401, detail="Invalid token")


def get_conn(request: Request):
    conn = connect(request.app.state.settings.db_path)
    try:
        yield conn
    finally:
        conn.close()


def today(request: Request) -> date:
    now: datetime = request.app.state.clock()
    return d.logical_day(now, request.app.state.settings.day_starts_at_hour)


Conn = Annotated[sqlite3.Connection, Depends(get_conn)]
Today = Annotated[date, Depends(today)]

public = APIRouter(prefix="/api/v1")
router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_token)])


def not_found(fn, *args):
    try:
        return fn(*args)
    except habits.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


def money_call(fn, *args):
    try:
        return fn(*args)
    except money.Invalid as e:
        raise HTTPException(status_code=422, detail=str(e)) from None
    except habits.NotFound as e:
        raise HTTPException(status_code=404, detail=str(e)) from None


def pick_day(day: date | None, today_: date) -> date:
    if day is None:
        return today_
    if day > today_:
        raise HTTPException(status_code=422, detail="Cannot log a future day")
    return day


@public.get("/health")
def health() -> dict:
    return {"status": "ok"}


# ---- Today and widget ------------------------------------------------------

@router.get("/today")
def get_today(conn: Conn, today_: Today, request: Request) -> dict:
    rows = habits.list_habits(conn)
    hist = widget.histories(conn, today_, widget.PAGE_WEEKS)
    # 4.4a: each habit card draws a grid from history (one value per day from history_start).
    items = [{**habits.progress(conn, h, today_), "history": hist["habits"][h["id"]]} for h in rows]
    return {
        "day": today_.isoformat(),
        "history_start": hist["start"].isoformat(),
        "updated_at": request.app.state.clock().isoformat(timespec="seconds"),
        "habits": [h for h in items if h["scheduled"]],
        "not_scheduled": [h for h in items if not h["scheduled"]],
        "tasks": tasks.for_today(conn, today_),
        "money": money.for_today(conn, today_),
    }


@router.get("/widget/today")
def widget_today(conn: Conn, today_: Today, request: Request) -> dict:
    """Early-test response shape (decision D6), plus extra fields."""
    items = [habits.progress(conn, h, today_) for h in habits.list_habits(conn)]
    t = tasks.for_today(conn, today_)
    settings = request.app.state.settings
    now = request.app.state.clock()
    return {
        "day": today_.isoformat(),
        "updated_at": request.app.state.clock().isoformat(timespec="seconds"),
        "activities": [
            {"name": h["name"], "slug": h["slug"], "done": h["done"], "count": h["count"],
             "target": h["target"], "streak": h["streak"]}
            for h in items if h["scheduled"]
        ],
        "tasks_due": len(t["overdue"]) + len(t["today"]),
        # All open tasks, dated or not (the widget shows "1 due · 3 open").
        "tasks_open": conn.execute("SELECT COUNT(*) FROM task WHERE done_at IS NULL").fetchone()[0],
        "day_starts_at_hour": settings.day_starts_at_hour,
        # The widget script mirrors these as notifications on the phone (D21).
        "reminders": reminders.upcoming(conn, today_, now, settings.day_starts_at_hour),
        # 4.3: grids and pending tasks for the new widget (habits, history_start, overall, tasks).
        **widget.grids(conn, today_),
    }


# ---- Logging ---------------------------------------------------------------

def log_reply(habit, day: date, count: int) -> dict:
    return {"activity": habit["slug"], "day": day.isoformat(), "count": count,
            "target": habit["target"], "done": count >= habit["target"]}


@router.post("/log/{slug}")
def log_add(slug: str, conn: Conn, today_: Today, day: date | None = Query(None)) -> dict:
    habit = not_found(habits.get_by_slug, conn, slug)
    day = pick_day(day, today_)
    return log_reply(habit, day, habits.add(conn, habit, day, +1))


@router.delete("/log/{slug}")
def log_undo(slug: str, conn: Conn, today_: Today, day: date | None = Query(None)) -> dict:
    habit = not_found(habits.get_by_slug, conn, slug)
    day = pick_day(day, today_)
    return log_reply(habit, day, habits.add(conn, habit, day, -1))


@router.put("/habits/{habit_id}/log/{day}")
def log_set(habit_id: int, day: date, body: LogSet, conn: Conn, today_: Today) -> dict:
    habit = not_found(habits.get, conn, habit_id)
    day = pick_day(day, today_)
    return log_reply(habit, day, habits.set_count(conn, habit, day, body.count))


# ---- Habits ----------------------------------------------------------------

@router.get("/habits")
def list_habits(conn: Conn, include_archived: bool = False) -> list[dict]:
    return [habits.to_dict(h) for h in habits.list_habits(conn, include_archived)]


@router.post("/habits", status_code=201)
def create_habit(body: HabitCreate, conn: Conn) -> dict:
    row = habits.create(conn, body.name, body.kind, body.target, body.days, body.slug, body.remind_at,
                        body.picture or None, body.color or None)
    return habits.to_dict(row)


@router.patch("/habits/{habit_id}")
def update_habit(habit_id: int, body: HabitUpdate, conn: Conn) -> dict:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items()
               if v is not None or k == "remind_at"}
    return habits.to_dict(not_found(habits.update, conn, habit_id, changes))


@router.get("/habits/{habit_id}/history")
def habit_history(habit_id: int, conn: Conn, today_: Today,
                  days: int = Query(28, ge=1, le=366)) -> dict:
    habit = not_found(habits.get, conn, habit_id)
    return habits.history(conn, habit, today_, days)


# ---- Tasks -----------------------------------------------------------------

@router.get("/tasks")
def list_tasks(conn: Conn, status: Literal["open", "done", "all"] = "open") -> list[dict]:
    return [tasks.to_dict(t) for t in tasks.list_tasks(conn, status)]


@router.post("/tasks", status_code=201)
def create_task(body: TaskCreate, conn: Conn) -> dict:
    return tasks.to_dict(tasks.create(conn, body.title, body.notes, body.due_day, body.due_time))


@router.patch("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate, conn: Conn) -> dict:
    changes = body.model_dump(exclude_unset=True)
    for key in ("title", "notes", "done"):
        if key in changes and changes[key] is None:
            del changes[key]
    return tasks.to_dict(not_found(tasks.update, conn, task_id, changes))


@router.get("/ideas")
def list_ideas(conn: Conn) -> list[dict]:
    return ideas.list_ideas(conn)


@router.post("/ideas", status_code=201)
def create_idea(body: IdeaIn, conn: Conn) -> dict:
    return ideas.create(conn, body.text)


@router.patch("/ideas/{idea_id}")
def update_idea(idea_id: int, body: IdeaUpdate, conn: Conn) -> dict:
    return not_found(ideas.update, conn, idea_id, body.model_dump(exclude_unset=True))


@router.delete("/ideas/{idea_id}", status_code=204)
def delete_idea(idea_id: int, conn: Conn) -> Response:
    not_found(ideas.delete, conn, idea_id)
    return Response(status_code=204)


@router.get("/reminders/outbox")
def reminders_outbox(conn: Conn) -> dict:
    return apple_reminders.outbox(conn)


@router.post("/reminders/sync")
def reminders_sync(body: SyncIn, conn: Conn) -> dict:
    return apple_reminders.apply(conn, body.model_dump(mode="json"))


@router.get("/reminders/status")
def reminders_status(conn: Conn) -> dict:
    return apple_reminders.status(conn) or {}


@router.delete("/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, conn: Conn) -> Response:
    not_found(tasks.delete, conn, task_id)
    return Response(status_code=204)


# ---- Money (plan 4.1) -------------------------------------------------------------

def _amount(changes: dict) -> dict:
    if changes.get("amount") is not None:
        changes["amount"] = money_call(money.parse_amount, changes["amount"])
    return changes


@router.get("/money/entries")
def list_entries(conn: Conn, start: date | None = None, end: date | None = None,
                 category_id: int | None = None, method_id: int | None = None,
                 kind: EntryKind | None = None, q: str | None = Query(None, max_length=100),
                 offset: int = Query(0, ge=0), limit: int = Query(money.PAGE_SIZE, ge=1, le=200)) -> dict:
    f = {"start": start, "end": end, "category_id": category_id, "method_id": method_id,
         "kind": kind, "q": (q or "").strip()}
    return money.list_entries(conn, f, offset, limit)


@router.post("/money/entries", status_code=201)
def create_entry(body: EntryCreate, conn: Conn, today_: Today) -> dict:
    data = _amount(body.model_dump())
    return money.entry_dict(money_call(money.create_entry, conn, data, today_))


@router.patch("/money/entries/{entry_id}")
def update_entry(entry_id: int, body: EntryUpdate, conn: Conn, today_: Today) -> dict:
    changes = body.model_dump(exclude_unset=True)
    # Nullable on purpose: a transfer has no category, other kinds have no 'to' method.
    keep_null = {"category_id", "method_id", "to_method_id"}
    changes = _amount({k: v for k, v in changes.items() if v is not None or k in keep_null})
    return money.entry_dict(money_call(money.update_entry, conn, entry_id, changes, today_))


@router.delete("/money/entries/{entry_id}", status_code=204)
def delete_entry(entry_id: int, conn: Conn) -> Response:
    money_call(money.delete_entry, conn, entry_id)
    return Response(status_code=204)


@router.get("/money/categories")
def list_categories(conn: Conn, include_archived: bool = False) -> list[dict]:
    return [money.category_dict(c) for c in money.list_categories(conn, include_archived)]


@router.post("/money/categories", status_code=201)
def create_category(body: CategoryCreate, conn: Conn) -> dict:
    return money.category_dict(money.create_category(conn, body.name, body.kind, body.picture, body.color))


@router.patch("/money/categories/{category_id}")
def update_category(category_id: int, body: CategoryUpdate, conn: Conn) -> dict:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    return money.category_dict(money_call(money.update_category, conn, category_id, changes))


@router.get("/money/methods")
def list_methods(conn: Conn, include_archived: bool = False) -> list[dict]:
    moved = money.movements(conn)
    return [money.method_dict(m, moved) for m in money.list_methods(conn, include_archived)]


@router.post("/money/methods", status_code=201)
def create_method(body: MethodCreate, conn: Conn) -> dict:
    return money.method_dict(money_call(money.create_method, conn, body.name, body.balance), money.movements(conn))


@router.patch("/money/methods/{method_id}")
def update_method(method_id: int, body: MethodUpdate, conn: Conn) -> dict:
    changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    row = money_call(money.update_method, conn, method_id, changes)
    return money.method_dict(row, money.movements(conn))


# ---- Totals, budgets and export (plan 4.2) ---------------------------------------------

class BudgetSet(BaseModel):
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    amount: str | None = Field(None, max_length=24)  # None removes the limit from this month on.


@router.get("/money/summary")
def money_summary(conn: Conn, today_: Today, period: Literal["day", "week", "month"] = "month",
                  day: date | None = None) -> dict:
    return money.summary(conn, period, day or today_)


@router.get("/money/trend")
def money_trend(conn: Conn, today_: Today, month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
                months: int = Query(12, ge=1, le=60)) -> list[dict]:
    last = date(int(month[:4]), int(month[5:]), 1) if month else today_
    return money.trend(conn, last, months)


@router.get("/money/budgets")
def list_budgets(conn: Conn, today_: Today,
                 month: str | None = Query(None, pattern=r"^\d{4}-(0[1-9]|1[0-2])$")) -> list[dict]:
    return money.budgets(conn, month or today_.strftime("%Y-%m"))


@router.put("/money/budgets/{category_id}")
def set_budget(category_id: int, body: BudgetSet, conn: Conn) -> list[dict]:
    money_call(money.set_budget, conn, category_id, body.month, body.amount)
    return money.budgets(conn, body.month)


@router.get("/money/export.csv")
def export_csv(conn: Conn, start: date | None = None, end: date | None = None) -> Response:
    name = f"life-manager-money-{start or 'all'}-to-{end or 'now'}.csv"
    # A byte-order mark so Excel reads ₹ and other text as UTF-8.
    return Response("\ufeff" + money.export_csv(conn, start, end), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})


@router.get("/settings")
def get_settings(conn: Conn) -> dict:
    return money.get_settings(conn)


@router.patch("/settings")
def update_settings(body: SettingsUpdate, conn: Conn) -> dict:
    for key, value in body.model_dump(exclude_unset=True).items():
        if value is not None:
            money.set_setting(conn, key, value)
    return money.get_settings(conn)
