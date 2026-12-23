# Architecture: Life Manager

Last updated: 2026-12-22. Describes version 0.2 (habits, tasks synced with Apple Reminders, money, the grid widget).
Labels such as (D28) name entries in the design-decision log, which is kept on the laptop and not published.

## Overview

```
 iPhone                                   Windows laptop
 ─────────────────────────                ─────────────────────────────────────
 Shortcuts button  ── POST /api/v1/log ─┐
 Scriptable widget ── GET  /api/v1/... ─┼─ HTTPS :8443 ─► serve.py ► uvicorn ► FastAPI app (lifemanager/)
   ⇅ Apple Reminders, notifications      │   (mkcert cert)                      │
 Safari web page   ── GET  / + API     ─┘                                      ▼
                                                                SQLite  data\life.db
                                                                backups data\backups\
```

Every client talks to one API over HTTPS on the home Wi-Fi, with the token from `.env` as a
Bearer header. The iPhone trusts the laptop's certificate because the mkcert root CA is
installed on the phone as a trusted profile. The laptop can't reach anything on the phone, so
the widget script carries what only the phone has: it schedules the habit reminders as local
notifications (D21) and syncs the tasks with Apple Reminders (D28) each time it runs. It keeps
the laptop's address and the token in the iPhone's Keychain (D30).

## Code layout

| Path | What it does |
| --- | --- |
| `lifemanager/config.py` | `Settings`, read from environment variables (`LM_*`), and loading of `.env` |
| `lifemanager/db.py` | Connection setup (foreign keys, WAL) and numbered schema migrations (`PRAGMA user_version`) |
| `lifemanager/days.py` | Day rules: the 4 AM day boundary, weekday schedules and streak calculation. Pure functions with no database access |
| `lifemanager/habits.py` | Habit and habit-log storage and rules |
| `lifemanager/tasks.py` | Task storage |
| `lifemanager/money.py` | Money rules and storage: amount parsing to paise, entries, categories, payment methods, settings, totals and the Today summary (D22) |
| `lifemanager/reminders.py` | Upcoming habit reminders for the widget (D21) |
| `lifemanager/apple_reminders.py` | Tasks kept the same as Apple Reminders: the outbox and the merge (D28) |
| `lifemanager/ideas.py` | The Future updates list (D29) |
| `lifemanager/widget.py` | Grid data for the widget: 16 weeks of history per habit, the overall share, pending tasks (D25) |
| `lifemanager/backup.py` | Daily SQLite backup with a retention limit |
| `lifemanager/api.py` | HTTP routes, request and response models, and token check |
| `lifemanager/serve.py` | Launcher: a front listener on :8443 passes TLS connections through to uvicorn (HTTPS on 127.0.0.1:8445) and answers plain HTTP with a 301 to `https://`. A guard reopens :8443 if Windows closes it while the process keeps running (WinError 64), or exits so the keep-alive loop restarts it |
| `lifemanager/main.py` | `create_app(settings)` (the app factory), security headers and the static web page |
| `lifemanager/static/` | The web page (`index.html`, `app.js`, `money.js`, `style.css`, manifest), with no build step, plus `bg/` (photos), `pictures/` and `icons/` (logo). See "Web page" below |
| `design/` | Mockups (the reference), source photos, pictures and logo. `design/build_assets.py` makes the served copies in `lifemanager/static/` (needs Pillow) |
| `iphone/today-widget.js` | The Scriptable script: the widget (grids in small, medium, large and extra large, D25; the list for lock-screen sizes), taps with Undo (D26), reminders (D21), the Apple Reminders sync (D28), and connecting through the Keychain (D30) |
| `tests/` | pytest suite. Each test gets a fresh app and a temporary database. `tests/ui/` drives the real web page in headless Chrome or Edge (DevTools protocol through `websocket-client`) against a test server on a free port. It is skipped when no browser is installed. Screenshots go to `tests/ui/artifacts/` (ignored by git) |
| `server.cmd`, `scripts\server.ps1` | The simple control: status, start, stop (pauses the task), restart, log (`docs/SERVER.md`) |
| `scripts\*.ps1` | Windows scripts to set up, run, restart, back up, restore and change the token (README, "Running it"). Each finds the project folder as the parent of `scripts\` |
| `scripts/git-hooks/pre-commit` | The commit check: refuses the token and `LM_PRIVATE_WORDS` from `.env` (D30) |
| `.env`, `.env.example` | The laptop's private settings (ignored by git), and every setting with made-up values |
| `lifemanager/restore.py` | Restores `life.db` from a backup: integrity check, WAL-safe copy of the current data, removes leftover `-wal`/`-shm` files. Used by `scripts\restore-backup.ps1` |
| `lifemanager/token_qr.py` | Shows the token as a QR code in a window, for copying it onto the iPhone |

## Data model

```
habit                                   habit_log
───────────────────────────             ─────────────────────────────
id          INTEGER PK                  id        INTEGER PK
slug        TEXT UNIQUE   (URL name)    habit_id  INTEGER FK → habit.id
name        TEXT                        day       TEXT  'YYYY-MM-DD'
kind        'check' | 'count'           count     INTEGER > 0
target      INTEGER ≥ 1  (1 for check)  updated_at TEXT
days_mask   INTEGER 1..127 (bit0=Mon)   UNIQUE(habit_id, day)
sort        INTEGER
archived_at TEXT NULL                   task
created_at  TEXT                        ─────────────────────────────
                                        id, title, notes, due_day NULL,
                                        done_at NULL, created_at
```

Money tables (migration 3, D22):

```
category        id, name, kind 'expense'|'income', picture, color, sort, archived_at, created_at
payment_method  id, name, sort, archived_at, created_at, opening_balance (paise, migration 4)
                shown as "accounts" (D23); balance = opening_balance + entries
money_entry     id, kind 'expense'|'income'|'refund'|'transfer', amount INTEGER > 0 (paise),
                day 'YYYY-MM-DD', category_id NULL, method_id NULL, to_method_id NULL,
                description, note, created_at, updated_at
                CHECK: transfer ⇔ no category and two different methods; others need a category
                INDEX (day), (category_id, day)
budget          id, category_id, month 'YYYY-MM', amount (paise, 0 = no limit from this month; migration 5),
                UNIQUE(category_id, month). A month uses its own row or the latest earlier one (D24)
setting         key PRIMARY KEY, value      ('currency' = 'INR'; 'reminders_sync' = last sync, JSON)
```

Apple Reminders sync (migration 7, D28) and Future updates (migration 8, D29):

```
task              + due_time 'HH:MM' NULL (only with due_day), reminder_id NULL UNIQUE,
                    changed_at NULL (changed in the app, not yet passed to Reminders)
reminder_removed  reminder_id PK, removed_at   (tasks deleted in the app; the phone deletes the reminder)
idea              id, text, created_at, done_at NULL
```

- A habit counts as done on a day when `count >= target`. A row with count 0 is deleted rather than stored.
- `day` is the "logical day" after applying the 4 AM rule (`LM_DAY_STARTS_AT_HOUR`).
- The slug is made from the name when the habit is created, and it never changes when the habit is renamed. This keeps Shortcut URLs working.

## API (prefix `/api/v1`)

Every route except health needs `Authorization: Bearer <token>`.

| Method and path | Purpose |
| --- | --- |
| `GET /health` | Liveness check, no token |
| `GET /today` | Today's scheduled habits (with count, done, streak, `week`: the last 7 days, and from 4.4 `history`: up to 26 weeks of values for the card grids, starting at `history_start`, from the same code as the widget, D27), plus tasks that are overdue, due today or open with no date |
| `GET /reminders/outbox`, `POST /reminders/sync`, `GET /reminders/status` | The Apple Reminders sync (D28), see below |
| `GET/POST /ideas`, `PATCH/DELETE /ideas/{id}` | Future updates (D29) |
| `GET /widget/today` | The early-test shape (`day`, `updated_at`, `activities[{name, done}]`) plus `tasks_due`, `tasks_open`, `day_starts_at_hour` and `reminders` (D21). From 4.3 (D25) also `habits` (every active habit with `id`, `picture`, `color`, `count`, `target`, `done`, `scheduled` and `history`), `history_start` (a Monday), `overall`, `tasks` and `tasks_pending`. `?from=home\|app` is accepted and only labels the request in the log |
| `POST /log/{slug}` | Add one to today's count (`?day=` for another day). Kept from the early test |
| `DELETE /log/{slug}` | Take one off (undo) (`?day=`) |
| `PUT /habits/{id}/log/{day}` | Set an exact count for a day (`{"count": n}`) |
| `GET /habits` | List habits (`?include_archived=true`) |
| `POST /habits` | Create a habit |
| `PATCH /habits/{id}` | Rename, change the schedule or target, reorder, or archive and unarchive |
| `GET /habits/{id}/history` | Last N days (`?days=28`) plus current and best streak |
| `GET /tasks` | List tasks (`?status=open\|done\|all`) |
| `POST /tasks` | Create a task |
| `PATCH /tasks/{id}` | Edit a task, mark it done or not done |
| `DELETE /tasks/{id}` | Delete a task |
| `GET /money/entries` | Entries, newest first, with `start`, `end`, `category_id`, `method_id`, `kind`, `q`, `offset`, `limit`. Returns `entries`, `total`, `next_offset` and `totals {spent, income}` for the whole filter |
| `POST /money/entries` | Add an entry. `amount` is text ("1,250.50"); the server turns it into paise |
| `PATCH`, `DELETE /money/entries/{id}` | Edit or delete an entry |
| `GET`, `POST /money/categories`, `PATCH /money/categories/{id}` | List (`?include_archived=true`), add, rename, re-picture, reorder, hide (`archived`) |
| `GET`, `POST /money/methods`, `PATCH /money/methods/{id}` | The same for accounts (D23). Each has `opening_balance` and `balance` (paise, now). `balance` in a POST or PATCH is the balance now, as text that may be negative |
| `GET /money/summary` | `?period=day\|week\|month&day=`: income, spent, left, `by_category`, `previous` |
| `GET /money/trend` | `?month=&months=12`: spent and income per month, oldest first |
| `GET /money/budgets`, `PUT /money/budgets/{category_id}` | `?month=`: each limit with spent, left, `state` (ok, near, over) and `from_month`. PUT `{month, amount}`; `amount: null` removes it from that month on |
| `GET /money/export.csv` | `?start&end`: CSV for a spreadsheet, formula-safe (D24) |
| `GET`, `PATCH /settings` | `{currency}` |

`/today` also has `money {currency, spent_today, month, spent_month, today_entries, budget {limit, state} | null, budget_alerts}`.

Errors use FastAPI's `{"detail": ...}` with 401 (bad token), 404, 409 (duplicate
slug), 422 (validation error) and 503 (no token configured).

### Tasks and Apple Reminders (D28)

Only the iPhone can reach Reminders, so the widget script syncs each time it runs. `GET /reminders/outbox` lists open tasks with no reminder yet, tasks with `changed_at`, and `reminder_removed`. The phone applies them, then sends `POST /reminders/sync` with `applied` (`created` links with the `version` it saw, `updated`, `missing`, `removed`), every open reminder plus those completed since its last sync, and `complete` (false when it couldn't read everything). The server clears `changed_at` only where it still equals the version the phone saw, links new reminders, then merges: new open reminders become tasks, linked tasks with no change pending take the reminder's fields, and linked open tasks missing from a complete read are deleted, at most 3 and half of them at once. `GET /reminders/status` gives the last result for Settings. The phone keeps reminders it made in `life-manager-links.json` until the laptop confirms them.

### Reminders (D21)

`habit.remind_at` ("HH:MM", added in migration 2) is the time. `lifemanager/reminders.py` lists the reminders for today and tomorrow that are still to fire: scheduled days only, skipping done habits and past times. Each has a stable id `lm-<habit>-<day>`, and they are sent as `reminders` in `/widget/today`. The widget script makes the phone's pending notifications in the `life-manager` thread match that list. Nothing is pushed from the server. `tests/widget/harness.mjs` runs the real script in Node with fake Scriptable objects.

## Web page

One HTML page, one script and one stylesheet, with two layouts switched by a CSS breakpoint at 900px:

| | Mobile (< 900px) | Desktop (≥ 900px) |
| --- | --- | --- |
| Navigation | Bottom tab bar (Today, Habits, Tasks, Money) and a gold + | Left sidebar with New, the connection status and Settings |
| Today | One column: summary card, spending card, tasks, habit cards | Hero with a progress ring; habit cards on the left, spending and tasks on the right |
| Money | Stats, filters and entries by day; the entry sheet has a number pad | The same, wider; the entry dialog takes a typed amount and works by keyboard |
| Settings | Currency, categories, payment methods, Sign out | The same |
| Habits | List, then a full-screen sheet for the selected habit | List and detail panel side by side; the first habit is selected automatically |
| Tasks | Stacked add form | Add form and grouped list, up to 760px wide |

- **Routing:** the URL hash (`#today`, `#habits`, `#habits/<id>`, `#habits/new`, `#tasks`, `#money`, `#settings`), so Back, refresh and bookmarks work.
- **Habit detail:** stats (current streak, best streak, last-4-weeks rate), a 12-week heatmap (tap a day to toggle it) and the settings form. The same form creates new habits.
- **Feedback:** a popup message with Undo after logging a habit, completing a task or archiving. An offline banner shows when the laptop can't be reached.
- **Backgrounds:** a photo per page in a fixed layer with a veil (D22); the Today photo follows the time of day. Only the current photo loads first; the rest load when the page is idle.
- **Styling:** light and dark mode follow the system setting. Icons are an inline SVG sprite. Only system fonts are used, and nothing is loaded from outside.
- **Safety:** all data is rendered with DOM methods, never `innerHTML`. Element sizes set from data use the CSSOM (allowed by the CSP) rather than `style=""` attributes.

## Security

- The token comes from `.env` (`LM_TOKEN`), which is ignored by git. It is compared with `hmac.compare_digest`.
- The web page is static and holds no data. It keeps the token in that device's `localStorage` and sends it as a header. Cookies are not used, so CSRF can't happen.
- Response headers: a strict `Content-Security-Policy` (`default-src 'self'`, no inline script), `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`, and `frame-ancestors 'none'`.
- The interactive API docs (`/docs`) are turned off.
- TLS uses the mkcert certificate in `certs\`. The certificate covers `<laptop name>.local`, the laptop's Wi-Fi address, `localhost` and `127.0.0.1`.

## Time and streak rules

- `logical_day(now) = (now − DAY_STARTS_AT_HOUR hours).date()`, in the laptop's local time.
- A habit is scheduled on a day if `days_mask` has that weekday's bit set. Days before the habit was created are ignored.
- Current streak: walk back from today and count scheduled days that are done. Today counts if it is done. If today isn't done yet, the count starts from yesterday. The walk stops at the first scheduled day that isn't done.
- Best streak: the longest run of scheduled days that are done, from the creation day until today.

## Operations

- `scripts\run-server.ps1` loads `.env` and runs `python -m lifemanager.serve`. Port 8443 accepts both `https://` and plain `http://`, which gets a 301 redirect to `https://`. Chrome and Edge never upgrade `.local` or IP addresses to HTTPS by themselves (see D14). TLS still ends in uvicorn; the front listener only copies bytes. Because of this, uvicorn's access log shows `127.0.0.1` as the client.
- Backups: `data\backups\life-YYYY-MM-DD.db`, made with the SQLite backup API. The server makes one when it starts and then checks every hour while it runs (`LM_BACKUP_CHECK_SECONDS`), skipping a day that already has one. 14 copies are kept. A failed backup is logged and never stops the server. With `LM_BACKUP_COPY_DIR` set, each check also copies new backups to that folder (USB or OneDrive) and keeps 14 there. A missing folder is only a warning (D24).
- `scripts\install-autostart.ps1` adds the Task Scheduler task "Life Manager server". At sign-in it runs `scripts\run-server.ps1 -KeepAlive` hidden, which starts the server again 10 seconds after any unexpected exit. `scripts\restart-server.ps1` stops the wrapper first (so the keep-alive loop can't fight it), then the listener, and then starts the task, or a minimized window when there's no task. `scripts\rotate-token.ps1`, `scripts\restore-backup.ps1` and `scripts\server.ps1` use it; it also stops any stuck `python -m lifemanager.serve` and whatever holds :8445. Inside the server, `serve.keep_listening` checks every 5 seconds that :8443 is still open (see `docs/SERVER.md`, "How it keeps itself running").
