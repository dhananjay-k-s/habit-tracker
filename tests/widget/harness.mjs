// Runs iphone/today-widget.js in Node with fake Scriptable objects.
// Usage: node harness.mjs <script> <scenario.json>  -> prints a JSON result.
//
// The fakes record what the script builds: a tree of stacks, texts and images (with
// their links and sizes), every cell a DrawContext fills (for the grids), the
// requests made, and the notifications scheduled.
import { readFileSync } from "node:fs";

const src = readFileSync(process.argv[2], "utf8");
const sc = JSON.parse(readFileSync(process.argv[3], "utf8"));

const PICS = "/docs/life-manager-pictures";
const files = new Map(sc.cache ? [["/docs/life-manager-today.json", JSON.stringify(sc.cache)]] : []);
for (const name of sc.cachedPictures || []) files.set(`${PICS}/${name}.png`, { picture: name });
for (const [k, v] of Object.entries(sc.files || {})) files.set(k, v);  // Other saved files (sync links, last sync).
const texts = []; const requests = []; const grids = []; let refresh = null; let alert = null;
const pending = (sc.pending || []).map((n) => ({ ...n }));
const removed = [];

class Size { constructor(w, h) { this.w = w; this.h = h; } }
class Rect { constructor(x, y, w, h) { Object.assign(this, { x, y, w, h }); } }
class Color {
  constructor(hex, alpha = 1) { this.hex = hex.toLowerCase(); this.alpha = alpha; }
  static dynamic(light, dark) { return dark; }
}
class Path { addRoundedRect(rect) { this.rect = rect; } }
class DrawContext {
  constructor() { this.fills = []; this.strokes = []; this.path = null; this.color = null; }
  addPath(p) { this.path = p; }
  setFillColor(c) { this.color = c; }
  setStrokeColor(c) { this.stroke = c; }
  setLineWidth() {}
  fillPath() { const r = this.path.rect; this.fills.push({ hex: this.color.hex, alpha: +this.color.alpha.toFixed(3), x: r.x, y: r.y }); }
  strokePath() { const r = this.path.rect; this.strokes.push({ x: r.x, y: r.y }); }
  getImage() {
    const g = { grid: grids.length, w: this.size.w, h: this.size.h, fills: this.fills, strokes: this.strokes };
    grids.push(g);
    return { grid: g.grid };
  }
}

class Node {
  constructor(type, extra = {}) { Object.assign(this, { type, children: [] }, extra); }
  addStack() { const n = new Node("stack"); this.children.push(n); return n; }
  addText(t) { const n = new Node("text", { text: t }); texts.push(t); this.children.push(n); return n; }
  addImage(img) { const n = new Node("image", { image: img }); this.children.push(n); return n; }
  addSpacer(len) { this.children.push({ type: "spacer", len: len ?? null }); }
  layoutHorizontally() { this.dir = "h"; } layoutVertically() { this.dir = "v"; }
  centerAlignContent() {} topAlignContent() {} setPadding(t, l, b, r) { this.padding = [t, r, b, l]; }
  rightAlignText() {}
}
class ListWidget extends Node {
  constructor() { super("widget"); }
  set refreshAfterDate(d) { refresh = d; } get refreshAfterDate() { return refresh; }
  async presentMedium() {} async presentLarge() {} async presentSmall() {}
}
let root = null;
const RealListWidget = ListWidget;
class TrackedListWidget extends RealListWidget { constructor() { super(); root = this; } }

// Every API call, with its method and body (requests keeps the plain URLs, as before).
const calls = [];
class Request {
  constructor(u) { this.url = u; this.method = "GET"; requests.push(u); }
  async loadJSON() {
    const path = this.url.split("/api/v1")[1] ?? this.url;
    calls.push({ method: this.method, path, body: this.body ? JSON.parse(this.body) : null });
    const canned = (sc.replies || {})[`${this.method} ${path}`];
    if (this.method === "GET" && path.startsWith("/reminders") && !canned) throw new Error("timeout");
    if (this.method === "GET" && !canned) {
      if (sc.throws) throw new Error("timeout");
      this.response = { statusCode: sc.status ?? 200 };
      return sc.body;
    }
    // Ticks and task changes: scenario.replies["POST /log/workout"] = { status, body } or { throws }.
    const r = (sc.replies || {})[`${this.method} ${path}`];
    if (!r || r.throws) throw new Error("timeout");
    this.response = { statusCode: r.status ?? 200 };
    return r.body;
  }
  async loadImage() {
    if (sc.throws || sc.picturesFail) throw new Error("offline");
    return { picture: this.url.split("/").pop().replace(".png", "") };
  }
}
class Notification {
  static async allPending() { return pending.map((n) => ({ ...n })); }
  static async removePending(ids) {
    if (sc.notificationsFail) throw new Error("not allowed");
    for (const id of ids) { const i = pending.findIndex((n) => n.identifier === id); if (i >= 0) pending.splice(i, 1); removed.push(id); }
  }
  setTriggerDate(d) { this.trigger = d; }
  async schedule() {
    if (sc.notificationsFail) throw new Error("not allowed");
    pending.push({ identifier: this.identifier, threadIdentifier: this.threadIdentifier, title: this.title,
      body: this.body, openURL: this.openURL, trigger: this.trigger.toISOString() });
  }
}
// Apple Reminders (D28): scenario.reminders is the phone's list; dates are local
// "YYYY-MM-DDTHH:MM:SS" strings. scenario.remindersFail makes reading them throw.
let made = 0;
class Reminder {
  constructor(loaded) { if (!loaded) Object.assign(this, { identifier: "", title: "", notes: null, dueDate: null,
    dueDateIncludesTime: false, isCompleted: false, completionDate: null, calendar: null }); }
  static async allIncomplete() {
    if (sc.remindersFail) throw new Error("Access denied");
    return store.filter((r) => !r.isCompleted);
  }
  static async completedBetween(a, b) {
    if (sc.completedFail) throw new Error("Access denied");
    return store.filter((r) => r.isCompleted && r.completionDate && r.completionDate >= a && r.completionDate <= b);
  }
  save() {
    if (this.isCompleted && !this.completionDate) this.completionDate = new Date();
    if (!this.isCompleted) this.completionDate = null;
    if (!this.identifier) { this.identifier = `new-${++made}`; store.push(this); }
  }
  remove() { const i = store.indexOf(this); if (i >= 0) store.splice(i, 1); }
}
const store = (sc.reminders || []).map((r) => Object.assign(new Reminder(true), r, {
  dueDate: r.dueDate ? new Date(r.dueDate) : null, completionDate: r.completionDate ? new Date(r.completionDate) : null,
  calendar: { title: r.list || "Reminders" } }));
const Calendar = { async defaultForReminders() { return { title: "Reminders" }; } };
let shortcutOutput = null;
const localStr = (d) => (d ? new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19) : null);

// The Keychain: connected by default (scenario.keychain replaces it, {} = not set up yet).
const SERVER = "https://laptop.local:8443";
const keys = new Map(Object.entries(sc.keychain ?? { "life-manager-server": SERVER, "life-manager-token": "test-token" }));
const Keychain = { contains: (k) => keys.has(k), get: (k) => keys.get(k), set: (k, v) => keys.set(k, v), remove: (k) => keys.delete(k) };
// Text typed into alert fields: scenario.typed, one list of values per alert with fields.
const typed = [...(sc.typed || [])];

// Alerts are recorded; scenario.choices gives the button tapped for each (default the first).
const alerts = [];
const choices = [...(sc.choices || [])];
class Alert {
  constructor() { this.actions = []; this.cancel = null; this.fields = []; }
  addTextField(placeholder, value) { this.fields.push({ placeholder, value: value ?? "", secure: false }); }
  addSecureTextField(placeholder, value) { this.fields.push({ placeholder, value: value ?? "", secure: true }); }
  textFieldValue(i) { return this.values ? this.values[i] : this.fields[i].value; }
  addAction(t) { this.actions.push(t); }
  addCancelAction(t) { this.cancel = t; }
  async pick(kind) {
    alert = this.message;
    alerts.push({ kind, title: this.title, message: this.message, actions: [...this.actions], cancel: this.cancel,
      fields: this.fields.map((f) => ({ ...f })) });
    if (this.fields.length && typed.length) this.values = typed.shift();
    return choices.length ? choices.shift() : 0;
  }
  present() { return this.pick("alert"); }
  presentAlert() { return this.pick("alert"); }
  presentSheet() { return this.pick("sheet"); }
}

const font = (name) => (size) => ({ font: name, size });
const env = {
  ListWidget: TrackedListWidget, Request, Notification, Alert, Reminder, Calendar, Keychain, Color, Size, Rect, Path, DrawContext,
  Font: new Proxy({}, { get: (_, name) => font(name) }),
  FileManager: { local: () => ({ documentsDirectory: () => "/docs", joinPath: (a, b) => `${a}/${b}`,
    fileExists: (p) => files.has(p) || [...files.keys()].some((k) => k.startsWith(p + "/")),
    readString: (p) => files.get(p), writeString: (p, v) => files.set(p, v),
    readImage: (p) => files.get(p), writeImage: (p, v) => files.set(p, v), createDirectory() {} }) },
  config: { runsInWidget: sc.inWidget ?? true, runsInApp: sc.inApp ?? !(sc.inWidget ?? true), widgetFamily: sc.family ?? "medium" },
  args: { queryParameters: sc.query ?? {} },
  Script: { setWidget() {}, complete() {}, name: () => "Life Manager", setShortcutOutput(v) { shortcutOutput = v; } },
};
const fn = new Function(...Object.keys(env), `return (async () => { ${src} })();`);
await fn(...Object.values(env));

const plain = (n) => (n && typeof n === "object" ? JSON.parse(JSON.stringify(n, (k, v) =>
  (v instanceof Color ? { hex: v.hex, alpha: v.alpha } : v))) : n);
console.log(JSON.stringify({
  url: requests[0] ?? null, requests, texts, tree: plain(root), grids,
  savedPictures: [...files.keys()].filter((k) => k.startsWith(PICS)).map((k) => k.slice(PICS.length + 1, -4)),
  refreshMinutes: refresh ? Math.round((refresh - Date.now()) / 60000) : null, pending, removed, alert,
  calls, alerts, shortcutOutput, keychain: Object.fromEntries(keys),
  reminders: store.map((r) => ({ identifier: r.identifier, title: r.title, notes: r.notes, dueDate: localStr(r.dueDate),
    dueDateIncludesTime: r.dueDateIncludesTime, isCompleted: r.isCompleted, list: r.calendar && r.calendar.title })),
  files: Object.fromEntries([...files].filter(([k]) => k.endsWith("links.json") || k.endsWith("sync.json"))),
}));
