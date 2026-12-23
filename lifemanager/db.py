"""SQLite connection and numbered schema migrations."""

import sqlite3
from datetime import datetime
from pathlib import Path

# Each entry moves the schema from version i to i+1. Never edit an old entry:
# add a new one instead.
MIGRATIONS: list[str] = [
    """
    CREATE TABLE habit (
        id          INTEGER PRIMARY KEY,
        slug        TEXT NOT NULL UNIQUE,
        name        TEXT NOT NULL,
        kind        TEXT NOT NULL CHECK (kind IN ('check', 'count')),
        target      INTEGER NOT NULL DEFAULT 1 CHECK (target >= 1),
        days_mask   INTEGER NOT NULL DEFAULT 127 CHECK (days_mask BETWEEN 1 AND 127),
        sort        INTEGER NOT NULL DEFAULT 0,
        archived_at TEXT,
        created_at  TEXT NOT NULL
    );
    CREATE TABLE habit_log (
        id         INTEGER PRIMARY KEY,
        habit_id   INTEGER NOT NULL REFERENCES habit(id) ON DELETE CASCADE,
        day        TEXT NOT NULL,
        count      INTEGER NOT NULL CHECK (count > 0),
        updated_at TEXT NOT NULL,
        UNIQUE (habit_id, day)
    );
    CREATE INDEX habit_log_day ON habit_log(day);
    CREATE TABLE task (
        id         INTEGER PRIMARY KEY,
        title      TEXT NOT NULL,
        notes      TEXT NOT NULL DEFAULT '',
        due_day    TEXT,
        done_at    TEXT,
        created_at TEXT NOT NULL
    );
    CREATE INDEX task_open_due ON task(done_at, due_day);
    """,
    # 2: optional daily reminder time per habit, "HH:MM" local time (D21).
    """
    ALTER TABLE habit ADD COLUMN remind_at TEXT;
    """,
    # 3: money (plan 4.1 d, e; D22). Amounts are whole paise, never floats.
    # "money_entry", not "transaction", which is an SQL keyword.
    """
    CREATE TABLE category (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL,
        kind        TEXT NOT NULL CHECK (kind IN ('expense', 'income')),
        picture     TEXT NOT NULL DEFAULT '',
        color       TEXT NOT NULL DEFAULT '',
        sort        INTEGER NOT NULL DEFAULT 0,
        archived_at TEXT,
        created_at  TEXT NOT NULL
    );
    CREATE TABLE payment_method (
        id          INTEGER PRIMARY KEY,
        name        TEXT NOT NULL,
        sort        INTEGER NOT NULL DEFAULT 0,
        archived_at TEXT,
        created_at  TEXT NOT NULL
    );
    CREATE TABLE money_entry (
        id           INTEGER PRIMARY KEY,
        kind         TEXT NOT NULL CHECK (kind IN ('expense', 'income', 'refund', 'transfer')),
        amount       INTEGER NOT NULL CHECK (amount > 0),
        day          TEXT NOT NULL,
        category_id  INTEGER REFERENCES category(id),
        method_id    INTEGER REFERENCES payment_method(id),
        to_method_id INTEGER REFERENCES payment_method(id),
        description  TEXT NOT NULL DEFAULT '',
        note         TEXT NOT NULL DEFAULT '',
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL,
        CHECK (
            (kind = 'transfer' AND category_id IS NULL AND method_id IS NOT NULL
                AND to_method_id IS NOT NULL AND to_method_id != method_id)
            OR (kind != 'transfer' AND category_id IS NOT NULL AND to_method_id IS NULL)
        )
    );
    CREATE INDEX money_entry_day ON money_entry(day);
    CREATE INDEX money_entry_category_day ON money_entry(category_id, day);
    CREATE TABLE budget (
        id          INTEGER PRIMARY KEY,
        category_id INTEGER NOT NULL REFERENCES category(id),
        month       TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[01][0-9]'),
        amount      INTEGER NOT NULL CHECK (amount > 0),
        UNIQUE (category_id, month)
    );
    CREATE TABLE setting (key TEXT PRIMARY KEY, value TEXT NOT NULL);
    INSERT INTO setting (key, value) VALUES ('currency', 'INR');
    INSERT INTO category (name, kind, picture, color, sort, created_at) VALUES
        ('Food',      'expense', 'pot_of_food',   '#ff9f43', 0, datetime('now', 'localtime')),
        ('Groceries', 'expense', 'shopping_cart', '#4cd07d', 1, datetime('now', 'localtime')),
        ('Travel',    'expense', 'oncoming_bus',  '#4da3ff', 2, datetime('now', 'localtime')),
        ('Bills',     'expense', 'light_bulb',    '#ffd23f', 3, datetime('now', 'localtime')),
        ('Shopping',  'expense', 'shopping_bags', '#ff6b9a', 4, datetime('now', 'localtime')),
        ('Fun',       'expense', 'clapper_board', '#a78bfa', 5, datetime('now', 'localtime')),
        ('Home',      'expense', 'house',         '#2dd4bf', 6, datetime('now', 'localtime')),
        ('Health',    'expense', 'pill',          '#f87171', 7, datetime('now', 'localtime')),
        ('Other',     'expense', 'bookmark_tabs', '#9ca3af', 8, datetime('now', 'localtime')),
        ('Salary',    'income',  'briefcase',     '#4cd07d', 0, datetime('now', 'localtime')),
        ('Other',     'income',  'coin',          '#d4af37', 1, datetime('now', 'localtime'));
    INSERT INTO payment_method (name, sort, created_at) VALUES
        ('UPI', 0, datetime('now', 'localtime')), ('Cash', 1, datetime('now', 'localtime')),
        ('Card', 2, datetime('now', 'localtime')), ('Bank', 3, datetime('now', 'localtime'));
    """,
    # 4: payment methods become accounts with a balance (D23). The balance is
    # opening_balance (paise, may be negative, e.g. a credit card) plus the entries.
    """
    ALTER TABLE payment_method ADD COLUMN opening_balance INTEGER NOT NULL DEFAULT 0;
    CREATE INDEX money_entry_method ON money_entry(method_id);
    CREATE INDEX money_entry_to_method ON money_entry(to_method_id);
    """,
    # 5: budgets may be 0, meaning "no limit from this month on" (plan 4.2c, D24).
    # SQLite can't change a CHECK in place, so the table is rebuilt; it was unused until now.
    """
    CREATE TABLE budget_new (
        id          INTEGER PRIMARY KEY,
        category_id INTEGER NOT NULL REFERENCES category(id),
        month       TEXT NOT NULL CHECK (month GLOB '[0-9][0-9][0-9][0-9]-[01][0-9]'),
        amount      INTEGER NOT NULL CHECK (amount >= 0),
        UNIQUE (category_id, month)
    );
    INSERT INTO budget_new (id, category_id, month, amount) SELECT id, category_id, month, amount FROM budget;
    DROP TABLE budget;
    ALTER TABLE budget_new RENAME TO budget;
    """,
    # 6: a picture and a colour for each habit (plan 4.3a, D25), guessed from the name.
    """
    ALTER TABLE habit ADD COLUMN picture TEXT NOT NULL DEFAULT 'fire';
    ALTER TABLE habit ADD COLUMN color TEXT NOT NULL DEFAULT '#d4af37';
    UPDATE habit SET picture = 'flexed_biceps', color = '#ff7a45' WHERE lower(name) LIKE '%workout%'
        OR lower(name) LIKE '%exercise%' OR lower(name) LIKE '%gym%' OR lower(name) LIKE '%run%'
        OR lower(name) LIKE '%walk%' OR lower(name) LIKE '%push%';
    UPDATE habit SET picture = 'open_book', color = '#4da3ff' WHERE lower(name) LIKE '%read%';
    UPDATE habit SET picture = 'graduation_cap', color = '#a78bfa' WHERE lower(name) LIKE '%stud%'
        OR lower(name) LIKE '%learn%' OR lower(name) LIKE '%course%';
    UPDATE habit SET picture = 'droplet', color = '#2dd4bf' WHERE lower(name) LIKE '%water%';
    UPDATE habit SET picture = 'person_in_lotus_position', color = '#ff6b9a' WHERE lower(name) LIKE '%medit%'
        OR lower(name) LIKE '%yoga%' OR lower(name) LIKE '%breath%';
    UPDATE habit SET picture = 'crescent_moon', color = '#8b9cff' WHERE lower(name) LIKE '%sleep%'
        OR lower(name) LIKE '%bed%';
    UPDATE habit SET picture = 'mobile_phone_off', color = '#9ca3af' WHERE lower(name) LIKE '%phone%'
        OR lower(name) LIKE '%screen%' OR lower(name) LIKE '%social%';
    """,
    # 7: tasks kept the same as Apple Reminders (D28). The phone does the syncing.
    # due_time: "HH:MM" on the due day, or NULL for the whole day.
    # reminder_id: the matching reminder on the iPhone, once there is one.
    # changed_at: set when the task changes in this app, until the phone has passed
    #   the change on to Reminders (NULL: nothing to send).
    # reminder_removed: reminders to delete on the phone, for tasks deleted here.
    """
    ALTER TABLE task ADD COLUMN due_time TEXT;
    ALTER TABLE task ADD COLUMN reminder_id TEXT;
    ALTER TABLE task ADD COLUMN changed_at TEXT;
    CREATE UNIQUE INDEX task_reminder ON task(reminder_id) WHERE reminder_id IS NOT NULL;
    CREATE TABLE reminder_removed (reminder_id TEXT PRIMARY KEY, removed_at TEXT NOT NULL);
    """,
    # 8: "Future updates", a list of ideas for the next version (Settings, D29).
    """
    CREATE TABLE idea (
        id         INTEGER PRIMARY KEY,
        text       TEXT NOT NULL,
        created_at TEXT NOT NULL,
        done_at    TEXT
    );
    """,
]

DEMO_HABITS = [("workout", "Workout"), ("reading", "Reading"), ("studying", "Studying")]


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def migrate(db_path: Path, seed_demo_habits: bool = True) -> None:
    conn = connect(db_path)
    try:
        conn.execute("PRAGMA journal_mode = WAL")
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        fresh = version == 0
        for i in range(version, len(MIGRATIONS)):
            # One transaction per migration; on error close() rolls it back.
            conn.executescript(
                "BEGIN;" + MIGRATIONS[i] + f"; PRAGMA user_version = {i + 1}; COMMIT;"
            )
        if fresh and seed_demo_habits:
            # Keeps the early-test Shortcut URLs working (decision D6).
            from .habits import guess_look  # Here, as habits imports this module.
            with conn:
                for sort, (slug, name) in enumerate(DEMO_HABITS):
                    conn.execute(
                        "INSERT INTO habit (slug, name, kind, target, days_mask, sort, created_at, picture, color)"
                        " VALUES (?, ?, 'check', 1, 127, ?, ?, ?, ?)",
                        (slug, name, sort, now_iso(), *guess_look(name)),
                    )
    finally:
        conn.close()
