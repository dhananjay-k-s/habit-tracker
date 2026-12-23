# Project requirements: Life Manager

Last updated: 2026-12-21. Status: version 0.1 (first real version) being built.

## Purpose

A personal daily-routine manager for one person. It keeps track of daily habits
and to-dos. The data lives on the owner's Windows laptop. The iPhone uses it
through a one-tap Shortcuts button, a Home Screen widget and a web page.

An early test showed that this setup works: an HTTPS
server on the laptop, an iPhone that trusts it through mkcert, and Shortcuts
with a bearer token.

## Users

- One user, the owner. There are no accounts, sign-up or sharing.
- Devices: the Windows laptop (runs the server) and an iPhone on the same home Wi-Fi.

## Assumptions

The owner confirmed all four on 2026-12-22.

- A1. "Daily routine" means habits to tick off each day, plus a simple to-do list.
- A2. The data stays at home. Reaching the app from outside the home Wi-Fi is not needed in v0.1.
- A3. A day runs from 4 AM to 4 AM, so logging at 1 AM counts for the day before. The early test used this rule too.
- A4. English only, and times use the laptop's local time zone.

## Functional requirements (v0.1)

### Habits

- R1. Create, rename, reorder and archive habits. Archiving keeps the history. There is no hard delete in v0.1.
- R2. A habit is either a **check** (done or not done) or a **count** with a daily target, such as 8 glasses of water.
- R3. Each habit has a schedule: every day, or chosen weekdays such as Mon/Wed/Fri. On days it isn't scheduled, the habit is not expected.
- R4. Log a habit for today with one request. This must keep working for the early-test Shortcut URL `POST /api/v1/log/{slug}`.
- R5. Undo a log (decrease the count by one or clear the check), and fix past days, such as a day you forgot to log.
- R6. Show the current streak and the best streak, counting scheduled days only. Today does not break a streak until the day is over.
- R7. Show a habit's history, at least the last 4 weeks.

### Tasks (to-dos)

- R8. Add, edit and delete tasks, each with a title, optional notes and an optional due date.
- R9. Mark a task done or not done.
- R10. The Today view shows overdue tasks and tasks due today, plus up to 5 open tasks with no date.

### Today view and widget

- R11. One "today" endpoint returns scheduled habits with progress and streaks, plus the relevant tasks.
- R12. The Scriptable widget shows today's habits and the number of tasks due. It works offline by showing the last data with an "Offline" label.
- R13. The early-test widget endpoint `GET /api/v1/widget/today` keeps its response shape (`day`, `updated_at`, `activities[{name, done}]`).

### Web page

- R14. A mobile-friendly page served by the laptop (`https://<laptop>.local:8443/`) with Today, Habits and Tasks tabs. It works in iPhone Safari and on the laptop.
- R15. The page asks for the token once and stores it on that device only.

### Operations

- R16. Start the server with one script. Optionally start it automatically when Windows signs in.
- R17. Back up the database automatically: one copy a day, keeping the last 14.

## Non-functional requirements

- N1. **Security:** every data endpoint needs the bearer token, compared in constant time. The server refuses all data requests (503) when no token is set. Nothing secret goes in the code or docs. HTTPS only. The firewall allows Private networks only.
- N2. **Privacy:** no third-party services, analytics or CDNs. The web page loads only files from the laptop.
- N3. **Reliability:** SQLite with foreign keys on. Schema changes run as numbered migrations.
- N4. **Speed:** the today endpoint answers in under 100 ms on the laptop with years of data.
- N5. **Maintainability:** Python 3.12, FastAPI, the standard library's sqlite3, and plain HTML/JS with no build step. Automatic tests cover the API.

## Out of scope for v0.1 (candidates for later)

- Apple Reminders sync (Scriptable can read Reminders. This is the next test).
- Push notifications or reminders at set times.
- Access from outside the home network (for example Tailscale).
- Journal or mood entries, and charts beyond the streak and history grid.
- More than one user.
