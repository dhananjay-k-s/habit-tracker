// Scriptable widget for Life Manager: habits, tasks (kept the same as Apple Reminders) and reminders.
// Paste this whole file into a script in the Scriptable app, then run it once inside Scriptable:
// it asks for the laptop's address and the token, and keeps them in this iPhone's Keychain.
// Later versions can be pasted over it with no editing. (You may fill in the two lines below
// instead; the script then saves them the same way. Never commit real values.)

const SERVER_HERE = "PASTE_SERVER_HERE"; // optional, e.g. https://your-laptop.local:8443
const TOKEN_HERE = "PASTE_TOKEN_HERE"; // optional: the LM_TOKEN value from .env on the laptop

const CACHE_FILE = "life-manager-today.json";
// iOS decides the real refresh time; this is only the earliest it may refresh.
// A shorter time can use up the daily refresh allowance sooner (see README).
const REFRESH_MINUTES = 15;
const DEFAULT_DAY_START = 4; // Used only until the server has told us its setting.

// ---- Connecting: the laptop's address and the token, kept in the Keychain -------------

let SERVER = "";
let TOKEN = "";
const KEY_SERVER = "life-manager-server";
const KEY_TOKEN = "life-manager-token";

// Reads the address and token (saving any filled in at the top). In the Scriptable app it
// asks for whatever is missing. Returns true when both are known.
async function connect() {
  if (SERVER_HERE && SERVER_HERE !== "PASTE_SERVER_HERE") Keychain.set(KEY_SERVER, cleanServer(SERVER_HERE));
  if (TOKEN_HERE && TOKEN_HERE !== "PASTE_TOKEN_HERE") Keychain.set(KEY_TOKEN, TOKEN_HERE.trim());
  SERVER = Keychain.contains(KEY_SERVER) ? Keychain.get(KEY_SERVER) : "";
  TOKEN = Keychain.contains(KEY_TOKEN) ? Keychain.get(KEY_TOKEN) : "";
  if (SERVER && TOKEN) return true;
  if (config.runsInWidget || config.runsInApp === false) return false; // Can't ask from here.
  return askConnection();
}

function cleanServer(v) {
  return v.trim().replace(/\/+$/, "");
}

async function askConnection(why) {
  const a = new Alert();
  a.title = "Connect to Life Manager";
  a.message = (why ? `${why}\n\n` : "")
    + "The laptop's address, like https://your-laptop.local:8443, and the token. "
    + "On the laptop, scripts\\show-token-qr.ps1 shows the token as a QR code. Both are kept in this iPhone's Keychain.";
  a.addTextField("https://your-laptop.local:8443", SERVER);
  a.addSecureTextField("Token", "");
  a.addAction("Save");
  a.addCancelAction("Cancel");
  if ((await a.present()) !== 0) return false;
  const server = cleanServer(a.textFieldValue(0) || "");
  const token = (a.textFieldValue(1) || "").trim() || TOKEN; // Empty: keep the token it had.
  if (!/^https:\/\/[^\s/]+$/.test(server) || !token) {
    await tell("Not saved", "The address must look like https://your-laptop.local:8443, and the token can't be empty.");
    return false;
  }
  Keychain.set(KEY_SERVER, server);
  Keychain.set(KEY_TOKEN, token);
  SERVER = server;
  TOKEN = token;
  return true;
}

// Returns { data, problem }. problem is null, "setup", "offline", "token" or "no-token".
// data is the latest reply, or the saved copy when the request failed.
async function loadData() {
  const fm = FileManager.local();
  const path = fm.joinPath(fm.documentsDirectory(), CACHE_FILE);
  let cached = null;
  try {
    if (fm.fileExists(path)) cached = JSON.parse(fm.readString(path));
  } catch (e) {
    cached = null;
  }
  if (!SERVER || !TOKEN) return { data: cached, problem: "setup" };
  // ?from= only labels the request in the server log, so refresh times can be checked.
  const from = config.runsInWidget ? "home" : "app";
  const req = new Request(`${SERVER}/api/v1/widget/today?from=${from}`);
  req.headers = { Authorization: `Bearer ${TOKEN}` };
  req.timeoutInterval = 8;
  let data;
  try {
    data = await req.loadJSON();
  } catch (e) {
    return { data: cached, problem: "offline" }; // Laptop off, asleep or unreachable.
  }
  const status = req.response ? req.response.statusCode : 0;
  if (status === 401) return { data: cached, problem: "token" };
  if (status === 503) return { data: cached, problem: "no-token" };
  if (!data || !data.activities) return { data: cached, problem: "offline" };
  fm.writeString(path, JSON.stringify(data));
  return { data, problem: null };
}

// Habit reminders (D21): the server lists the reminders still to come; this keeps
// the phone's scheduled notifications the same as that list. They are local
// notifications, so they still arrive while the laptop sleeps. A reminder for a
// habit is cancelled the next time this script runs after the habit is done.
const THREAD = "life-manager";

async function syncReminders(list) {
  const pending = (await Notification.allPending()).filter((n) => n.threadIdentifier === THREAD);
  const wanted = new Map(list.map((r) => [r.id, r]));
  const stale = pending.filter((n) => !wanted.has(n.identifier)).map((n) => n.identifier);
  if (stale.length) await Notification.removePending(stale);
  const have = new Set(pending.map((n) => n.identifier));
  let added = 0;
  for (const r of list) {
    if (have.has(r.id)) continue;
    const n = new Notification();
    n.identifier = r.id;
    n.threadIdentifier = THREAD;
    n.title = r.title;
    n.body = r.body;
    n.openURL = `${SERVER}/#today`;
    n.setTriggerDate(new Date(r.at)); // "YYYY-MM-DDTHH:MM" without a zone is the phone's local time.
    await n.schedule();
    added++;
  }
  return { scheduled: list.length, added, removed: stale.length };
}

const pad = (n) => String(n).padStart(2, "0");

// ---- Tasks = Apple Reminders (D28) ------------------------------------------------
// The tasks in the app are the reminders in Apple Reminders, both ways. Only the phone
// can reach Reminders, so this script syncs each time it runs: on a widget refresh,
// from the widget's ↻ button, after a tap, and from a Shortcuts automation when the
// Reminders app closes. Each sync: ask the laptop what Reminders still needs (new,
// changed and deleted tasks), make those changes in Reminders, then send the laptop
// what was done and every open reminder (plus the ones completed since the last sync).
const LINKS_FILE = "life-manager-links.json"; // Reminders made here, until the laptop has them.
const SYNC_FILE = "life-manager-sync.json"; // When the last sync worked.
const COMPLETED_DAYS = 3; // Read completed reminders back to the last sync, plus this.

function readJSON(name, fallback) {
  const fm = FileManager.local();
  const path = fm.joinPath(fm.documentsDirectory(), name);
  try {
    return fm.fileExists(path) ? JSON.parse(fm.readString(path)) : fallback;
  } catch (e) {
    return fallback;
  }
}

function writeJSON(name, value) {
  const fm = FileManager.local();
  fm.writeString(fm.joinPath(fm.documentsDirectory(), name), JSON.stringify(value));
}

const localDay = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const localTime = (d) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const localStamp = (d) => `${localDay(d)}T${localTime(d)}:${pad(d.getSeconds())}`;

function dateFrom(day, time) {
  const [y, m, dd] = day.split("-").map(Number);
  const [hh, mm] = (time || "00:00").split(":").map(Number);
  return new Date(y, m - 1, dd, hh, mm);
}

// A reminder as the laptop reads it.
function reminderOut(r) {
  const due = r.dueDate ? new Date(r.dueDate) : null;
  return {
    id: r.identifier,
    title: r.title || "",
    notes: r.notes || "",
    due_day: due ? localDay(due) : null,
    due_time: due && r.dueDateIncludesTime ? localTime(due) : null,
    done: !!r.isCompleted,
    completed_at: r.isCompleted && r.completionDate ? localStamp(new Date(r.completionDate)) : null,
  };
}

// Make a reminder say what the task says.
function fillReminder(r, t) {
  r.title = t.title;
  r.notes = t.notes || "";
  if (t.due_day) {
    r.dueDate = dateFrom(t.due_day, t.due_time);
    r.dueDateIncludesTime = !!t.due_time;
  } else {
    r.dueDate = null;
  }
  r.isCompleted = !!t.done;
}

async function completedSince(since) {
  if (typeof Reminder.completedBetween === "function") return Reminder.completedBetween(since, new Date());
  return (await Reminder.allCompleted()).filter((r) => r.completionDate && new Date(r.completionDate) >= since);
}

// Returns the laptop's counts ({added, changed, deleted, sent, ...}), or { problem } when the
// laptop can't be reached, or { error } when Reminders can't be read (not allowed yet).
async function syncTasks() {
  const box = await send("GET", "/reminders/outbox");
  if (box.problem) return { problem: box.problem };
  let open;
  try {
    open = await Reminder.allIncomplete();
  } catch (e) {
    const error = `Couldn't read Reminders: ${e}`;
    await send("POST", "/reminders/sync", { error });
    return { error };
  }
  let complete = true; // false: a missing reminder may only be unread, so the laptop deletes nothing.
  const last = readJSON(SYNC_FILE, {}).ok_at;
  const since = new Date((last ? new Date(last).getTime() : Date.now()) - COMPLETED_DAYS * 86400000);
  let done = [];
  try {
    done = await completedSince(since);
  } catch (e) {
    complete = false;
  }
  const byId = new Map([...open, ...done].map((r) => [r.identifier, r]));
  const links = readJSON(LINKS_FILE, {}); // task id -> { reminder_id, version }
  const applied = { created: [], updated: [], missing: [], removed: [] };
  const linked = (taskId, reminderId, version) => {
    links[taskId] = { reminder_id: reminderId, version };
    writeJSON(LINKS_FILE, links); // Saved first, so a lost reply can never make a second copy.
  };
  let list = null;
  for (const t of box.reply.create || []) {
    const known = links[t.task_id] && byId.get(links[t.task_id].reminder_id);
    const r = known || new Reminder();
    if (!known) r.calendar = list || (list = await Calendar.defaultForReminders());
    fillReminder(r, t);
    r.save();
    byId.set(r.identifier, r);
    linked(t.task_id, r.identifier, t.version);
  }
  for (const t of box.reply.update || []) {
    const r = byId.get(t.reminder_id);
    if (!r) {
      applied.missing.push(t.task_id);
      continue;
    }
    fillReminder(r, t);
    r.save();
    applied.updated.push({ task_id: t.task_id, version: t.version });
  }
  for (const id of box.reply.remove || []) {
    const r = byId.get(id);
    if (r) r.remove();
    byId.delete(id);
    applied.removed.push(id);
  }
  applied.created = Object.entries(links).map(([id, l]) => ({ task_id: Number(id), reminder_id: l.reminder_id, version: l.version }));
  const res = await send("POST", "/reminders/sync", { reminders: [...byId.values()].map(reminderOut), complete, applied });
  if (res.problem) return { problem: res.problem };
  writeJSON(LINKS_FILE, {});
  writeJSON(SYNC_FILE, { ok_at: new Date().toISOString() });
  return res.reply;
}

function syncChanged(r) {
  return !!r && (r.added || r.changed || r.deleted || r.sent) > 0;
}

function syncText(r) {
  if (r.problem) return FAILED[r.problem];
  if (r.error) return "Couldn't read Reminders. Allow Scriptable to use them: Settings app > Privacy & Security > Reminders > Scriptable > Full Access.";
  const from = [r.added && `${r.added} new`, r.changed && `${r.changed} changed`, r.deleted && `${r.deleted} deleted`].filter(Boolean);
  const parts = [];
  if (from.length) parts.push(`From Reminders: ${from.join(", ")}.`);
  if (r.sent) parts.push(`To Reminders: ${r.sent} change${r.sent > 1 ? "s" : ""}.`);
  if (r.held_back) parts.push(`${r.held_back} tasks are missing from Reminders, so none were deleted. Check Reminders, then sync again.`);
  return parts.length ? parts.join(" ") : "Tasks and Reminders already match.";
}

function timeLabel(iso) {
  const d = new Date(iso);
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function dayLabel(dayIso) {
  const [y, m, d] = dayIso.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

// The day the app counts as "today": before the day-start hour it is still yesterday.
function logicalToday(dayStartHour) {
  const d = new Date(Date.now() - dayStartHour * 3600 * 1000);
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function rowText(a) {
  if (a.target > 1) return `${a.done ? "✓" : "○"}  ${a.name}  ${a.count}/${a.target}`;
  return `${a.done ? "✓" : "○"}  ${a.name}`;
}

function addSmall(w, text, opacity, color) {
  const t = w.addText(text);
  t.font = Font.systemFont(10);
  t.textOpacity = opacity;
  if (color) t.textColor = color;
  t.lineLimit = 1;
  return t;
}

// The list layout from v0.1: used for lock-screen sizes, and when an older server
// doesn't send the grid fields yet.
async function buildListWidget(data, problem) {
  const family = config.widgetFamily || "medium";
  const maxRows = family === "large" ? 10 : 4;
  const warn = Color.dynamic(new Color("#B4432E"), new Color("#EE8A73"));

  const w = new ListWidget();
  // Set on every path, including the early returns below.
  w.refreshAfterDate = new Date(Date.now() + REFRESH_MINUTES * 60 * 1000);
  w.setPadding(14, 14, 14, 14);
  w.backgroundColor = Color.dynamic(new Color("#FFFFFF"), new Color("#1C1C1E"));
  if (SERVER) w.url = SERVER; // Tapping the widget opens the web page.

  const fromToday = data && data.day === logicalToday(data.day_starts_at_hour ?? DEFAULT_DAY_START);
  const title = w.addText(!data || fromToday ? "Today" : dayLabel(data.day));
  title.font = Font.boldSystemFont(15);
  w.addSpacer(4);

  const problemText = {
    setup: "Run this script once in Scriptable to connect",
    token: "Check the token",
    "no-token": "Server has no token",
    offline: "Offline",
  }[problem];

  if (!data) {
    const msg = w.addText(problem === "offline" ? "No data yet. Is the laptop on?" : problemText);
    msg.font = Font.systemFont(12);
    if (problem !== "offline") msg.textColor = warn;
    return w;
  }

  const done = data.activities.filter((a) => a.done).length;
  const parts = [`${done} of ${data.activities.length} done`];
  if (data.tasks_due) parts.push(`${data.tasks_due} due`);
  if (data.tasks_open) parts.push(`${data.tasks_open} open`);
  const s = w.addText(parts.join(" · "));
  s.font = Font.systemFont(12);
  s.textOpacity = 0.7;
  s.lineLimit = 1;
  w.addSpacer(6);

  // Show unfinished habits first so the important ones fit.
  const rows = [...data.activities].sort((a, b) => Number(a.done) - Number(b.done));
  for (const a of rows.slice(0, maxRows)) {
    const row = w.addText(rowText(a));
    row.font = Font.systemFont(family === "small" ? 13 : 14);
    row.textOpacity = a.done ? 0.55 : 1;
    row.lineLimit = 1;
  }
  if (rows.length > maxRows) {
    const more = w.addText(`+${rows.length - maxRows} more`);
    more.font = Font.systemFont(11);
    more.textOpacity = 0.5;
  }

  w.addSpacer();
  const when = fromToday ? timeLabel(data.updated_at) : `${dayLabel(data.day)}, ${timeLabel(data.updated_at)}`;
  if (problem) {
    addSmall(w, `${problemText} · last data ${when}`, problem === "offline" ? 0.6 : 1, problem === "offline" ? null : warn);
  } else {
    addSmall(w, `Updated ${when}`, 0.5);
  }
  return w;
}

// ---- Grid widget (plan 4.3, D25) ------------------------------------------------------
// Git-style grids: one column per week, Monday at the top. Drawn once as an image.
// The widget is always dark, as in design/mockups/widgets: the grids are images and
// can't follow light and dark mode.

// Points on an iPhone 17. Extra large (iOS 26 on iPhone) was measured from the owner's
// screenshot: the same width as large and 593 points tall.
const SIZES = { small: [170, 170], medium: [364, 170], large: [364, 382], extraLarge: [364, 593] };
// What the two big sizes show. Extra large adds the overall grid for all habits on top.
const BIG = { large: { habits: 4, tasks: 3, overall: false }, extraLarge: { habits: 4, tasks: 6, overall: true } };

// iOS may name a home-screen size the script doesn't know (iOS 26 added an extra
// large size on iPhone). Anything that isn't a lock-screen size gets the biggest layout
// instead of the old list.
function sizeName(family) {
  if (SIZES[family]) return family;
  if (!family || /^accessory/.test(family)) return null;
  return "extraLarge";
}
const PAD = 14;
const INK = Color.dynamic(new Color("#ffffff"), new Color("#ffffff"));
const FAINT = new Color("#ffffff", 0.6);
const WARN_TEXT = new Color("#ff8a7a");
const GOLD = "#e6c65c";
// Cell shades. Unplanned days are fainter than missed ones; future days are not drawn.
const UNPLANNED = 0.045;
const MISSED = 0.12;

function shade(v) {
  return 0.3 + 0.7 * Math.max(0, Math.min(1, v)); // Some progress is visible; done is full colour.
}

// values: one per day from history_start (a Monday) to today. Shows the last `weeks` weeks.
function gridImage(values, color, weeks, pitch) {
  const gap = Math.max(2, Math.round(pitch * 0.22));
  const cell = pitch - gap;
  const total = values.length;
  const cols = Math.ceil(total / 7);
  const shown = Math.min(weeks, cols);
  const ctx = new DrawContext();
  ctx.size = new Size(shown * pitch - gap, 7 * pitch - gap);
  ctx.opaque = false;
  ctx.respectScreenScale = true;
  const r = Math.max(2, cell * 0.28);
  for (let c = 0; c < shown; c++) {
    for (let row = 0; row < 7; row++) {
      const i = (cols - shown + c) * 7 + row;
      if (i < 0 || i >= total) continue; // Future days stay empty.
      const v = values[i];
      const fill = v === null || v === undefined ? new Color("#ffffff", UNPLANNED)
        : v <= 0 ? new Color("#ffffff", MISSED) : new Color(color, shade(v));
      const p = new Path();
      p.addRoundedRect(new Rect(c * pitch, row * pitch, cell, cell), r, r);
      ctx.addPath(p);
      ctx.setFillColor(fill);
      ctx.fillPath();
      if (i === total - 1) { // Today has an outline.
        const o = new Path();
        o.addRoundedRect(new Rect(c * pitch + 0.75, row * pitch + 0.75, cell - 1.5, cell - 1.5), r, r);
        ctx.addPath(o);
        ctx.setStrokeColor(new Color("#ffffff", 0.95));
        ctx.setLineWidth(1.5);
        ctx.strokePath();
      }
    }
  }
  return ctx.getImage();
}

// Habit and category pictures, saved on the phone after the first download so the
// widget still shows them while the laptop is asleep.
async function picture(name, mayDownload) {
  if (!/^[a-z0-9_]{1,40}$/.test(name || "")) return null;
  const fm = FileManager.local();
  const dir = fm.joinPath(fm.documentsDirectory(), "life-manager-pictures");
  const path = fm.joinPath(dir, `${name}.png`);
  if (fm.fileExists(path)) return fm.readImage(path);
  if (!mayDownload) return null;
  try {
    const req = new Request(`${SERVER}/static/pictures/${name}.png`);
    req.timeoutInterval = 5;
    const img = await req.loadImage();
    if (!fm.fileExists(dir)) fm.createDirectory(dir, true);
    fm.writeImage(path, img);
    return img;
  } catch (e) {
    return null; // Shown without its picture this time.
  }
}

function addLabel(stack, text, font, color, opacity = 1) {
  const t = stack.addText(text);
  t.font = font;
  t.textColor = color || INK;
  t.textOpacity = opacity;
  t.lineLimit = 1;
  t.minimumScaleFactor = 0.75; // Long names shrink a little, then end with "…".
  return t;
}

async function header(stack, pic, text, mayDownload, size = 15) {
  const h = stack.addStack();
  h.layoutHorizontally();
  h.centerAlignContent();
  h.spacing = 6;
  const img = await picture(pic, mayDownload);
  if (img) h.addImage(img).imageSize = new Size(size + 3, size + 3);
  addLabel(h, text, Font.boldSystemFont(size));
  return h;
}

function daysBetween(a, b) {
  const [y1, m1, d1] = a.split("-").map(Number);
  const [y2, m2, d2] = b.split("-").map(Number);
  return Math.round((Date.UTC(y2, m2 - 1, d2) - Date.UTC(y1, m1 - 1, d1)) / 86400000);
}

function dueLabel(task, today) {
  if (!task.due_day) return null;
  const late = daysBetween(task.due_day, today);
  if (late <= 0) return { text: "Today", warn: false };
  return { text: late === 1 ? "1 day overdue" : `${late} days overdue`, warn: true };
}

function habitStatus(h) {
  if (!h.scheduled) return { text: "–", color: FAINT };
  if (h.done) return { text: "✓", color: new Color(h.color) };
  if (h.target > 1) return { text: `${h.count}/${h.target}`, color: FAINT };
  return { text: "○", color: FAINT };
}

// Tapping the widget (D26): a habit ticks it, a task marks it done, anywhere else lists the
// habits still open today to tick one. Only the "Open ↗" button opens the web page. iOS lets
// only native apps run code inside a widget, so each tap opens Scriptable for a moment: it
// shows what changed, with Undo. Then swipe home; the widget catches up at its next refresh.
// A link that runs this script in the Scriptable app with the given action (see runAction).
function actionURL(params) {
  const q = Object.entries(params).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join("&");
  return `scriptable:///run/${encodeURIComponent(Script.name())}?${q}`;
}

// The only part of the grid widget that opens the web page.
function openButton(stack) {
  const b = stack.addStack();
  b.url = `${SERVER}/#today`;
  b.setPadding(4, 9, 4, 9);
  b.cornerRadius = 11;
  b.backgroundColor = new Color("#ffffff", 0.14);
  addLabel(b, "Open ↗", Font.semiboldSystemFont(11));
}

// ↻ syncs with Reminders and refreshes the data now (Scriptable opens for a moment).
function syncButton(stack) {
  const b = stack.addStack();
  b.url = actionURL({ sync: 1 });
  b.setPadding(4, 8, 4, 8);
  b.cornerRadius = 11;
  b.backgroundColor = new Color("#ffffff", 0.14);
  addLabel(b, "↻", Font.semiboldSystemFont(11));
}

function footer(w, data, problem, extra, short = false) {
  const row = w.addStack();
  row.layoutHorizontally();
  row.centerAlignContent();
  if (short) shortFooterText(row, data, problem);
  else footerText(row, data, problem, extra);
  row.addSpacer();
  syncButton(row);
  row.addSpacer(6);
  openButton(row);
}

function footerText(w, data, problem, extra) {
  const fromToday = data.day === logicalToday(data.day_starts_at_hour ?? DEFAULT_DAY_START);
  const when = fromToday ? timeLabel(data.updated_at) : `${dayLabel(data.day)}, ${timeLabel(data.updated_at)}`;
  const problemText = { setup: "Run in Scriptable to connect", token: "Check the token", "no-token": "Server has no token", offline: "Offline" }[problem];
  const parts = [problem ? `${problemText} · last data ${when}` : `Updated ${when}`];
  if (extra) parts.push(extra);
  addLabel(w, parts.join(" · "), Font.systemFont(10), problem && problem !== "offline" ? WARN_TEXT : FAINT,
    problem ? 1 : 0.8);
}

// The small widget has room for only a word or the time beside its two buttons.
function shortFooterText(w, data, problem) {
  const word = { setup: "Set up", token: "Token?", "no-token": "No token", offline: "Offline" }[problem];
  addLabel(w, word || timeLabel(data.updated_at), Font.systemFont(10), problem && problem !== "offline" ? WARN_TEXT : FAINT,
    problem ? 1 : 0.8);
}

async function buildGridWidget(data, problem, family) {
  const [width] = SIZES[family];
  const inner = width - 2 * PAD;
  const fresh = !problem;
  const planned = data.habits.filter((h) => h.scheduled);
  const doneToday = planned.filter((h) => h.done).length;
  const tasks = Array.isArray(data.tasks) ? data.tasks : [];
  const pending = data.tasks_pending ?? tasks.length;

  const w = new ListWidget();
  w.refreshAfterDate = new Date(Date.now() + REFRESH_MINUTES * 60 * 1000);
  w.setPadding(PAD, PAD, PAD, PAD);
  w.backgroundColor = new Color("#141414");
  w.url = actionURL({ pick: 1 }); // Any spot without its own link: choose a habit to tick.

  if (family === "small") {
    const h = w.addStack();
    h.layoutHorizontally();
    h.centerAlignContent();
    h.spacing = 6;
    const img = await picture("fire", fresh);
    if (img) h.addImage(img).imageSize = new Size(22, 22);
    addLabel(h, `${doneToday}/${planned.length}`, Font.boldRoundedSystemFont(22));
    h.addSpacer(4);
    addLabel(h, "habits", Font.systemFont(12), FAINT);
    w.addSpacer(8);
    w.addImage(gridImage(data.overall, GOLD, 11, 13));
    w.addSpacer();
    footer(w, data, problem, null, true);
    return w;
  }

  if (family === "medium") {
    const row = w.addStack();
    row.layoutHorizontally();
    row.topAlignContent();
    const left = row.addStack();
    left.layoutVertically();
    left.url = actionURL({ pick: 1 });
    await header(left, "fire", `Habits ${doneToday}/${planned.length}`, fresh);
    left.addSpacer(8);
    const withTasks = tasks.length > 0;
    left.addImage(gridImage(data.overall, GOLD, withTasks ? 13 : 16, 14));
    if (withTasks) {
      row.addSpacer(14);
      const right = row.addStack();
      right.layoutVertically();
      await header(right, "bookmark_tabs", `To do ${pending}`, fresh);
      right.addSpacer(5);
      // Height budget (142 pt inside the padding): header 18 + 3 × (title 17 + due 14 + 2) + footer 12.
      for (const t of tasks.slice(0, 3)) {
        const item = right.addStack();
        item.layoutVertically();
        item.url = actionURL({ task: t.id });
        addLabel(item, t.title, Font.semiboldSystemFont(14));
        const due = dueLabel(t, data.day);
        if (due) addLabel(item, due.text, Font.systemFont(11.5), due.warn ? WARN_TEXT : FAINT);
        right.addSpacer(2);
      }
    } else {
      row.addSpacer();
    }
    w.addSpacer();
    footer(w, data, problem, withTasks ? null : "All tasks done");
    return w;
  }

  // Large: a grid for each of the first 4 habits, in the app's order, then up to 3 tasks.
  // Extra large: the overall grid, then the same 4 habits and up to 6 tasks
  // (565 pt inside the padding: overall 128 + 2 rows × 114 + rule 11 + tasks 138 + footer 12 = 517).
  const big = BIG[family];
  if (big.overall) {
    const top = w.addStack();
    top.layoutVertically();
    top.url = actionURL({ pick: 1 });
    await header(top, "fire", `Habits ${doneToday}/${planned.length}`, fresh);
    top.addSpacer(6);
    top.addImage(gridImage(data.overall, GOLD, 16, 14));
    w.addSpacer(12);
  }
  const shown = data.habits.slice(0, big.habits);
  const twoUp = shown.length >= 3;
  const tileWidth = twoUp ? (inner - 12) / 2 : inner;
  // Height budget (354 pt inside the padding): 2 rows × (header 18 + 5 + grid 81) + tasks 82 + footer 12.
  const pitch = twoUp ? 12 : 13;
  const weeks = Math.min(16, Math.floor((tileWidth + 3) / pitch));
  if (!shown.length) {
    addLabel(w, "No habits yet", Font.semiboldSystemFont(15));
    addLabel(w, "Add one in Life Manager.", Font.systemFont(12), FAINT);
  }
  for (let i = 0; i < shown.length; i += twoUp ? 2 : 1) {
    const line = w.addStack();
    line.layoutHorizontally();
    line.spacing = 12;
    for (const h of shown.slice(i, i + (twoUp ? 2 : 1))) {
      const tile = line.addStack();
      tile.layoutVertically();
      tile.size = new Size(tileWidth, 0);
      tile.url = actionURL({ tick: h.slug });
      const head = await header(tile, h.picture, h.name, fresh, 14);
      head.addSpacer();
      const st = habitStatus(h);
      addLabel(head, st.text, Font.semiboldSystemFont(13), st.color);
      tile.addSpacer(5);
      tile.addImage(gridImage(h.history, h.color, weeks, pitch));
    }
    w.addSpacer(10);
  }
  const rule = w.addStack();
  rule.size = new Size(inner, 1);
  rule.backgroundColor = new Color("#ffffff", 0.12);
  w.addSpacer(10);
  const list = w.addStack();
  list.layoutVertically();
  if (!tasks.length) {
    await header(list, "bookmark_tabs", "All tasks done", fresh);
  } else {
    await header(list, "bookmark_tabs", `To do ${pending}`, fresh);
    list.addSpacer(4);
    for (const t of tasks.slice(0, big.tasks)) {
      const r = list.addStack();
      r.url = actionURL({ task: t.id });
      r.layoutHorizontally();
      r.centerAlignContent();
      r.spacing = 8;
      addLabel(r, t.title, Font.semiboldSystemFont(14));
      r.addSpacer();
      const due = dueLabel(t, data.day);
      if (due) addLabel(r, due.text, Font.systemFont(12), due.warn ? WARN_TEXT : FAINT);
      list.addSpacer(3);
    }
  }
  w.addSpacer();
  const more = data.habits.length - shown.length;
  footer(w, data, problem, more > 0 ? `+${more} more habit${more > 1 ? "s" : ""}` : null);
  return w;
}

async function buildWidget(data, problem) {
  const family = sizeName(config.widgetFamily || "medium");
  if (data && Array.isArray(data.habits) && Array.isArray(data.overall) && family) {
    return buildGridWidget(data, problem, family);
  }
  return buildListWidget(data, problem);
}

// ---- Taps on the widget (D26) ---------------------------------------------------

async function send(method, path, body) {
  if (!SERVER || !TOKEN) return { problem: "setup" };
  const req = new Request(`${SERVER}/api/v1${path}`);
  req.method = method;
  req.headers = { Authorization: `Bearer ${TOKEN}`, "Content-Type": "application/json" };
  if (body) req.body = JSON.stringify(body);
  req.timeoutInterval = 8;
  let reply = null;
  try {
    reply = await req.loadJSON();
  } catch (e) {
    return { problem: "offline" };
  }
  const status = req.response ? req.response.statusCode : 0;
  if (status === 401 || status === 503) return { problem: "token" };
  if (status >= 400 || !reply) return { problem: "gone" };
  return { reply };
}

async function tell(title, message, undo) {
  const a = new Alert();
  a.title = title;
  a.message = message;
  a.addAction("OK");
  if (undo) a.addAction("Undo");
  return (await a.presentAlert()) === 1;
}

const FAILED = {
  setup: "This script isn't connected yet. Run it once in the Scriptable app (tap ▶) and enter the laptop's address and the token.",
  offline: "Couldn't reach the laptop, so nothing changed. Is it awake and on the same Wi-Fi?",
  token: "The laptop didn't accept the token, so nothing changed. Run this script in the Scriptable app to enter the new one.",
  gone: "That isn't on the laptop any more, so nothing changed.",
};

function countText(r) {
  return r.target > 1 ? `${r.count} of ${r.target}` : r.done ? "Done for today" : "Not done";
}

async function tickHabit(slug, cached) {
  const h = (cached?.habits || []).find((x) => x.slug === slug);
  const name = h ? h.name : slug;
  if (h && h.done && h.target === 1) {
    // Already done: offer to take the tick back rather than add nothing.
    if (!(await tell(`${name} ✓`, "Already done today.", true))) return;
    const r = await send("DELETE", `/log/${encodeURIComponent(slug)}`);
    await tell(r.problem ? "Not changed" : `${name}`, r.problem ? FAILED[r.problem] : "Tick taken back.");
    return;
  }
  const r = await send("POST", `/log/${encodeURIComponent(slug)}`);
  if (r.problem) return tell("Not ticked", FAILED[r.problem]);
  if (await tell(`${name}${r.reply.done ? " ✓" : ""}`, countText(r.reply), true)) {
    const u = await send("DELETE", `/log/${encodeURIComponent(slug)}`);
    await tell(u.problem ? "Undo didn't work" : "Undone", u.problem ? FAILED[u.problem] : `${name}: ${countText(u.reply)}`);
  }
}

async function finishTask(id, cached) {
  const t = (cached?.tasks || []).find((x) => String(x.id) === String(id));
  const r = await send("PATCH", `/tasks/${encodeURIComponent(id)}`, { done: true });
  if (r.problem) return tell("Not changed", FAILED[r.problem]);
  const title = r.reply.title || (t && t.title) || "Task";
  if (await tell(`${title} ✓`, "Marked done.", true)) {
    const u = await send("PATCH", `/tasks/${encodeURIComponent(id)}`, { done: false });
    await tell(u.problem ? "Undo didn't work" : "Undone", u.problem ? FAILED[u.problem] : `${title} is back on the list.`);
  }
}

async function pickHabit(fresh) {
  const open = (fresh?.habits || []).filter((h) => h.scheduled && !h.done);
  if (!fresh) return tell("Not ticked", FAILED.offline);
  if (!open.length) return tell("All done today", "Every habit planned for today is ticked.");
  const a = new Alert();
  a.title = "Tick a habit";
  for (const h of open) a.addAction(h.target > 1 ? `${h.name}  ${h.count}/${h.target}` : h.name);
  a.addCancelAction("Cancel");
  const i = await a.presentSheet();
  if (i >= 0 && i < open.length) await tickHabit(open[i].slug, fresh);
}

// Run by a tap on the widget: do the action, then sync and refresh the saved data and reminders.
async function runAction(q) {
  if (q.sync) {
    const r = await syncTasks();
    await tell(r.problem || r.error ? "Not synced" : "Synced with Reminders", syncText(r));
  } else {
    const { data: now, problem: p } = await loadData();
    if (q.tick) await tickHabit(q.tick, now);
    else if (q.task) await finishTask(q.task, now);
    else await pickHabit(p ? null : now);
    try { await syncTasks(); } catch (e) { /* The next refresh tries again. */ }
  }
  const after = await loadData();
  if (!after.problem && after.data && Array.isArray(after.data.reminders)) {
    try { await syncReminders(after.data.reminders); } catch (e) { /* The next refresh tries again. */ }
  }
}

const query = (typeof args !== "undefined" && args.queryParameters) || {};
await connect();
if (!config.runsInWidget && (query.tick || query.task || query.pick || query.sync)) {
  await runAction(query);
} else {
  let { data, problem } = await loadData();
  // In the app, a token the laptop refuses (changed with rotate-token) can be put right here.
  const inApp = !config.runsInWidget && config.runsInApp !== false;
  if (inApp && problem === "token" && (await askConnection("The laptop didn't accept the token. It may have been changed."))) {
    ({ data, problem } = await loadData());
  }
  // Online: sync with Reminders too, and reload if that changed any task.
  let synced = null;
  if (!problem) {
    try {
      synced = await syncTasks();
    } catch (e) {
      synced = { error: String(e) };
    }
    if (syncChanged(synced)) ({ data, problem } = await loadData());
  }
  // Only fresh data changes the reminders; offline, the ones already scheduled stay.
  let sync = null;
  if (!problem && data && Array.isArray(data.reminders)) {
    try {
      sync = await syncReminders(data.reminders);
    } catch (e) {
      sync = { error: String(e) };
    }
  }
  const fromShortcut = !config.runsInWidget && config.runsInApp === false;
  const widget = fromShortcut ? null : await buildWidget(data, problem);
  if (config.runsInWidget) {
    Script.setWidget(widget);
  } else if (fromShortcut) {
    // From a Shortcuts automation (e.g. when Reminders closes): sync quietly.
    Script.setShortcutOutput(problem ? FAILED[problem] || "Offline" : syncText(synced || {}));
  } else {
    // Run from the Scriptable app: also say what happened to the reminders and the sync.
    // The first run here is when iOS asks to allow notifications and Reminders.
    if (sync) {
      const a = new Alert();
      a.title = "Life Manager reminders";
      a.message = (sync.error ? `Couldn't schedule reminders: ${sync.error}`
        : `${sync.scheduled} coming up (${sync.added} new, ${sync.removed} removed).`)
        + (synced && !synced.problem ? `\n\nTasks: ${syncText(synced)}` : "");
      a.addAction("OK");
      await a.present();
    }
    await widget.presentMedium();
  }
}
Script.complete();
