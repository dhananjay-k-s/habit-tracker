# Life Manager: features

The single list of what the app does, what is being built, and what could come next.
Use it to brainstorm: add ideas to the "Ideas" section at the bottom.
Last updated: 2026-12-22. Version: v0.2 built and checked; Phase 5 (clean up and publish) under way.

Status key: ✅ done · 🔶 built, waiting for the owner's phone check · ⏳ to do · 💡 idea

## Done (v0.1)

### Habits
- ✅ Habits of two kinds: done or not done, or counted toward a daily target (for example 8 glasses of water)
- ✅ Each habit is planned for chosen weekdays (every day, weekdays, weekends, or any mix)
- ✅ Current and best streak. Only planned days count, so a rest day never breaks a streak
- ✅ A 12-week calendar for each habit. Tap a past day to fix it
- ✅ Last 7 days shown as dots on each habit card
- ✅ "Last 4 weeks" completion rate
- ✅ Rename, change type or days, reorder, archive and restore. History is kept
- ✅ Undo after ticking, unticking or archiving
- ✅ The day runs from 4 AM to 4 AM, so logging at 1 AM counts for the day before (A3)

### Tasks
- ✅ Tasks with a title, notes and an optional due date
- ✅ Grouped into overdue, today, tomorrow, upcoming and anytime
- ✅ Edit in place, mark done with Undo, show done tasks, delete
- ✅ A quick "add a task for today" box on the Today page
- ✅ The number of tasks due shows as a badge on the Tasks tab

### Today page
- ✅ Greeting, date, a progress ring (habits done), tasks due and best streak
- ✅ The summary glows gold when every habit is done
- ✅ Habits not planned for today are tucked away under "Not scheduled today"

### Web page and design
- ✅ "Liquid glass" design in black, white and gold, with light and dark modes (D20)
- ✅ Separate layouts: desktop (sidebar, dashboard, list and detail side by side) and phone (floating tab bar, full-screen sheets) (D13)
- ✅ A gold **+** button: add a task for today, tomorrow or anytime, or start a new habit
- ✅ Tuned for an iPhone 17 at 80% zoom: large tap targets, and text that follows the iPhone's text size
- ✅ Can be added to the Home Screen with a gold-on-black icon
- ✅ Accessible: readable contrast, screen-reader labels, works by keyboard (D19)
- ✅ Shows an offline banner when the laptop can't be reached

### iPhone
- ✅ Shortcut logging: `POST /api/v1/log/<habit>` ticks a habit, `DELETE` undoes it (D6)
- ✅ Scriptable widget: today's habits, plus tasks due and open. Clear "Offline" and "Check the token" messages, and the date shown when the data is old (D16)
- ✅ The Shortcut refreshes the widget straight away

### Running it, safety and data
- ✅ Runs on the laptop over HTTPS (mkcert certificate). Plain `http://` redirects to `https://` (D2, D14)
- ✅ Starts hidden at Windows sign-in, and starts again by itself after a crash (2.5)
- ✅ `server.cmd`: double-click (or `.\server status|start|stop|restart|log`) to see whether the server runs and to control it; the server reopens its port if Windows closes it (D31, `docs/SERVER.md`)
- ✅ One token protects all data. It can be changed with `scripts\rotate-token.ps1` and moved to the phone as a QR code (D18)
- ✅ Firewall: home Wi-Fi only (Private network), Public networks blocked (D17)
- ✅ Daily backups, keeping the last 14, and a restore script that first saves the current data (D11)
- ✅ Logs in `data\server.log`
- ✅ Fast: `/today` answers in 52 ms with 3 years of habit and money data
- ✅ 226 automated tests, including the real web page in Chrome and the widget script in Node

## In progress (v0.2)

- 🔶 **Reminders at set times** (3.2, D21). Each habit can have a reminder time. The iPhone notifies you on planned days unless the habit is already done. The widget script schedules the reminders on the phone, so they work while the laptop sleeps and nothing leaves home.
  - **Waiting for:** the owner to paste the new widget script, run it once in Scriptable, allow notifications, and test a reminder.
  - **Known limit:** a habit ticked in the web page still reminds until the widget's next refresh (about 15 minutes).

- ✅ **Money basics** (4.1, D22). Checked by the owner on the iPhone and desktop on 2026-12-22.
  - **Money tab** on the phone tab bar and the desktop sidebar. Income, Spent and Left for the month, a ‹ month › stepper (no future months), entries grouped by day (Today, Yesterday, then dates), "Show more".
  - **Search** looks through every month (description, note and category). Filters for category and payment method.
  - **Add an entry** with the gold **+** on Money, "+ Expense" on Today, or "New expense" in the add sheet elsewhere. Expense, Income or Transfer. The amount uses a number pad on the phone and grows with Indian grouping (₹1,20,000), refusing a third decimal. Category pictures, payment method chips (From and To for a transfer), Today, Yesterday or any past date, a description and an optional note. "Save, add another" keeps the sheet open. It remembers the last category and method.
  - **Accounts** (D23) instead of payment methods: each has a balance, set in Settings from the figure the bank shows today and then moved by entries. Money shows every balance and the total; tap one to see only its entries. Minus balances are allowed (credit cards).
  - **Refund** is a toggle inside Expense. Refunds reduce spending; transfers don't count as spending or income.
  - **Edit** by tapping an entry. **Delete** has Undo.
  - **Today page:** a spending card with spent today, the month total, today's entries (desktop) and "+ Expense". Phone order: summary, spending, tasks, habits. Desktop: habits on the left, spending and tasks on the right.
  - **Settings** (gear on the phone, sidebar on desktop): currency (₹ by default; changing it doesn't convert amounts, and it warns), rename, re-picture, reorder, hide or add categories and payment methods, and Sign out.
  - **New look:** a photo behind each page (Today follows the time of day), under a veil so text stays readable, and the owner's logo as the icon, tab icon and page mark.
  - **Not yet (4.2):** charts, budgets, CSV export.

- ✅ **Totals, budgets and export** (4.2, D24). Checked by the owner on the iPhone and desktop on 2026-12-22.
  - **Day, Week or Month** on the Money page, with ‹ › to step back. Income, Spent (and the previous period) and Left.
  - **Spending by category:** biggest first, with picture, amount and share. Tap one to see its entries.
  - **Budgets:** a monthly limit per category, set once and carried forward until changed. Green while fine, amber "Near the limit" from 90%, red "Over by ₹…" above 100%.
  - **Last 12 months:** a bar per month. Tap one to open that month; "Show as a table" lists them all.
  - **Today:** "December: ₹5,350 of ₹11,000" with a bar, and on desktop the budgets that are near or over.
  - **Export** entries between two dates as a CSV file for Excel or Sheets (Settings).
  - **Backup copy off the laptop:** ready, but off. The owner chose no off-laptop copy for now (2026-12-22). One line in `.env` turns it on later.

- ✅ **New widget** (4.3, D25, D26). Checked by the owner on the iPhone, sizes and taps.
  - **Medium:** "Habits 2/5" with a grid of the last 13 weeks (brighter gold = more done), and the first 3 tasks to do with "2 days overdue" or "Today". With nothing to do, the grid gets the whole width.
  - **Large:** a coloured grid for each of your first 4 habits, with its picture and a mark (✓ done, 6/8, ○ open, – not today), then the tasks, or "All tasks done". More habits show as "+2 more habits".
  - **Small:** how many habits are done today and the last 11 weeks.
  - **Extra large:** the overall gold grid on top, then the 4 habit grids, and up to 6 tasks. (The first version showed the old list here; fixed after the owner's iPhone check.)
  - **Tick from the widget (D26):** tap a habit to tick it, or a task to mark it done. Tap anywhere else to pick one of today's open habits. Scriptable opens briefly with Undo. Only **Open ↗** opens the app. (A tick right inside the widget, with no app opening, would need a native iPhone app.)
  - Works offline with the last data and the saved pictures. Reminders still come from it.
  - **Each habit has a picture and a colour,** guessed from its name and changeable in the habit's form.

- ✅ **New look** (4.4, D27). Checked by the owner on the iPhone and desktop.
  - **Habit cards** on Today and Habits: picture, name, "12 day streak · Every day", a big tick in the habit's colour (or +1 for counted habits, with a small minus), and a Git-style grid of as many weeks as fit (up to 26).
  - **The Today banner:** date, greeting and "3 of 6 habits done. Keep going.", with the logo; on a desktop also the tasks and today's spending. "All done today" with a gold edge when every habit is done.
  - **Task pictures** picked from the title (bills, medicine, shopping, travel, study, cooking, home, gifts and more), a plain page otherwise.
  - **Tick animation** under 400 ms, and a celebration with confetti at 7, 30 and 100 days in a row. Reduce Motion keeps the message without movement.
  - **Empty pages** show a picture, one sentence and one button (Add a habit, Add a task, Show open tasks, Add an entry). No blank panel beside an empty habit list.
  - **Phone add sheet:** a Date choice with a date picker, and Notes.
  - **Habits page:** cards like Today, with Move up / Move down in the habit's form, and the Shortcut address under Advanced.
  - **Fixes:** no sideways scrolling with long names; the Tasks badge on every page; checked on every page at 402, 502, 1440 and 1920 px, light and dark.

- ✅ **Tasks = Apple Reminders** (4.4R, D28). Checked by the owner on the iPhone and desktop.
  - Every open reminder is a task, and every task is a reminder (default list for new ones). Add, tick, edit or delete on either side.
  - Syncs on each widget refresh, from the widget's new **↻** button, after a widget tap, and when the Reminders app closes (optional Shortcuts automation).
  - Tasks can have a time ("Today 6:30 PM").
  - Settings shows the last sync and any problem. A sync can't wipe the task list.
- ✅ **Future updates** (D29): a list in Settings to note ideas for the next version.

## To do (owner checks)

- ⏳ 2.4 After a Windows sign-in, check the page works without starting anything
- ⏳ 2.4 With the laptop asleep, check what the Shortcut shows (it waits about a minute) and that the widget shows "Offline"
- ⏳ Tag v0.1.0 (Claude does this after the checks above)
- ✅ 4.2f Backup copy off the laptop: not for now (owner, 2026-12-22)
- ✅ 4.2g Windows device encryption is on (owner, 2026-12-22)

## Next (approved 2026-12-22, plan Phase 4)

- ⏳ 4.5 **The owner's refinements** from screenshots
- 🔶 Phase 5 **Clean up and publish:** scripts and docs tidied into folders, personal details only in `.env` and the iPhone's Keychain (guarded), history checked, README rewritten as the full guide. Publishing waits for the owner's choice

## Backlog (v0.2 candidates, after Phase 4)

- ⏳ 3.1 **Weekly review:** completion rate for each habit, tasks done, and the best and worst weekday
- ⏳ 3.5 **Skip days and notes:** mark a day as skipped (sick, travel) without breaking the streak, and add a note to a log
- ⏳ 3.6 **Repeating tasks:** every day, week or month
- ⏳ 3.7 **Access away from home:** for example with Tailscale. This changes A2
- ⏳ **A faster "laptop asleep" message for the Shortcut:** a small Scriptable script with a 5-second limit and a clear message, instead of waiting about a minute

## Ideas (brainstorm here)

Add anything. Nothing here is promised. Move an idea to the backlog when you decide you want it.

- 💡 Morning summary notification: today's habits and tasks due
- 💡 Evening check-in: "2 habits left today" at a time you choose
- 💡 Reminders for tasks with a due time, not just a due date
- 💡 Habit groups or routines (Morning, Evening) shown as sections
- 💡 Habit goals: "4 times a week" instead of fixed weekdays
- 💡 Mood or energy rating each day, shown next to the habit calendar
- 💡 Charts: monthly trends and a year view of each habit
- 💡 Lock Screen widget (small): ring and count
- 💡 Siri: "Hey Siri, log workout" through the existing Shortcut
- 💡 Task priorities or tags (Home, Work, Study)
- 💡 Subtasks or a checklist inside a task
- 💡 Water or reading counters with a quick +1 from the widget
