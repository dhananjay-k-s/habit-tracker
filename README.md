# Life Manager

A personal daily-routine app: habits, to-dos and money. It runs on a Windows laptop at home,
and you use it from an iPhone (a web page, a home-screen widget, Shortcut buttons and Apple
Reminders) and from any browser on the laptop. Nothing leaves your home network: there is no
cloud service, account or outside font, script or image.

- **Habits:** daily or on chosen weekdays, ticked once or counted (8 glasses of water). Each
  has a picture, a colour, a streak and a Git-style grid of the last months. Small
  celebrations at 7, 30 and 100 days in a row. Optional reminder notifications.
- **Tasks:** with a due day and time, and notes. They are your Apple Reminders, both ways.
- **Money:** expenses, income, refunds and transfers, accounts with balances, categories,
  monthly budgets, totals by day, week or month, the last 12 months, and CSV export.
- **iPhone widget** (Scriptable) in four sizes: tick habits and tasks from it, and it keeps the
  reminders and the Apple Reminders sync going.
- **Future updates:** a list in Settings to note ideas for the next version.

## How it works

```
 iPhone (home Wi-Fi)                          Windows laptop
 ───────────────────────────                  ──────────────────────────────────────────
 Web page (Safari, Home Screen) ─┐
 Shortcut buttons ───────────────┼─ HTTPS :8443 ─► Python server (lifemanager/)
 Scriptable widget ──────────────┘   token          │   FastAPI, one API at /api/v1
   ├─ draws the widget                              ▼
   ├─ schedules reminder notifications          SQLite data\life.db
   └─ syncs tasks ⇄ Apple Reminders             daily backups in data\backups\
```

- The **server** is a small Python program (FastAPI) on the laptop. It keeps everything in one
  SQLite file, `data\life.db`, makes a backup every day, and serves the web page and the API.
  It starts by itself when you sign in to Windows.
- **HTTPS** uses a certificate made on the laptop with mkcert. The iPhone trusts it because
  mkcert's root certificate is installed on the phone once.
- **Every device signs in with one token**, a long random string kept in the laptop's `.env`
  file. The web page asks for it once per browser; the widget keeps it in the iPhone's Keychain.
- **The widget script** runs on the iPhone in the Scriptable app. Besides drawing the widget, it
  schedules the habit reminders as local notifications (so they arrive while the laptop
  sleeps) and keeps the tasks the same as Apple Reminders, which only the phone can reach.

The details are in `docs/ARCHITECTURE.md`.

## Set it up

You need: a Windows laptop with **Python 3.12** and **PowerShell**, an **iPhone** with the free
**Scriptable** app, and both on the same Wi-Fi. For the tests, also **Node.js** (the widget tests)
and **Google Chrome** or Edge (the web page tests); without them those tests are skipped.

### 1. The laptop

From PowerShell, in the project folder:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m pytest                                   # every test should pass
powershell -ExecutionPolicy Bypass -File .\scripts\setup-https.ps1      # certificate and token
powershell -ExecutionPolicy Bypass -File .\scripts\setup-firewall.ps1   # one rule for port 8443
powershell -ExecutionPolicy Bypass -File .\scripts\install-autostart.ps1
powershell -ExecutionPolicy Bypass -File .\scripts\restart-server.ps1   # start it now
git config core.hooksPath scripts/git-hooks                            # the commit check (below)
```

- `setup-https.ps1` installs mkcert's root certificate on the laptop (choose **Yes** on the
  Windows security prompt), makes the server's certificate in `certs\` for
  `<laptop name>.local` and the laptop's Wi-Fi address, copies the root certificate for the
  iPhone to `certs\rootCA-for-iphone.crt`, and writes a new random token to `.env`. Its log is
  `data\setup.log`. The root's private key never leaves mkcert's own folder.
- `setup-firewall.ps1` asks for Administrator rights, then asks before each step: mark your home
  Wi-Fi as Private, allow port 8443 on Private networks only, and turn off older rules that let
  Python accept connections on Public networks. Its log is `data\firewall.log`.
- `install-autostart.ps1` makes a Windows task that starts the server hidden when you sign in,
  restarts it after a crash, and checks every 5 minutes that it is running.

Your laptop's address is `https://<laptop name>.local:8443`, where the name is what `hostname`
prints, in lower case. Open it in a browser on the laptop to check. The examples below say
`your-laptop.local`.

### 2. The iPhone

1. **Trust the certificate.** Send `certs\rootCA-for-iphone.crt` to the iPhone (AirDrop, or
   email it to yourself) and open it. Then, in the Settings app: **Profile Downloaded > Install**,
   and **General > About > Certificate Trust Settings**: turn on full trust for the mkcert
   certificate. Keep the profile installed.
2. **Web page.** Open `https://your-laptop.local:8443/` in Safari, paste the token, then
   **Share > Add to Home Screen**. To copy the token on the laptop, run
   `scripts\show-token-qr.ps1`: it shows the token as a QR code. On the iPhone, point the Camera
   at it, tap the text that appears and choose **Copy**.
3. **Widget.** In Scriptable, make a new script and paste all of `iphone/today-widget.js` into
   it. Run it once inside Scriptable (tap ▶). It asks for the laptop's address and the token
   and keeps both in the iPhone's Keychain, then asks to allow notifications and **Full Access**
   to Reminders. Then add a Scriptable widget to the home screen and choose this script in its
   settings.
4. **Shortcut buttons (optional).** For a one-tap habit button, make a Shortcut with
   **Get Contents of URL**: URL `https://your-laptop.local:8443/api/v1/log/<slug>`, Method
   **POST**, Header `Authorization` = `Bearer <token>`. Each habit's slug is on its page in the
   app. The same URL with Method **DELETE** takes a tick back.
5. **Sync when Reminders closes (optional).** In the Shortcuts app: **Automation > + > App**,
   pick **Reminders**, tick **Is Closed**, choose **Run Immediately**, then
   **New Blank Automation**. Add Scriptable's **Run Script** action, pick the Life Manager
   script, and leave **Run In App** off. Turn off **Notify When Run** to hide the notice.

## Using it

### Habits

**New habit** (or the gold **+** on the phone) adds one: a name, check or count, the weekdays,
an optional reminder time, and a picture and colour (guessed from the name, changeable). Today
shows today's habits as cards with a big tick (or **+1** for counted ones) and a grid of the
weeks behind. Open a habit for its full history, to edit it, change its place in the list, or
archive it.

### Tasks and Apple Reminders

Your tasks are the reminders in Apple Reminders, both ways:
- Every open reminder, from every Reminders list, is a task: ones added in Reminders, with
  Siri, on a Mac or on an Apple Watch.
- A task added in the app goes to your default Reminders list. Ticking, editing (title, notes,
  date and time) or deleting on either side follows on the other.

The widget script does the syncing: whenever the widget refreshes (iOS decides when, often every
15 minutes or so), when you tap **↻** on the widget, after a tap on the widget, and when
Reminders closes if you added the automation. Good to know:
- A task added on the laptop reaches Reminders at the phone's next sync. Away from home Wi-Fi,
  both sides catch up when you're back.
- If both sides change the same task before a sync, the app's change wins.
- Reminders done before the first sync, and ones added and ticked between two syncs, are not
  brought in as done tasks.
- Subtasks, tags, flags, priorities, images, locations and repeat rules stay in Reminders.
- **Settings > Apple Reminders** shows the last sync and what changed. If it says the phone
  couldn't read Reminders: iPhone Settings app > **Privacy & Security > Reminders > Scriptable
  > Full Access**.

### Money

The **Money** tab records expenses, income, refunds and transfers (rupees by default, with Indian
grouping such as ₹1,20,000; the currency is in Settings). Add one with **+ Expense** on Today, the
gold **+**, or **New** in the sidebar. Tap an entry to edit it; Delete has Undo. Search looks
through every month. Each **account** (UPI, Cash, Card, Bank or your own) has a balance: type
what it holds now in Settings, and entries keep it up to date. **Set budgets** gives a spending
category a monthly limit: amber at 90%, red when over. **Settings > Export entries** downloads a
CSV file for Excel or Google Sheets.

### The widget

| Size | Shows |
| --- | --- |
| Small | Habits done today and the last 11 weeks |
| Medium | The habit grid for the last 13 weeks and the first 3 tasks |
| Large | A grid for each of the first 4 habits, and the tasks |
| Extra large (iOS 26) | The overall grid, the 4 habit grids and up to 6 tasks |

Tap a habit's grid to tick it, or a task to mark it done; tap anywhere else to choose a habit.
Scriptable opens for a moment and shows what changed, with **Undo**. **↻** syncs with Reminders
and refreshes now; **Open ↗** opens the web page. Widgets can't run code themselves, so every tap
opens Scriptable briefly.

The bottom line says how fresh the data is: `Updated 08:23`; `Offline · last data 08:23` when the
laptop can't be reached; `Check the token` after a token change (run the script in Scriptable to
enter the new one); `Run in Scriptable to connect` before the first run. iOS decides when a widget
refreshes, roughly every 15 to 60 minutes, so a change made elsewhere shows later. To show it at
once, end a Shortcut with Scriptable's **Refresh All Widgets** action and **Go to Home Screen**.

**Updating the script:** open it in Scriptable, select all and paste the new file. Nothing needs
filling in: the address and token stay in the Keychain.

### Reminders

Each habit can have a reminder time (open the habit, turn on **Reminder**). The iPhone then
reminds you at that time on the habit's days, unless it's done already. A habit ticked with a
Shortcut or from the widget stops its reminder at once; one ticked in the web page stops it at the
widget's next refresh.

### Future updates

**Settings > Future updates** is a list for anything you'd like changed or added in the next
version: add, tick when done, edit with the pencil, delete with Undo.

## Running it

To see whether the server is running, or to start, stop or restart it, **double-click
`server.cmd`** in the project folder, or type `.\server status` (or `start`, `stop`, `restart`,
`log`) there. `docs/SERVER.md` explains what it shows and what to do.

| Script (in `scripts\`) | What it does |
| --- | --- |
| `setup-https.ps1` | One time: the certificate, the iPhone's copy of the root certificate, and a token in `.env` |
| `setup-firewall.ps1` | One time: the firewall rule for port 8443 on Private networks |
| `install-autostart.ps1` | One time: start the server when you sign in (`-Remove` takes it away) |
| `run-server.ps1` | Runs the server in this window (autostart uses it with `-KeepAlive`) |
| `server.ps1` | What `server.cmd` runs: status, start, stop, restart and the log (`docs/SERVER.md`) |
| `restart-server.ps1` | Restarts the server, for example after an update (`-StopOnly` stops it) |
| `backup-now.ps1` | Makes a backup now (one is made every day by itself) |
| `restore-backup.ps1` | Puts a backup back, keeping the current data as a `pre-restore` copy |
| `rotate-token.ps1` | Makes a new token, restarts the server and checks it; never shows it |
| `show-token-qr.ps1` | Shows the token as a QR code for the iPhone |

Run them as `powershell -ExecutionPolicy Bypass -File .\scripts\<name>.ps1`. The server's log is
`data\server.log`. The health check is `https://your-laptop.local:8443/api/v1/health`.

### Backups

A backup is made every day in `data\backups\life-YYYY-MM-DD.db`, and the last 14 are kept. To also
keep a copy elsewhere (a USB drive or a OneDrive folder), add `LM_BACKUP_COPY_DIR=D:\LifeManagerBackups`
to `.env`, create the folder and restart the server. With OneDrive, Microsoft holds a copy of all
the data, money included.

To go back to a backup, run `scripts\restore-backup.ps1`. It lists the backups, asks which one and
asks you to confirm, then stops the server, checks the backup is intact, saves the current data as
`data\backups\pre-restore-<date-time>.db`, puts the backup in place and starts the server. To undo
a restore, run it again and pick that copy.

### Changing the token

Change it whenever it might have leaked. On the laptop, run `scripts\rotate-token.ps1` (it writes a
new token to `.env`, restarts the server and checks the old one is refused), then
`scripts\show-token-qr.ps1`. Copy the token on the iPhone with the Camera, then:

| Where | What to do |
| --- | --- |
| Scriptable widget | Run the script in Scriptable. It says the token was refused and asks for the new one |
| Each Shortcut | In **Get Contents of URL > Headers**, set `Authorization` to `Bearer ` followed by the token |
| Each browser and the Home Screen app | Open the page, paste the token on the sign-in screen |

## Your data and secrets

Personal details never go into the repository:
- **`.env`** (ignored by git) holds the token and `LM_PRIVATE_WORDS`: your laptop's name, Wi-Fi
  name, address and folder, which must never be committed. `.env.example` shows every setting
  with made-up values.
- **`certs\`**, **`data\`** (the database, backups and logs) and test screenshots are ignored too.
- **The widget** keeps the laptop's address and the token in the iPhone's Keychain, not in the
  script.
- **The commit check** (`scripts/git-hooks/pre-commit`, turned on with
  `git config core.hooksPath scripts/git-hooks`) refuses a commit that contains the token or any
  of `LM_PRIVATE_WORDS`. `tests/test_private_words.py` checks every tracked file the same way.
- **The push check** (`scripts/git-hooks/pre-push`, turned on by the same command) refuses a push
  if any commit in it carries a personal email instead of a GitHub no-reply address, or holds the
  token or any of `LM_PRIVATE_WORDS` in its files or message.

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| Certificate warning on the iPhone | The mkcert profile isn't installed, or full trust is off (Settings > General > About > Certificate Trust Settings) |
| Page doesn't load | The laptop is asleep or on another Wi-Fi, the server isn't running (`.\server status` says, and `.\server restart` fixes it), or the Wi-Fi is marked Public (run `scripts\setup-firewall.ps1`) |
| 401, or "Check the token" | That device has an old token: see "Changing the token" |
| 503, or "Server has no token" | `.env` has no `LM_TOKEN` |
| 404 on `/log/...` | Wrong slug, or the habit is archived |
| Chrome on the iPhone can't connect, Safari can | iPhone Settings > Chrome > turn on **Local Network** |
| Typing the address without `https://` | The server redirects plain `http://` to `https://` |
| The widget says "Run in Scriptable to connect" | Run the script once inside Scriptable and enter the address and token |
| Tasks don't sync | Settings > Apple Reminders says why. Tap ↻ on the widget to sync now |
| `curl` error 35 on Windows | Add `--ssl-no-revoke` (local certificates have no revocation list) |
| Anything else | `data\server.log` |

## For developers

- `.venv\Scripts\python.exe -m pytest` runs every test: the API with a temporary database each, the
  widget script in Node.js with fake Scriptable objects (`tests/widget/harness.mjs`), and the web
  page in headless Chrome (`tests/ui/`, screenshots in `tests/ui/artifacts/`).
- The web page is plain HTML, CSS and JavaScript in `lifemanager/static/`, with no build step. The
  pictures and photos there are made from `design/` by `design/build_assets.py`.
- The database changes only through numbered migrations in `lifemanager/db.py`; old ones are never
  edited.

| Document | What's in it |
| --- | --- |
| `docs/SERVER.md` | Starting, stopping and checking the server |
| `docs/ARCHITECTURE.md` | Code layout, data model, API, sync, security |
| `docs/FEATURES.md` | What the app does, and ideas for later |
| `docs/PROJECT_REQUIREMENTS.md` | What the first version had to do |

Labels such as (D28) in the code and documents name entries in the design-decision log, which
is kept on the laptop with the build plan, handover notes and changelog, and not published.

Pictures: Microsoft's Fluent Emoji (MIT, `design/pictures/LICENSE-fluent-emoji.txt`). Photos:
see `design/backgrounds/CREDITS.md`.
