// Life Manager web page. Plain JS, no build step.
// All data is rendered with DOM methods (never innerHTML), so names and notes
// cannot inject markup. Views are addressed by the URL hash: #today, #habits,
// #habits/<id>, #habits/new, #tasks, #money, #settings. Money screens are in money.js.
"use strict";

const TOKEN_KEY = "lm_token";
const DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];
const DAY_SHORT = { mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu", fri: "Fri", sat: "Sat", sun: "Sun" };
const SVG_NS = "http://www.w3.org/2000/svg";
const desktop = window.matchMedia("(min-width: 900px)");

const state = {
  view: "today",
  today: null,          // "YYYY-MM-DD" from the server (4 AM rule applied there)
  selected: null,       // habit id, "new", or null
  taskFilter: "open",
  editingTask: null,
  habits: [],
  ticked: null,         // habit id just ticked: its redrawn card plays the tick animation (4.4d)
  streaks: {},          // habit id -> current streak, from the last /today
};

// ---- DOM helpers ------------------------------------------------------------

const $ = (id) => document.getElementById(id);

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(props)) {
    if (v === false || v == null) continue;
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) node.append(c);
  return node;
}

function svg(tag, attrs = {}, ...children) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
  node.append(...children);
  return node;
}

function icon(name) {
  return svg("svg", { class: "i", "aria-hidden": "true" }, svg("use", { href: `#i-${name}` }));
}

// If anything fails before the first screen is drawn, say so instead of showing a blank page.
window.addEventListener("error", () => {
  if ($("app")?.hidden && $("login")?.hidden && !$("boot-error")) {
    document.body.append(el("div", { id: "boot-error", class: "login" },
      el("div", { class: "login-card" },
        el("h1", {}, "Couldn't start"),
        el("p", { class: "muted" }, "The page didn't load properly. Reloading usually fixes it."),
        el("button", { type: "button", class: "btn primary block", onclick: () => location.reload() }, "Reload"))));
  }
});

// ---- Dates (local time, no UTC shifts) ----------------------------------------

const pad = (n) => String(n).padStart(2, "0");
function parseDay(iso) {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}
function isoDay(date) {
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}
function addDays(iso, n) {
  const d = parseDay(iso);
  d.setDate(d.getDate() + n);
  return isoDay(d);
}
const weekdayIndex = (iso) => (parseDay(iso).getDay() + 6) % 7; // Mon = 0
const fmtLong = (iso) => parseDay(iso).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
const fmtShort = (iso) => parseDay(iso).toLocaleDateString(undefined, { day: "numeric", month: "short" });
const fmtWeekday = (iso) => parseDay(iso).toLocaleDateString(undefined, { weekday: "short" });

// "18:30" -> "6:30 PM" (or "18:30"), in the device's own style.
const fmtTime = (hhmm) => {
  const [h, m] = hhmm.split(":").map(Number);
  return new Date(2000, 0, 1, h, m).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
};

// The due label, with the time when the task has one (D28: Reminders can carry a time).
function dueInfo(task) {
  const info = dueDay(task);
  if (info && task.due_time) info.text += ` ${fmtTime(task.due_time)}`;
  return info;
}

function dueDay(task) {
  if (!task.due_day || !state.today) return null;
  const t = state.today;
  if (task.done) return { text: fmtShort(task.due_day), tone: "" };
  if (task.due_day < t) {
    const days = Math.round((parseDay(t) - parseDay(task.due_day)) / 864e5);
    return { text: days === 1 ? "Yesterday" : `${days} days overdue`, tone: "danger" };
  }
  if (task.due_day === t) return { text: "Today", tone: "today" };
  if (task.due_day === addDays(t, 1)) return { text: "Tomorrow", tone: "" };
  if (task.due_day <= addDays(t, 6)) return { text: fmtWeekday(task.due_day), tone: "" };
  return { text: fmtShort(task.due_day), tone: "" };
}

function scheduleLabel(days) {
  const s = days.join();
  if (days.length === 7) return "Every day";
  if (s === "mon,tue,wed,thu,fri") return "Weekdays";
  if (s === "sat,sun") return "Weekends";
  return days.map((d) => DAY_SHORT[d]).join(", ");
}

function greeting() {
  const h = new Date().getHours();
  if (h < 5) return "Good night";
  if (h < 12) return "Good morning";
  if (h < 17) return "Good afternoon";
  return "Good evening";
}

const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;

// ---- Toast ------------------------------------------------------------------

let toastTimer = null;
function toast(message, { action, onAction, error = false } = {}) {
  const t = $("toast");
  t.replaceChildren(el("span", {}, message));
  if (action) {
    t.append(el("button", { class: "toast-btn", type: "button", onclick: () => { hideToast(); onAction(); } }, action));
  }
  t.classList.toggle("error", error);
  t.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(hideToast, action ? 6000 : 3200);
}
function hideToast() {
  $("toast").classList.remove("show");
}

// ---- API --------------------------------------------------------------------

class AuthError extends Error {}

function setOnline(ok) {
  $("offline").hidden = ok;
  $("conn").classList.toggle("bad", !ok);
  $("conn-text").textContent = ok ? "Connected" : "Offline";
}

async function api(method, path, body, { raw = false } = {}) {
  const token = localStorage.getItem(TOKEN_KEY);
  if (!token) throw new AuthError();
  let res;
  try {
    res = await fetch(`/api/v1${path}`, {
      method,
      headers: { Authorization: `Bearer ${token}`, ...(body ? { "Content-Type": "application/json" } : {}) },
      body: body ? JSON.stringify(body) : undefined,
    });
  } catch {
    setOnline(false);
    throw new Error("offline");
  }
  setOnline(true);
  if (res.status === 401) throw new AuthError();
  if (!res.ok) {
    let msg = `Something went wrong (${res.status})`;
    try {
      const j = await res.json();
      if (typeof j.detail === "string") msg = j.detail;
      else if (Array.isArray(j.detail)) msg = j.detail.map((e) => e.msg.replace(/^Value error, /, "")).join("; ");
    } catch {}
    const err = new Error(msg);
    err.shown = true;
    toast(msg, { error: true });
    throw err;
  }
  if (raw) return res; // For files (CSV export).
  return res.status === 204 ? null : res.json();
}

async function run(fn) {
  try {
    return await fn();
  } catch (e) {
    if (e instanceof AuthError) showLogin("Please sign in again.");
    else if (e.message !== "offline" && !e.shown) { console.error(e); toast("Something went wrong", { error: true }); }
  }
}

// ---- Routing ------------------------------------------------------------------

function parseHash() {
  const [view, id] = location.hash.replace(/^#\/?/, "").split("/");
  return { view: ["today", "habits", "tasks", "money", "settings"].includes(view) ? view : "today", id };
}

function go(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

function route() {
  if (!localStorage.getItem(TOKEN_KEY)) return showLogin();
  const { view, id } = parseHash();
  const changedView = view !== state.view || $("app").hidden;
  state.view = view;
  if (view === "habits") state.selected = id === "new" ? "new" : id ? Number(id) : null;
  else document.body.classList.remove("sheet-open"); // Leaving a habit sheet by any route shows the tab bar again.
  $("login").hidden = true;
  $("app").hidden = false;
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.id !== `view-${view}`));
  document.querySelectorAll(".nav-item[data-view]").forEach((a) => {
    const on = a.dataset.view === view;
    a.classList.toggle("active", on);
    if (on) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current");
  });
  document.title = { today: "Today", habits: "Habits", tasks: "Tasks", money: "Money", settings: "Settings" }[view] + " · Life Manager";
  if (changedView) window.scrollTo(0, 0);
  setBackground();
  refresh();
}

// ---- Page photo (4.1c) ----------------------------------------------------------

const PHOTOS = ["morning", "afternoon", "evening", "night", "habits", "tasks", "money"];
const bg = { url: null, shown: null, layer: 0, preloaded: new Set() };

// Today follows the time of day; the other pages have their own photo.
function photoName(view) {
  if (view !== "today" && PHOTOS.includes(view)) return view; // Settings and Today follow the time of day.
  const h = new Date().getHours();
  if (h >= 4 && h < 12) return "morning";
  if (h < 17 && h >= 12) return "afternoon";
  if (h < 20 && h >= 17) return "evening";
  return "night";
}
const photoUrl = (name) => `/static/bg/${name}-${desktop.matches ? "desktop" : "phone"}.webp`;

function setBackground() {
  const url = photoUrl(photoName(state.view));
  if (url === bg.url) return; // Already showing or loading it.
  bg.url = url;
  const img = new Image();
  img.onload = () => {
    if (bg.url !== url) return; // The page changed again while loading.
    const layers = [$("bg-a"), $("bg-b")];
    const next = layers[bg.layer ^ 1];
    next.style.backgroundImage = `url("${url}")`;
    next.classList.add("show");
    layers[bg.layer].classList.remove("show");
    bg.layer ^= 1;
    bg.shown = url;
    $("bg").classList.add("has-photo");
    preloadPhotos();
  };
  // Keep whatever shows now (the plain background or the last photo), and forget
  // this one so the next page change or the minute timer tries it again.
  img.onerror = () => { if (bg.url === url) bg.url = bg.shown; };
  img.src = url;
}

// After the first photo, fetch the others for this screen size when the phone is idle.
function preloadPhotos() {
  const crop = desktop.matches ? "desktop" : "phone";
  if (bg.preloaded.has(crop)) return;
  bg.preloaded.add(crop);
  const later = window.requestIdleCallback || ((fn) => setTimeout(fn, 2500));
  later(() => PHOTOS.forEach((n) => { new Image().src = photoUrl(n); }));
}

function refresh() {
  return run(async () => {
    if (state.view === "today") await renderToday();
    else if (state.view === "habits") await renderHabits();
    else if (state.view === "money") await renderMoney();
    else if (state.view === "settings") await renderSettings();
    else await renderTasks();
    // Today and Tasks set the Tasks badge as they draw; elsewhere ask for it (4.4f).
    if (!["today", "tasks", "habits"].includes(state.view)) updateBadge((await api("GET", "/widget/today")).tasks_due);
  });
}

function showLogin(message) {
  $("app").hidden = true;
  $("login").hidden = false;
  document.body.classList.remove("sheet-open");
  $("login-error").hidden = !message;
  $("login-error").textContent = message || "";
  document.title = "Sign in · Life Manager";
  setBackground();
  setTimeout(() => $("token-input").focus(), 50);
}

// ---- Shared pieces ------------------------------------------------------------

// ---- Apple Reminders sync state, in Settings (D28) ---------------------------------

// A clock time, said against the calendar date (not the app's 4 AM day): "today at 9:15 AM".
function whenText(iso) {
  const day = iso.slice(0, 10);
  const time = fmtTime(iso.slice(11, 16));
  const now = new Date();
  const calToday = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  if (day === calToday) return `today at ${time}`;
  if (day === addDays(calToday, -1)) return `yesterday at ${time}`;
  return `${fmtShort(day)} at ${time}`;
}

function syncCounts(s) {
  const from = [s.added && `${s.added} new`, s.changed && `${s.changed} changed`, s.deleted && `${s.deleted} deleted`].filter(Boolean);
  const parts = [];
  if (from.length) parts.push(`From Reminders: ${from.join(", ")}.`);
  if (s.sent) parts.push(`To Reminders: ${s.sent} change${s.sent > 1 ? "s" : ""}.`);
  return parts.join(" ");
}

async function renderSyncState() {
  const [s, box] = await Promise.all([api("GET", "/reminders/status"), api("GET", "/reminders/outbox")]);
  const waiting = box.create.length + box.update.length + box.remove.length;
  const lines = [];
  if (!s.at) {
    lines.push("Not synced yet. Paste the new widget script into Scriptable, run it once in the app, and allow Reminders.");
  } else if (s.error) {
    lines.push(`The phone couldn't read Reminders ${whenText(s.at)}. Allow Scriptable in the iPhone's Settings app: Privacy & Security > Reminders.`);
    if (s.last_ok) lines.push(`Last synced ${whenText(s.last_ok)}.`);
  } else {
    lines.push(`Last synced ${whenText(s.at)}. ${syncCounts(s)}`.trim());
    if (s.held_back) lines.push(`${s.held_back} tasks were missing from Reminders, so none were deleted.`);
  }
  if (waiting) lines.push(`${waiting} change${waiting > 1 ? "s" : ""} waiting for the phone's next sync.`);
  $("s-sync").replaceChildren(...lines.map((l) => el("span", { class: "sync-line" }, l)));
  $("s-sync").classList.toggle("warn", !!s.error);
}

// ---- Future updates, in Settings (D29) ----------------------------------------------

function ideaItem(idea) {
  const toggle = el("button", {
    type: "button", class: `task-check${idea.done ? " on" : ""}`, "aria-pressed": String(idea.done),
    "aria-label": idea.done ? `Mark "${idea.text}" not done` : `Mark "${idea.text}" done`,
    onclick: () => run(async () => { await api("PATCH", `/ideas/${idea.id}`, { done: !idea.done }); await renderIdeas(); }),
  }, icon("check"));
  const text = el("span", { class: "idea-text" }, idea.text);
  const edit = el("button", {
    type: "button", class: "icon-btn idea-edit", "aria-label": `Edit "${idea.text}"`,
    onclick: () => {
      const input = el("input", { value: idea.text, maxlength: 500, "aria-label": "Idea", class: "idea-input" });
      const save = () => run(async () => {
        const v = input.value.trim();
        if (v && v !== idea.text) await api("PATCH", `/ideas/${idea.id}`, { text: v });
        await renderIdeas();
      });
      input.addEventListener("keydown", (e) => {
        if (e.key === "Enter") { e.preventDefault(); save(); }
        if (e.key === "Escape") run(renderIdeas);
      });
      input.addEventListener("blur", save);
      text.replaceWith(input);
      input.focus();
    },
  }, icon("edit"));
  const del = el("button", {
    type: "button", class: "icon-btn danger-text", "aria-label": `Delete "${idea.text}"`,
    onclick: () => run(async () => {
      await api("DELETE", `/ideas/${idea.id}`);
      toast("Idea deleted", {
        action: "Undo",
        onAction: () => run(async () => {
          const back = await api("POST", "/ideas", { text: idea.text });
          if (idea.done) await api("PATCH", `/ideas/${back.id}`, { done: true });
          await renderIdeas();
        }),
      });
      await renderIdeas();
    }),
  }, icon("trash"));
  return el("li", { class: `idea${idea.done ? " done" : ""}` }, toggle, text, edit, del);
}

async function renderIdeas() {
  const list = await api("GET", "/ideas");
  $("idea-list").replaceChildren(...list.map(ideaItem));
  $("idea-empty").hidden = list.length > 0;
}

// An empty page or panel (4.4e): a picture, one sentence and one button.
// action is a link ("#habits/new") or a function.
function emptyState(box, picture, sentence, label, action) {
  const button = typeof action === "string"
    ? el("a", { class: "btn primary small", href: action }, icon("plus"), label)
    : el("button", { type: "button", class: "btn primary small", onclick: action }, label);
  box.replaceChildren(el("img", { class: "empty-pic", src: `/static/pictures/${picture}.png`, alt: "", width: 64, height: 64 }),
    el("p", {}, sentence), button);
}

// "Add a task": the sheet on the phone, the form on the Tasks page on a desktop.
function addTask() {
  if (desktop.matches && state.view === "tasks") return $("task-title").focus();
  if (state.view === "today") return $("quick-task-title").focus();
  $("nav-add").click();
}

function updateBadge(dueCount) {
  const b = $("nav-badge");
  b.hidden = !dueCount;
  $("nav-badge-n").textContent = String(dueCount);
}

// ---- Today ------------------------------------------------------------------

async function logHabit(h, delta) {
  const method = delta > 0 ? "POST" : "DELETE";
  const undo = delta > 0 ? "DELETE" : "POST";
  const r = await api(method, `/log/${h.slug}`);
  let msg;
  if (h.kind === "check") msg = r.done ? `${h.name} done` : `${h.name} unmarked`;
  else msg = `${h.name}: ${r.count} of ${r.target}${r.done && delta > 0 && r.count === r.target ? " — goal reached" : ""}`;
  toast(msg, {
    action: "Undo",
    onAction: () => run(async () => { await api(undo, `/log/${h.slug}`); await refresh(); }),
  });
  return r;
}

// ---- Habit cards (4.4a) -----------------------------------------------------------
// Picture, name, streak and a big tick, over a Git-style grid of the habit's history:
// weeks in columns from Monday, as many whole weeks as fit the card (up to 26).

const GRID = { start: null, pitchRem: 0.8125, max: 26 }; // Cell + gap of 13px at the default text size.

function lookStyle(node, h) {
  node.style.setProperty("--hc", h.color || "#d4af37"); // CSSOM: allowed by the page's CSP.
  return node;
}

function streakText(h) {
  return h.streak ? `${h.streak} day streak` : "No streak yet";
}

function gridLabel(h, values) {
  const planned = values.filter((v) => v !== null);
  const done = planned.filter((v) => v >= 1).length;
  const weeks = Math.ceil(values.length / 7);
  return `${h.name}, last ${weeks} week${weeks === 1 ? "" : "s"}: done on ${done} of ${planned.length} planned days`;
}

// Draws the cells for as many whole weeks as fit; called again when the card's width changes.
function drawGrid(box) {
  const h = box._habit;
  const all = h.history || [];
  if (!all.length || !GRID.start) return box.replaceChildren();
  if (!box.clientWidth) return; // Not laid out yet (or in a hidden view): the observer calls again.
  const px = parseFloat(getComputedStyle(document.documentElement).fontSize) * GRID.pitchRem;
  const fit = Math.max(4, Math.min(GRID.max, Math.floor((box.clientWidth + 3) / px)));
  const totalWeeks = Math.ceil(all.length / 7);
  const weeks = Math.min(fit, totalWeeks);
  if (box._weeks === weeks && box.childElementCount) return;
  box._weeks = weeks;
  const values = all.slice((totalWeeks - weeks) * 7);
  const todayIndex = values.length - 1;
  box.style.setProperty("--weeks", String(weeks));
  box.setAttribute("aria-label", gridLabel(h, values));
  const cells = values.map((v, i) => el("span", {
    class: `gc ${v === null ? "u" : v >= 1 ? "d" : v > 0 ? "p" : "m"}${i === todayIndex ? ` t${box._pop ? " pop" : ""}` : ""}`,
  }));
  box.replaceChildren(...cells);
  box._pop = false;
}

const gridObserver = "ResizeObserver" in window
  ? new ResizeObserver((entries) => entries.forEach((e) => drawGrid(e.target))) : null;

function habitGrid(h) {
  // Named from the start: it is drawn (and its label narrowed to the weeks shown) only
  // once it has a width, and a screen reader must never meet an unnamed picture.
  const box = el("div", { class: "hc-grid", role: "img", "aria-label": gridLabel(h, h.history || []) });
  box._habit = h;
  box._pop = state.ticked === h.id; // Just ticked: today's square pops on the first drawing.
  if (gridObserver) gridObserver.observe(box);
  requestAnimationFrame(() => drawGrid(box)); // Once it is in the page and has a width.
  return box;
}

// ---- Tick animation and streak celebrations (4.4d) ----------------------------------

const MILESTONES = { 7: "A week in a row", 30: "30 days in a row", 100: "100 days in a row" };
const calm = window.matchMedia("(prefers-reduced-motion: reduce)");

async function tick(h, delta, rerender) {
  const before = h.streak;
  await logHabit(h, delta);
  state.ticked = delta > 0 ? h.id : null;
  await rerender();
  state.ticked = null;
  const after = state.streaks[h.id];
  if (delta > 0 && after !== before && MILESTONES[after]) celebrate(h, after);
}

function rememberStreaks(list) {
  for (const h of list) state.streaks[h.id] = h.streak;
}

// A message for the milestone, with a burst of confetti in the habit's colour and gold.
// With Reduce Motion the message shows without any movement.
function celebrate(h, days) {
  $("celebrate")?.remove();
  const close = () => box.remove();
  const box = lookStyle(el("div", { id: "celebrate", class: `celebrate${calm.matches ? " calm" : ""}`, role: "status", onclick: close },
    el("div", { class: "celebrate-card glass" },
      el("img", { src: `/static/pictures/${days >= 100 ? "trophy" : "party_popper"}.png`, alt: "", width: 64, height: 64 }),
      el("strong", {}, `${MILESTONES[days]}!`),
      el("span", {}, `${h.name}: ${days} days without a miss.`))), h);
  box.prepend(el("div", { class: "celebrate-dim", "aria-hidden": "true" }));
  if (!calm.matches) {
    for (let i = 0; i < 28; i++) {
      const bit = el("i", { class: "confetti", "aria-hidden": "true" });
      const angle = (i / 28) * 2 * Math.PI + Math.random() * 0.3;
      const dist = 120 + Math.random() * 140;
      bit.style.setProperty("--x", `${Math.cos(angle) * dist}px`);
      bit.style.setProperty("--y", `${Math.sin(angle) * dist - 40}px`);
      bit.style.setProperty("--r", `${Math.round(Math.random() * 540 - 270)}deg`);
      bit.style.setProperty("--d", `${Math.round(Math.random() * 120)}ms`);
      if (i % 2) bit.classList.add("gold");
      box.querySelector(".celebrate-card").before(bit); // Behind the card.
    }
  }
  document.body.append(box);
  setTimeout(close, 3200);
}

function habitControl(h, rerender) {
  if (h.kind === "count") {
    const pct = Math.min(1, h.count / h.target);
    const add = el("button", {
      type: "button", class: `count-add${h.done ? " done" : ""}${state.ticked === h.id ? " pop" : ""}`,
      "aria-label": `Add one to ${h.name}: ${h.count} of ${h.target} so far`,
      onclick: () => run(() => tick(h, +1, rerender)),
    },
      svg("svg", { viewBox: "0 0 46 46", "aria-hidden": "true" },
        svg("circle", { class: "track", cx: 23, cy: 23, r: 20 }),
        svg("circle", { class: "fill", cx: 23, cy: 23, r: 20, pathLength: 100, "stroke-dasharray": 100,
          "stroke-dashoffset": String(100 - pct * 100) })),
      el("b", { "aria-hidden": "true" }, "+1"));
    const sub = h.count > 0 ? el("button", {
      type: "button", class: "icon-btn count-sub", "aria-label": `Take one off ${h.name}`,
      onclick: () => run(() => tick(h, -1, rerender)),
    }, icon("minus")) : null;
    return el("div", { class: "hc-control" }, sub, add);
  }
  return el("button", {
    type: "button", class: `check${state.ticked === h.id ? " pop" : ""}`, "aria-pressed": String(h.done),
    "aria-label": h.done ? `${h.name}: done. Tap to undo.` : `Mark ${h.name} done`,
    onclick: () => run(() => tick(h, h.done ? -1 : +1, rerender)),
  }, icon("check"));
}

function habitCard(h, rerender = renderToday) {
  const meta = el("div", { class: "hc-meta" },
    el("span", { class: `hc-streak${h.streak ? "" : " zero"}` }, streakText(h)),
    el("span", {}, h.kind === "count" ? `${h.count} of ${h.target}` : scheduleLabel(h.days)),
    h.remind_at ? el("span", { class: "remind", "aria-label": `Reminder at ${h.remind_at}` }, icon("bell"), h.remind_at) : null);
  const head = el("div", { class: "hc-head" },
    el("span", { class: "hc-pic", "aria-hidden": "true" },
      el("img", { src: `/static/pictures/${h.picture || "fire"}.png`, alt: "", width: 34, height: 34 })),
    el("div", { class: "hc-body" }, el("a", { class: "hc-title", href: `#habits/${h.id}` }, h.name), meta),
    habitControl(h, rerender));
  return lookStyle(el("li", { class: `habit-card${h.done ? " done" : ""}` }, head, habitGrid(h)), h);
}

async function renderToday() {
  const data = await api("GET", "/today");
  state.today = data.day;
  GRID.start = data.history_start;
  rememberStreaks([...data.habits, ...data.not_scheduled]);
  const habits = data.habits;
  const done = habits.filter((h) => h.done).length;
  const t = data.tasks;
  const due = t.overdue.length + t.today.length;
  const allDone = habits.length > 0 && done === habits.length;

  // The banner (4.4b): date, greeting and one line on how the day is going.
  $("today-date").textContent = parseDay(data.day).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  $("greeting").textContent = allDone ? "All done today" : greeting();
  let sub;
  if (!habits.length) sub = "Nothing planned today. Enjoy the rest.";
  else if (allDone) sub = `All ${plural(habits.length, "habit")} done. Well done.`;
  else if (done === 0) sub = `${plural(habits.length, "habit")} planned today.`;
  else sub = `${done} of ${plural(habits.length, "habit")} done. Keep going.`;
  $("hero-sub").textContent = sub;
  // Desktop adds the tasks and the money ("3 tasks to do, ₹680 spent today").
  const more = [due ? `${plural(due, "task")} to do` : "", data.money.spent_today ? `${fmtMoney(data.money.spent_today, data.money.currency)} spent today` : ""];
  $("hero-more").textContent = more.filter(Boolean).map((x) => ` ${x[0].toUpperCase()}${x.slice(1)}.`).join("");
  $("hero").classList.toggle("all-done", allDone);

  $("habit-count").textContent = habits.length ? `${done} of ${habits.length}` : "";
  updateBadge(due);
  renderSpendCard(data.money);

  $("today-habits").replaceChildren(...habits.map((h) => habitCard(h)));
  $("today-empty").hidden = habits.length > 0;
  if (!habits.length) {
    if (data.not_scheduled.length) emptyState($("today-empty"), "crescent_moon", "Nothing planned today. Enjoy the rest.", "Add a habit", "#habits/new");
    else emptyState($("today-empty"), "fire", "Start with one small thing you want to do every day.", "Add a habit", "#habits/new");
  }
  $("rest-wrap").hidden = !data.not_scheduled.length;
  $("rest-label").textContent = `Not scheduled today (${data.not_scheduled.length})`;
  $("today-rest").replaceChildren(...data.not_scheduled.map((h) => habitCard(h)));

  renderTaskGroups($("today-tasks"), [
    { title: "Overdue", items: t.overdue, tone: "danger" },
    { title: "Today", items: t.today },
    { title: "Anytime", items: t.undated },
  ], renderToday);
  $("tasks-empty").hidden = t.overdue.length + t.today.length + t.undated.length > 0;
  emptyState($("tasks-empty"), "party_popper", "Nothing to do today. All clear.", "Add a task", addTask);
}

// ---- Tasks (shared rendering) -------------------------------------------------------

function renderTaskGroups(container, groups, rerender) {
  container.replaceChildren(
    ...groups.filter((g) => g.items.length).map((g) =>
      el("section", { class: "task-group" },
        el("h3", { class: `group-title ${g.tone || ""}` }, g.title, el("span", { class: "pill" }, String(g.items.length))),
        el("ul", { class: "tasks" }, ...g.items.map((x) => taskItem(x, rerender)))))
  );
}

// A picture for a task (4.4c), from words in its title where there is a clear match.
// The first rule that matches wins, so the specific ones come first. Words match whole,
// with an optional plural "s"; a "*" marks a stem ("grocer*" matches "groceries").
// Anything else gets the plain page.
const TASK_PICTURES = [
  ["wrapped_gift", "gift birthday present anniversary"],
  ["pill", "dentist doctor medicine pharmac* hospital clinic checkup check-up vaccin* pill tablet"],
  ["light_bulb", "bill electricity power wifi internet recharge utility utilities"],
  ["automobile", "car vehicle insurance petrol fuel bike scooter tyre tire licence license"],
  ["shopping_cart", "grocer* supermarket vegetable fruit milk egg"],
  ["shopping_bags", "shop shopping buy order amazon return"],
  ["oncoming_bus", "bus train ticket travel trip flight station airport visa passport"],
  ["open_book", "read book chapter novel library"],
  ["graduation_cap", "study exam course assignment homework class lecture revise revision"],
  ["pot_of_food", "cook dinner lunch breakfast recipe meal"],
  ["house", "clean laundry rent house home repair plumber electrician kitchen"],
  ["coin", "pay bank tax loan emi salary invest* deposit withdraw transfer"],
  ["briefcase", "meeting office client interview presentation email"],
  ["clapper_board", "movie film cinema"],
  ["party_popper", "party celebrat* wedding"],
  ["person_in_lotus_position", "yoga meditat* relax"],
].map(([picture, words]) => {
  const alts = words.split(" ").map((w) => (w.endsWith("*") ? `${w.slice(0, -1)}[a-z]*` : `${w}(?:e?s)?`));
  return [picture, new RegExp(`(?:^|[^a-z])(?:${alts.join("|")})(?![a-z])`, "i")];
});

function taskPicture(title) {
  const hit = TASK_PICTURES.find(([, re]) => re.test(title));
  return hit ? hit[0] : "bookmark_tabs";
}

function taskItem(t, rerender) {
  if (state.editingTask === t.id) return taskEditor(t, rerender);
  const due = dueInfo(t);
  const check = el("button", {
    type: "button", class: `task-check${t.done ? " on" : ""}`, "aria-pressed": String(t.done),
    "aria-label": t.done ? `Mark "${t.title}" not done` : `Complete "${t.title}"`,
    onclick: () => run(async () => {
      await api("PATCH", `/tasks/${t.id}`, { done: !t.done });
      if (!t.done) {
        toast("Task completed", {
          action: "Undo",
          onAction: () => run(async () => { await api("PATCH", `/tasks/${t.id}`, { done: false }); await rerender(); }),
        });
      }
      await rerender();
    }),
  }, icon("check"));
  const meta = due || t.notes
    ? el("span", { class: "task-meta" },
        due ? el("span", { class: `due ${due.tone}` }, icon("calendar"), due.text) : null,
        t.notes ? el("span", { class: "note-snip" }, t.notes) : null)
    : null;
  const body = el("button", {
    type: "button", class: "task-body", "aria-label": `Edit "${t.title}"${due ? `, ${due.text}` : ""}${t.done ? ", done" : ""}`,
    onclick: () => { state.editingTask = t.id; run(rerender); },
  }, el("span", { class: "task-title" }, t.title), meta);
  const pic = el("img", { class: "task-pic", src: `/static/pictures/${taskPicture(t.title)}.png`, alt: "", width: 28, height: 28 });
  return el("li", { class: `task${t.done ? " done" : ""}` }, check, pic, body);
}

function taskEditor(t, rerender) {
  const title = el("input", { value: t.title, maxlength: 200, required: true, "aria-label": "Title" });
  const due = el("input", { type: "date", value: t.due_day || "", "aria-label": "Due date" });
  const time = el("input", { type: "time", value: t.due_time || "", "aria-label": "Time (optional)" });
  const notes = el("textarea", { maxlength: 2000, rows: 2, placeholder: "Notes", "aria-label": "Notes" });
  notes.value = t.notes;
  const close = () => { state.editingTask = null; run(rerender); };
  const form = el("form", {
    class: "task-edit",
    onsubmit: (e) => {
      e.preventDefault();
      run(async () => {
        await api("PATCH", `/tasks/${t.id}`, { title: title.value.trim(), notes: notes.value.trim(),
          due_day: due.value || null, due_time: (due.value && time.value) || null });
        state.editingTask = null;
        await rerender();
      });
    },
    onkeydown: (e) => { if (e.key === "Escape") close(); },
  },
    title,
    el("div", { class: "task-edit-row" }, due, time,
      el("button", { type: "button", class: "btn ghost small", onclick: () => { due.value = ""; time.value = ""; } }, "No date")),
    notes,
    el("div", { class: "task-edit-row" },
      el("button", { type: "submit", class: "btn primary small" }, "Save"),
      el("button", { type: "button", class: "btn small", onclick: close }, "Cancel"),
      el("span", { class: "grow" }),
      el("button", {
        type: "button", class: "btn ghost small danger-text",
        onclick: () => run(async () => {
          if (!confirm(`Delete "${t.title}"?`)) return;
          await api("DELETE", `/tasks/${t.id}`);
          state.editingTask = null;
          toast("Task deleted");
          await rerender();
        }),
      }, icon("trash"), "Delete")));
  setTimeout(() => title.focus(), 0);
  return el("li", {}, form);
}

async function renderTasks() {
  if (!state.today) state.today = (await api("GET", "/widget/today")).day;
  const t = state.today;
  const [open, done] = await Promise.all([api("GET", "/tasks?status=open"), api("GET", "/tasks?status=done")]);
  $("count-open").textContent = open.length ? String(open.length) : "";
  const dueNow = open.filter((x) => x.due_day && x.due_day <= t).length;
  updateBadge(dueNow);
  $("tasks-sub").textContent = dueNow ? `${dueNow} to do today` : open.length ? "Nothing due today" : "";
  const empty = $("tasks-page-empty");
  if (state.taskFilter === "done") {
    renderTaskGroups($("task-groups"), [{ title: "Completed", items: done.slice(0, 100) }], renderTasks);
    empty.hidden = done.length > 0;
    emptyState(empty, "bookmark_tabs", "Tasks you complete show up here.", "Show open tasks",
      () => document.querySelector("input[name=tfilter][value=open]").click());
    return;
  }
  renderTaskGroups($("task-groups"), [
    { title: "Overdue", items: open.filter((x) => x.due_day && x.due_day < t), tone: "danger" },
    { title: "Today", items: open.filter((x) => x.due_day === t) },
    { title: "Upcoming", items: open.filter((x) => x.due_day && x.due_day > t) },
    { title: "Anytime", items: open.filter((x) => !x.due_day) },
  ], renderTasks);
  empty.hidden = open.length > 0;
  emptyState(empty, "party_popper", "No open tasks. You're all caught up.", "Add a task", addTask);
}

// ---- Habits page ------------------------------------------------------------

async function renderHabits() {
  const [all, today] = await Promise.all([api("GET", "/habits?include_archived=true"), api("GET", "/today")]);
  state.habits = all;
  state.today = today.day;
  GRID.start = today.history_start;
  rememberStreaks([...today.habits, ...today.not_scheduled]);
  updateBadge(today.tasks.overdue.length + today.tasks.today.length);
  // Every active habit as a card (4.4a), in the app's order, with today's state and history.
  const progress = [...today.habits, ...today.not_scheduled].sort((x, y) => x.sort - y.sort || x.id - y.id);
  const active = all.filter((h) => !h.archived);
  const archived = all.filter((h) => h.archived);
  const planned = today.habits.length;
  const doneToday = today.habits.filter((h) => h.done).length;
  $("habits-sub").textContent = planned ? `${doneToday} of ${planned} done today` : "Nothing planned today";
  $("habits-sub").hidden = !active.length;

  // On desktop, show the first habit instead of an empty panel.
  if (state.selected == null && desktop.matches && active.length) {
    state.selected = active[0].id;
    history.replaceState(null, "", `#habits/${active[0].id}`);
  }

  $("habit-list").replaceChildren(...progress.map((h) => {
    const card = habitCard(h, renderHabits);
    if (state.selected === h.id) { card.classList.add("selected"); card.querySelector(".hc-title").setAttribute("aria-current", "true"); }
    return card;
  }));
  $("habit-list").hidden = !active.length;
  $("habits-empty").hidden = active.length > 0;
  emptyState($("habits-empty"), "fire", "Start with one small thing you want to do every day.", "Add a habit", "#habits/new");
  // No blank panels: with no habits, the desktop detail panel only shows for a new one.
  $("habit-detail").hidden = !active.length && state.selected == null;
  $("archived-wrap").hidden = !archived.length;
  $("archived-label").textContent = `Archived (${archived.length})`;
  $("habit-archived").replaceChildren(...archived.map(habitRow));

  const open = state.selected != null;
  $("habit-detail").classList.toggle("open", open);
  document.body.classList.toggle("sheet-open", open && !desktop.matches);
  await renderDetail();
}

// Archived habits stay a plain list under the cards.
function habitRow(h) {
  const selected = state.selected === h.id;
  return el("li", { class: `row${selected ? " selected" : ""} archived` },
    el("a", { class: "row-main", href: `#habits/${h.id}`, "aria-current": selected ? "true" : false },
      el("span", { class: "row-icon", "aria-hidden": "true" }, h.name.charAt(0).toUpperCase()),
      el("span", { class: "row-text" },
        el("span", { class: "row-name" }, h.name),
        el("span", { class: "row-meta" }, "Archived")),
      el("span", { class: "row-chev mobile-only" }, icon("chev"))));
}

// Move a habit up or down (from its settings, 4.4a); the cards and the widget follow this order.
async function moveHabit(id, step) {
  const order = state.habits.filter((h) => !h.archived).map((h) => h.id);
  const i = order.indexOf(id), j = i + step;
  if (i < 0 || j < 0 || j >= order.length) return;
  [order[i], order[j]] = [order[j], order[i]];
  await Promise.all(order.map((hid, k) => api("PATCH", `/habits/${hid}`, { sort: k })));
  toast(step < 0 ? "Moved up" : "Moved down");
  await renderHabits();
}

function setOrderButtons(h) {
  const order = state.habits.filter((x) => !x.archived).map((x) => x.id);
  const i = order.indexOf(h.id);
  $("order-field").hidden = h.archived || order.length < 2;
  $("f-up").disabled = i <= 0;
  $("f-down").disabled = i < 0 || i === order.length - 1;
}

function setDays(days) {
  $("f-days").querySelectorAll("input").forEach((c) => (c.checked = days.includes(c.value)));
}

// Picture and colour for a habit (4.3a). The pictures are the same set as the money categories.
const HABIT_COLORS = [
  ["#d4af37", "Gold"], ["#ff7a45", "Orange"], ["#4da3ff", "Blue"], ["#a78bfa", "Violet"], ["#2dd4bf", "Teal"],
  ["#ff6b9a", "Pink"], ["#8b9cff", "Periwinkle"], ["#4cd07d", "Green"], ["#9ca3af", "Grey"],
];

function setLook(picture, color) {
  $("f-pics").replaceChildren(...PICTURES.map((p) => el("label", { class: "pic-pick" },
    el("input", { type: "radio", name: "f-pic", value: p, checked: p === picture, "aria-label": p.replace(/_/g, " ") }),
    el("img", { src: `/static/pictures/${p}.png`, alt: "", width: 36, height: 36, loading: "lazy" }))));
  $("f-colors").replaceChildren(...HABIT_COLORS.map(([hex, name]) => {
    const dot = el("span", { class: "swatch", "aria-hidden": "true" });
    dot.style.setProperty("--sw", hex);
    return el("label", { class: "swatch-pick" },
      el("input", { type: "radio", name: "f-color", value: hex, checked: hex === color, "aria-label": name }), dot);
  }));
  $("look-hint").hidden = !!picture;
  const chosen = $("f-pics").querySelector("input:checked");
  if (chosen) chosen.closest("label").scrollIntoView({ block: "nearest", inline: "center" });
}

function setReminder(time) {
  $("f-remind-on").checked = !!time;
  $("f-remind").disabled = !time;
  $("f-remind").value = time || "20:00";
}

function setKind(kind) {
  document.querySelectorAll("#habit-form input[name=kind]").forEach((r) => (r.checked = r.value === kind));
  $("target-field").hidden = kind !== "count";
}

async function renderDetail() {
  const sel = state.selected;
  $("detail-empty").hidden = sel != null;
  $("detail-body").hidden = sel == null;
  $("form-error").hidden = true;
  if (sel == null) return;

  if (sel === "new") {
    $("detail-eyebrow").textContent = "Create";
    $("detail-title").textContent = "New habit";
    $("detail-stats").hidden = true;
    $("heatmap-wrap").hidden = true;
    $("url-field").hidden = true;
    $("order-field").hidden = true;
    $("f-archive").hidden = true;
    $("form-title").hidden = true;
    $("f-save").textContent = "Create habit";
    $("habit-form").reset();
    setKind("check");
    $("f-target").value = 8;
    setDays(DAYS);
    setReminder(null);
    setLook(null, null);
    focusTitle();
    setTimeout(() => $("f-name").focus(), 50);
    return;
  }

  const h = state.habits.find((x) => x.id === sel);
  if (!h) return go("#habits");
  $("detail-eyebrow").textContent = h.archived ? "Archived habit" : scheduleLabel(h.days);
  $("detail-title").textContent = h.name;
  $("detail-stats").hidden = false;
  $("heatmap-wrap").hidden = false;
  $("url-field").hidden = false;
  $("form-title").hidden = false;
  $("f-archive").hidden = false;
  $("f-archive").lastChild.textContent = h.archived ? "Restore" : "Archive";
  $("f-save").textContent = "Save changes";
  $("f-name").value = h.name;
  setKind(h.kind);
  $("f-target").value = h.target;
  setDays(h.days);
  setReminder(h.remind_at);
  setLook(h.picture, h.color);
  $("f-url").textContent = `${location.origin}/api/v1/log/${h.slug}`;
  setOrderButtons(h);
  focusTitle();
  await renderHistory(h);
}

function focusTitle() {
  if (!desktop.matches) setTimeout(() => $("detail-title").focus(), 320);
}

async function renderHistory(h) {
  // 11 full weeks plus the current week up to today, so columns line up Mon..Sun.
  const days = 77 + weekdayIndex(state.today) + 1;
  const data = await api("GET", `/habits/${h.id}/history?days=${days}`);
  if (state.selected !== h.id) return; // The user moved on while loading.
  const created = data.habit.created_at.slice(0, 10);

  const last28 = data.days.slice(-28).filter((d) => d.scheduled && d.day >= created && (d.day < state.today || d.done));  // An unfinished today doesn't count yet.
  const rate = last28.length ? Math.round((100 * last28.filter((d) => d.done).length) / last28.length) : 0;
  $("detail-stats").replaceChildren(
    el("div", { class: `stat${data.streak ? " hot" : ""}` }, el("strong", {}, String(data.streak)), el("span", {}, "Current streak")),
    el("div", { class: "stat" }, el("strong", {}, String(data.best_streak)), el("span", {}, "Best streak")),
    el("div", { class: "stat" }, el("strong", {}, last28.length ? `${rate}%` : "–"), el("span", {}, "Last 4 weeks")));

  $("heatmap").replaceChildren(...data.days.map((d) => {
    const cls = ["cell", d.done ? "l2" : d.count > 0 ? "l1" : "", d.scheduled ? "" : "off",
      d.day < created && !d.count ? "pre" : "", d.day === state.today ? "today" : ""].filter(Boolean).join(" ");
    const label = `${fmtLong(d.day)}: ${d.done ? "done" : d.count ? `${d.count} of ${data.habit.target}` : d.scheduled ? "not done" : "rest day"}`;
    return el("button", {
      type: "button", class: cls, title: label, "aria-label": label,
      onclick: () => run(async () => {
        await api("PUT", `/habits/${h.id}/log/${d.day}`, { count: d.done ? 0 : data.habit.target });
        await renderHistory(h);
      }),
    });
  }));
}

// ---- Wiring -------------------------------------------------------------------

function wire() {
  $("login-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const token = $("token-input").value.trim();
    if (!token) return;
    localStorage.setItem(TOKEN_KEY, token);
    try {
      await api("GET", "/widget/today");
      $("token-input").value = "";
      if (!location.hash) history.replaceState(null, "", "#today");
      route();
    } catch (err) {
      localStorage.removeItem(TOKEN_KEY);
      showLogin(err instanceof AuthError ? "That token wasn't accepted. Check it and try again." : "Couldn't reach the server.");
    }
  });

  const logout = () => {
    if (!confirm("Sign out on this device? You'll need the token to sign in again.")) return;
    localStorage.removeItem(TOKEN_KEY);
    showLogin();
  };
  $("logout").addEventListener("click", logout);

  $("quick-task").addEventListener("submit", (e) => {
    e.preventDefault();
    const title = $("quick-task-title").value.trim();
    if (!title) return;
    run(async () => {
      await api("POST", "/tasks", { title, due_day: state.today });
      $("quick-task-title").value = "";
      toast("Task added for today");
      await renderToday();
    });
  });

  // Habit form: day chips, presets, type switch.
  $("f-days").replaceChildren(...DAYS.map((d) =>
    el("label", {}, el("input", { type: "checkbox", value: d, "aria-label": DAY_SHORT[d] }), el("span", {}, DAY_SHORT[d].slice(0, 2)))));
  document.querySelectorAll("[data-preset]").forEach((b) => b.addEventListener("click", () => {
    setDays({ all: DAYS, weekdays: DAYS.slice(0, 5), weekends: DAYS.slice(5) }[b.dataset.preset]);
  }));
  document.querySelectorAll("#habit-form input[name=kind]").forEach((r) =>
    r.addEventListener("change", () => setKind(r.value)));
  // Wired once here (4.4f: it used to be added again every time a habit was opened).
  $("f-remind-on").addEventListener("change", () => {
    $("f-remind").disabled = !$("f-remind-on").checked;
    if ($("f-remind-on").checked) $("f-remind").focus();
  });

  $("habit-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const days = [...$("f-days").querySelectorAll("input:checked")].map((c) => c.value);
    const err = $("form-error");
    if (!days.length) { err.textContent = "Pick at least one day."; err.hidden = false; return; }
    const kind = document.querySelector("#habit-form input[name=kind]:checked").value;
    const remindOn = $("f-remind-on").checked;
    if (remindOn && !/^\d\d:\d\d$/.test($("f-remind").value)) {
      err.textContent = "Pick a reminder time."; err.hidden = false; return;
    }
    const body = { name: $("f-name").value.trim(), kind, days, target: kind === "count" ? Number($("f-target").value) : 1,
      remind_at: remindOn ? $("f-remind").value : null };
    // Picture and colour: left out for a new habit until picked, so the server guesses from the name.
    const pick = (name) => (document.querySelector(`#habit-form input[name=${name}]:checked`) || {}).value;
    if (pick("f-pic")) body.picture = pick("f-pic");
    if (pick("f-color")) body.color = pick("f-color");
    run(async () => {
      if (state.selected === "new") {
        const created = await api("POST", "/habits", body);
        toast(`${created.name} added`);
        go(`#habits/${created.id}`);
      } else {
        await api("PATCH", `/habits/${state.selected}`, body);
        toast("Saved");
        await renderHabits();
      }
    });
  });

  $("f-archive").addEventListener("click", () => {
    const h = state.habits.find((x) => x.id === state.selected);
    if (!h) return;
    run(async () => {
      await api("PATCH", `/habits/${h.id}`, { archived: !h.archived });
      toast(h.archived ? `${h.name} restored` : `${h.name} archived`, h.archived ? {} : {
        action: "Undo",
        onAction: () => run(async () => { await api("PATCH", `/habits/${h.id}`, { archived: false }); await renderHabits(); }),
      });
      if (h.archived) await renderHabits();
      else go("#habits");
    });
  });

  $("f-up").addEventListener("click", () => run(() => moveHabit(state.selected, -1)));
  $("f-down").addEventListener("click", () => run(() => moveHabit(state.selected, +1)));

  $("copy-url").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText($("f-url").textContent);
      toast("URL copied");
    } catch {
      toast("Couldn't copy. Select the text instead.", { error: true });
    }
  });

  // Tasks page.
  document.querySelectorAll("input[name=tfilter]").forEach((r) => r.addEventListener("change", () => {
    state.taskFilter = r.value;
    state.editingTask = null;
    run(renderTasks);
  }));
  document.querySelectorAll("[data-due]").forEach((b) => b.addEventListener("click", () => {
    if (!state.today) return;
    $("task-due").value = b.dataset.due === "today" ? state.today : addDays(state.today, 1);
  }));
  $("idea-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const text = $("idea-text").value.trim();
    if (!text) return;
    run(async () => {
      await api("POST", "/ideas", { text });
      $("idea-text").value = "";
      await renderIdeas();
      $("idea-text").focus();
    });
  });
  $("task-form").addEventListener("submit", (e) => {
    e.preventDefault();
    run(async () => {
      await api("POST", "/tasks", {
        title: $("task-title").value.trim(),
        notes: $("task-notes").value.trim(),
        due_day: $("task-due").value || null,
        due_time: ($("task-due").value && $("task-time").value) || null,
      });
      $("task-form").reset();
      toast("Task added");
      if (state.taskFilter !== "open") document.querySelector("input[name=tfilter][value=open]").click();
      else await renderTasks();
      $("task-title").focus();
    });
  });

  // Add sheet (gold + button on the phone, "New" in the desktop sidebar).
  const sheet = $("add-sheet");
  const openSheet = () => {
    $("add-form").reset();
    $("add-date-row").hidden = true;
    $("add-time-row").hidden = false;
    $("add-error").hidden = true;
    sheet.showModal();
    setTimeout(() => $("add-title").focus(), 60);
  };
  // On the Money page the + adds an entry straight away; elsewhere it offers task, habit or expense.
  const plus = () => (state.view === "money" ? openEntry(null, () => renderMoney()) : openSheet());
  $("nav-add").addEventListener("click", plus);
  $("nav-new").addEventListener("click", plus);
  $("add-close").addEventListener("click", () => sheet.close());
  sheet.addEventListener("click", (e) => { if (e.target === sheet) sheet.close(); }); // Tap outside.
  $("add-habit").addEventListener("click", () => sheet.close());
  // "Date" in the sheet shows a date picker (4.4f: the phone had no way to pick a date or add notes).
  document.querySelectorAll("input[name=add-when]").forEach((r) => r.addEventListener("change", () => {
    if (!r.checked) return;
    const picking = r.value === "date";
    $("add-date-row").hidden = !picking;
    $("add-time-row").hidden = r.value === "none"; // A time needs a day.
    if (picking) {
      if (!$("add-date").value && state.today) $("add-date").value = addDays(state.today, 2);
      $("add-date").focus();
    }
  }));
  $("add-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const title = $("add-title").value.trim();
    if (!title) return;
    const when = document.querySelector("input[name=add-when]:checked").value;
    if (when === "date" && !$("add-date").value) {
      $("add-error").textContent = "Pick a date, or choose Anytime.";
      $("add-error").hidden = false;
      return;
    }
    run(async () => {
      if (!state.today) state.today = (await api("GET", "/today")).day;
      const due_day = { today: state.today, tomorrow: addDays(state.today, 1), date: $("add-date").value }[when] || null;
      await api("POST", "/tasks", { title, due_day, due_time: (due_day && $("add-time").value) || null,
        notes: $("add-notes").value.trim() });
      sheet.close();
      toast(when === "today" ? "Task added for today" : when === "tomorrow" ? "Task added for tomorrow"
        : when === "date" ? `Task added for ${fmtShort(due_day)}` : "Task added");
      await refresh();
    });
  });

  wireMoney();

  // Escape closes the habit sheet on mobile.
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && state.view === "habits" && state.selected != null && !desktop.matches) go("#habits");
  });

  window.addEventListener("hashchange", route);
  desktop.addEventListener("change", () => { setBackground(); if (!$("app").hidden) refresh(); });
  document.addEventListener("visibilitychange", () => { if (!document.hidden && !$("app").hidden) refresh(); });
  setInterval(() => {
    const busy = state.editingTask != null || document.activeElement?.matches("input, textarea");
    if (!document.hidden) setBackground(); // Today's photo follows the time of day.
    if (!document.hidden && !$("app").hidden && !busy) refresh();
  }, 60000);
}

wire();
route();
