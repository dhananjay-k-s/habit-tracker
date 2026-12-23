// Money screens (plan 4.1 i–m): the Money page, the add/edit entry sheet,
// Settings, and the spending card on Today. Loaded before app.js and uses its
// helpers ($, el, icon, api, run, toast, state), which exist by the time any
// of these functions runs. Amounts arrive from the server as whole paise.
"use strict";

const PICTURES = [
  "automobile", "bento_box", "bookmark_tabs", "briefcase", "clapper_board", "coin", "credit_card",
  "crescent_moon", "droplet", "fire", "flexed_biceps", "graduation_cap", "house", "light_bulb",
  "mobile_phone_off", "oncoming_bus", "open_book", "party_popper", "person_in_lotus_position", "pill",
  "pot_of_food", "shopping_bags", "shopping_cart", "sunrise_over_mountains", "trophy", "wrapped_gift",
];
const CURRENCIES = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "AUD", "CAD", "JPY", "CHF", "SAR", "QAR"];

const money = {
  currency: "INR",
  categories: [],     // all, including hidden (for names of old entries)
  methods: [],
  period: "month",    // day, week or month on the Money page (4.2b)
  anchor: null,       // a day inside the period shown
  budgets: [],
  q: "", category: "", method: "",
  entries: [], next: null,
  editing: null,      // entry being edited, or null for a new one
};

// ---- Formatting -----------------------------------------------------------------

function fmtMoney(paise, currency = money.currency) {
  const whole = paise % 100 === 0;
  try {
    return new Intl.NumberFormat("en-IN", {
      style: "currency", currency, minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2,
    }).format(paise / 100);
  } catch {
    return `${currency} ${(paise / 100).toFixed(whole ? 0 : 2)}`;
  }
}

function currencySymbol(currency = money.currency) {
  try {
    const part = new Intl.NumberFormat("en-IN", { style: "currency", currency })
      .formatToParts(0).find((p) => p.type === "currency");
    return part ? part.value : currency;
  } catch {
    return currency;
  }
}

const monthOf = (iso) => iso.slice(0, 7);
function monthLabel(ym) {
  const [y, m] = ym.split("-").map(Number);
  return new Date(y, m - 1, 1).toLocaleDateString("en-GB", { month: "long", year: "numeric" });
}
function shiftMonth(ym, n) {
  const [y, m] = ym.split("-").map(Number);
  const d = new Date(y, m - 1 + n, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}
function monthEnd(ym) {
  const [y, m] = ym.split("-").map(Number);
  return `${ym}-${String(new Date(y, m, 0).getDate()).padStart(2, "0")}`;
}
function dayHeading(iso) {
  if (iso === state.today) return "Today";
  if (state.today && iso === addDays(state.today, -1)) return "Yesterday";
  return parseDay(iso).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "long" });
}

const pic = (name, size = 40) =>
  el("img", { class: "pic", src: `/static/pictures/${PICTURES.includes(name) ? name : "coin"}.png`, alt: "",
    width: size, height: size, loading: "lazy" });

// ---- Shared data ------------------------------------------------------------------

async function loadMoneyBasics() {
  const [cats, methods, settings] = await Promise.all([
    api("GET", "/money/categories?include_archived=true"),
    api("GET", "/money/methods?include_archived=true"),
    api("GET", "/settings"),
  ]);
  money.categories = cats;
  money.methods = methods;
  money.currency = settings.currency || "INR";
}
const activeCats = (kind) => money.categories.filter((c) => c.kind === kind && !c.archived);
const activeMethods = () => money.methods.filter((m) => !m.archived);

function entryTitle(e) {
  if (e.description) return e.description;
  if (e.kind === "transfer") return "Transfer";
  return e.category ? e.category.name : "Entry";
}
function entryMeta(e) {
  if (e.kind === "transfer") return `${e.method || "?"} → ${e.to_method || "?"}`;
  const parts = [e.category ? e.category.name : ""];
  if (e.kind === "refund") parts.push("Refund");
  if (e.method) parts.push(e.method);
  return parts.filter(Boolean).join(" · ");
}
function signedAmount(e) {
  if (e.kind === "expense") return { text: `−${fmtMoney(e.amount)}`, tone: "out" };
  if (e.kind === "transfer") return { text: fmtMoney(e.amount), tone: "move" };
  return { text: `+${fmtMoney(e.amount)}`, tone: "in" };
}

function entryRow(e, onChange) {
  const amt = signedAmount(e);
  const label = `${entryTitle(e)}, ${entryMeta(e)}, ${amt.text.replace("−", "minus ")}. Edit`;
  return el("li", { class: "entry" },
    el("button", { type: "button", class: "entry-main", "aria-label": label,
      onclick: () => openEntry(e, onChange) },
    pic(e.kind === "transfer" ? "credit_card" : e.category && e.category.picture, 40),
    el("span", { class: "entry-text" },
      el("span", { class: "entry-title" }, entryTitle(e)),
      el("span", { class: "entry-meta" }, entryMeta(e))),
    el("span", { class: `entry-amt ${amt.tone}` }, amt.text)));
}

// ---- Today: spending card (4.1m) ---------------------------------------------------

function renderSpendCard(m) {
  money.currency = m.currency;
  $("spent-today").textContent = fmtMoney(m.spent_today);
  const monthName = monthLabel(m.month).split(" ")[0];
  const b = m.budget;
  $("spent-month").textContent = b
    ? `${monthName}: ${fmtMoney(m.spent_month)} of ${fmtMoney(b.limit)}`
    : `${monthName}: ${fmtMoney(m.spent_month)} spent`;
  $("spend-budget").hidden = !b;
  $("spend-budget-word").hidden = !b || b.state === "ok";
  if (b) {
    $("spend-budget").className = `budget-bar bar-track budget-track ${b.state}`;
    $("spend-budget-fill").className = "bar-fill";
    $("spend-budget-fill").style.width = `${Math.min(100, (m.spent_month * 100) / b.limit)}%`;
    $("spend-budget-word").replaceChildren(icon("alert"), b.state === "over"
      ? `Over the month's budgets by ${fmtMoney(m.spent_month - b.limit)}`
      : `Near the month's budgets · ${fmtMoney(b.limit - m.spent_month)} left`);
    $("spend-budget-word").className = `budget-word ${b.state}`;
  }
  $("budget-alerts").replaceChildren(...(m.budget_alerts || []).map((a) => el("li", { class: `budget ${a.state}` },
    pic(a.category.picture, 28),
    el("div", { class: "budget-text" },
      el("div", { class: "budget-top" }, el("span", { class: "budget-name" }, a.category.name),
        el("span", { class: "budget-amt" }, `${fmtMoney(a.spent)} of ${fmtMoney(a.limit)}`)),
      budgetBar(a.spent, a.limit, a.state),
      el("span", { class: "budget-word" }, icon("alert"), budgetWords(a))))));
  $("today-entries").replaceChildren(...m.today_entries.slice(0, 5).map((e) => entryRow(e, () => refresh())));
  $("today-entries").hidden = !m.today_entries.length;
}

// ---- Money page (4.1j) ---------------------------------------------------------------

function fillFilterSelects() {
  const cur = { cat: money.category, method: money.method };
  $("m-cat").replaceChildren(el("option", { value: "" }, "All categories"),
    ...["expense", "income"].flatMap((kind) => money.categories.filter((c) => c.kind === kind).map((c) =>
      el("option", { value: String(c.id) }, `${c.name}${kind === "income" ? " (income)" : ""}${c.archived ? " (hidden)" : ""}`))));
  $("m-method").replaceChildren(el("option", { value: "" }, "All accounts"),
    ...money.methods.map((m) => el("option", { value: String(m.id) }, m.name + (m.archived ? " (hidden)" : ""))));
  $("m-cat").value = cur.cat;
  $("m-method").value = cur.method;
}

// ---- Periods (4.2b): day, week (Monday start) or month, around money.anchor ------------

function periodRange(period, iso) {
  if (period === "day") return [iso, iso];
  if (period === "week") {
    const start = addDays(iso, -((parseDay(iso).getDay() + 6) % 7));
    return [start, addDays(start, 6)];
  }
  return [`${monthOf(iso)}-01`, monthEnd(monthOf(iso))];
}

function shiftPeriod(n) {
  if (money.period === "day") money.anchor = addDays(money.anchor, n);
  else if (money.period === "week") money.anchor = addDays(money.anchor, 7 * n);
  else money.anchor = `${shiftMonth(monthOf(money.anchor), n)}-01`;
  if (money.anchor > state.today) money.anchor = state.today;
}

function periodLabel() {
  const [start, end] = periodRange(money.period, money.anchor);
  if (money.period === "month") return monthLabel(monthOf(start));
  if (money.period === "day") {
    const d = parseDay(start).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
    return start === state.today ? `Today, ${d}` : d;
  }
  const f = (iso, opts) => parseDay(iso).toLocaleDateString("en-GB", opts);
  return monthOf(start) === monthOf(end)
    ? `${f(start, { day: "numeric" })} – ${f(end, { day: "numeric", month: "short" })}`
    : `${f(start, { day: "numeric", month: "short" })} – ${f(end, { day: "numeric", month: "short" })}`;
}

function periodEyebrow() {
  const current = periodRange(money.period, state.today)[0] === periodRange(money.period, money.anchor)[0];
  const word = { day: "day", week: "week", month: "month" }[money.period];
  if (current) return money.period === "day" ? "Today" : `This ${word}`;
  return `Past ${word}`;
}

function moneyQuery(offset) {
  const p = new URLSearchParams({ offset: String(offset) });
  if (money.q) p.set("q", money.q); // Search looks through every month.
  else { const [start, end] = periodRange(money.period, money.anchor); p.set("start", start); p.set("end", end); }
  if (money.category) p.set("category_id", money.category);
  if (money.method) p.set("method_id", money.method);
  return `/money/entries?${p}`;
}

async function renderMoney(more = false) {
  if (!state.today) state.today = (await api("GET", "/today")).day;
  if (!money.anchor) money.anchor = state.today;
  if (more) {
    const page = await api("GET", moneyQuery(money.next));
    money.entries = [...money.entries, ...page.entries];
    money.next = page.next_offset;
    renderEntryList();
    return;
  }
  const month = monthOf(money.anchor);
  const [, page, sum, plan, trend] = await Promise.all([
    loadMoneyBasics(),
    api("GET", moneyQuery(0)),
    api("GET", `/money/summary?period=${money.period}&day=${money.anchor}`),
    api("GET", `/money/budgets?month=${month}`),
    api("GET", `/money/trend?month=${month}`),
  ]);
  money.entries = page.entries;
  money.next = page.next_offset;
  money.budgets = plan;
  fillFilterSelects();

  const searching = !!money.q;
  document.querySelector(`input[name=m-period][value=${money.period}]`).checked = true;
  $("m-month").textContent = periodLabel();
  $("money-period").textContent = periodEyebrow();
  $("m-next").disabled = periodRange(money.period, money.anchor)[1] >= state.today;
  $("m-note").hidden = !searching;
  renderAccounts();
  $("m-income").textContent = fmtMoney(sum.income);
  $("m-spent").textContent = fmtMoney(sum.spent);
  $("m-left").textContent = fmtMoney(sum.left);
  $("m-prev-spent").textContent = `Last ${money.period}: ${fmtMoney(sum.previous.spent)}`;
  renderCategoryBars(sum);
  renderBudgets(plan, month);
  renderTrend(trend, month);
  renderEntryList();
}

function renderEntryList() {
  const searching = !!money.q;
  const groups = [];
  for (const e of money.entries) {
    if (!groups.length || groups[groups.length - 1].day !== e.day) groups.push({ day: e.day, items: [] });
    groups[groups.length - 1].items.push(e);
  }
  $("m-entries").replaceChildren(...groups.map((g) => el("section", { class: "day-group" },
    el("h3", { class: "day-title" }, dayHeading(g.day)),
    el("ul", { class: "entries" }, ...g.items.map((e) => entryRow(e, () => renderMoney()))))));
  const empty = $("m-empty");
  empty.hidden = money.entries.length > 0;
  if (!money.entries.length) {
    empty.replaceChildren(pic("coin", 56),
      el("p", {}, searching || money.category || money.method ? "Nothing matches." : `Nothing for ${periodLabel()} yet.`),
      el("button", { type: "button", class: "btn primary small", onclick: () => openEntry(null, () => renderMoney()) },
        icon("plus"), "Add an entry"));
  }
  $("m-more").hidden = money.next == null;
}

// Spending by category: a ranked bar list. Each row names its category with a picture
// and text, so nothing depends on telling colours apart (the category colours fail
// colour-blind separation as a chart palette); every bar is one colour.
function renderCategoryBars(sum) {
  const rows = sum.by_category.filter((c) => c.spent > 0);
  const max = Math.max(1, ...rows.map((c) => c.spent));
  $("m-cat-total").textContent = fmtMoney(sum.spent);
  $("m-cat-empty").hidden = rows.length > 0;
  $("m-cat-bars").replaceChildren(...rows.map((c) => {
    const share = sum.spent > 0 ? Math.round((c.spent * 100) / sum.spent) : 0;
    const fill = el("span", { class: "bar-fill" });
    fill.style.width = `${Math.max(2, (c.spent * 100) / max)}%`;
    const on = String(money.category) === String(c.id);
    return el("li", {}, el("button", {
      type: "button", class: `cat-bar${on ? " on" : ""}`, "aria-pressed": String(on),
      "aria-label": `${c.name}: ${fmtMoney(c.spent)}, ${share}% of spending. Show its entries`,
      onclick: () => { money.category = on ? "" : String(c.id); run(() => renderMoney()); },
    }, pic(c.picture, 32),
    el("span", { class: "cat-bar-text" },
      el("span", { class: "cat-bar-top" }, el("span", { class: "cat-bar-name" }, c.name),
        el("span", { class: "cat-bar-amt" }, fmtMoney(c.spent), el("small", {}, ` ${share}%`))),
      el("span", { class: "bar-track" }, fill))));
  }));
}

// ---- Budgets (4.2c) ---------------------------------------------------------------------

function budgetWords(b) {
  if (b.state === "over") return `Over by ${fmtMoney(b.spent - b.limit)}`;
  if (b.state === "near") return `Near the limit · ${fmtMoney(b.limit - b.spent)} left`;
  return `${fmtMoney(b.limit - b.spent)} left`;
}

function budgetBar(spent, limit, state) {
  const fill = el("span", { class: "bar-fill" });
  fill.style.width = `${Math.min(100, Math.max(0, (spent * 100) / limit))}%`;
  return el("span", { class: `bar-track budget-track ${state}` }, fill);
}

function renderBudgets(plan, month) {
  $("h-budgets").textContent = `Budgets · ${monthLabel(month).split(" ")[0]}`;
  $("m-budget-empty").hidden = plan.length > 0;
  $("m-budget-edit").textContent = plan.length ? "Edit" : "Set budgets";
  $("m-budget-edit").setAttribute("aria-label", plan.length ? "Edit budgets" : "Set budgets");
  $("m-budgets").replaceChildren(...plan.map((b) => el("li", { class: `budget ${b.state}` },
    pic(b.category.picture, 32),
    el("div", { class: "budget-text" },
      el("div", { class: "budget-top" }, el("span", { class: "budget-name" }, b.category.name),
        el("span", { class: "budget-amt" }, `${fmtMoney(b.spent)} of ${fmtMoney(b.limit)}`)),
      budgetBar(b.spent, b.limit, b.state),
      el("span", { class: "budget-word" }, b.state === "ok" ? null : icon("alert"), budgetWords(b))))));
}

function openBudgets() {
  const month = monthOf(money.anchor);
  const by = Object.fromEntries((money.budgets || []).map((b) => [b.category.id, b]));
  $("budget-title").textContent = `Budgets from ${monthLabel(month)}`;
  $("budget-help").textContent = `A monthly limit for each spending category. It applies from ${monthLabel(month)} on, `
    + "until you change it. Leave a box empty for no limit.";
  $("budget-error").hidden = true;
  $("budget-rows").replaceChildren(...activeCats("expense").map((c) => {
    const now = by[c.id] ? plainAmount(by[c.id].limit) : "";
    const input = el("input", { inputmode: "decimal", maxlength: 16, autocomplete: "off", placeholder: "No limit",
      value: now, "aria-label": `Monthly limit for ${c.name}`, "data-cat": c.id, "data-was": now });
    return el("li", { class: "set-row" }, pic(c.picture, 32), el("span", { class: "grow budget-cat" }, c.name),
      el("span", { class: "bal-sym", "aria-hidden": "true" }, currencySymbol()), input);
  }));
  $("budget-sheet").showModal();
}

async function saveBudgets(e) {
  e.preventDefault();
  const month = monthOf(money.anchor);
  const changed = [...$("budget-rows").querySelectorAll("input")].filter((i) => i.value.trim() !== i.dataset.was);
  await run(async () => {
    try {
      for (const i of changed) {
        await api("PUT", `/money/budgets/${i.dataset.cat}`, { month, amount: i.value.trim() || null });
      }
    } catch (err) {
      $("budget-error").textContent = err.message;
      $("budget-error").hidden = false;
      throw err;
    }
    $("budget-sheet").close();
    if (changed.length) toast("Budgets saved");
    await renderMoney();
  });
}

// ---- Last 12 months (4.2b): one series, so one colour; the value shows on hover, focus or tap.

function renderTrend(months, current) {
  const max = Math.max(1, ...months.map((m) => m.spent));
  const label = (ym) => monthLabel(ym);
  const read = (m) => { $("m-trend-read").textContent = `${label(m.month)}: ${fmtMoney(m.spent)} spent`; };
  const bars = months.map((m) => {
    const fill = el("span", { class: "trend-fill" });
    fill.style.height = `${m.spent > 0 ? Math.max(3, (m.spent * 100) / max) : 0}%`;
    const b = el("button", {
      type: "button", class: `trend-bar${m.month === current ? " on" : ""}`,
      "aria-label": `${label(m.month)}: ${fmtMoney(m.spent)} spent`,
      onclick: () => { money.period = "month"; money.anchor = `${m.month}-01`; run(() => renderMoney()); },
    }, el("span", { class: "trend-col" }, fill),
    el("span", { class: "trend-x", "aria-hidden": "true" },
      new Date(Number(m.month.slice(0, 4)), Number(m.month.slice(5)) - 1, 1).toLocaleDateString("en-GB", { month: "narrow" })));
    b.addEventListener("pointerenter", () => read(m));
    b.addEventListener("focus", () => read(m));
    return b;
  });
  const cur = months.find((m) => m.month === current) || months[months.length - 1];
  $("m-trend").replaceChildren(...bars);
  $("m-trend").onpointerleave = () => read(cur);
  read(cur);
  $("m-trend-table").replaceChildren(...[...months].reverse().map((m) => el("tr", {},
    el("th", { scope: "row" }, label(m.month)), el("td", {}, fmtMoney(m.spent)), el("td", {}, fmtMoney(m.income)))));
}

// ---- CSV export (4.2e) -------------------------------------------------------------------

async function exportCsv() {
  const start = $("x-start").value, end = $("x-end").value;
  if (start && end && start > end) { toast("The start date is after the end date.", { error: true }); return; }
  await run(async () => {
    const p = new URLSearchParams();
    if (start) p.set("start", start);
    if (end) p.set("end", end);
    const res = await api("GET", `/money/export.csv?${p}`, null, { raw: true });
    const name = (/filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "") || [])[1] || "money.csv";
    const url = URL.createObjectURL(await res.blob());
    const a = el("a", { href: url, download: name });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10000);
    toast(`Downloaded ${name}`);
  });
}

// Account balances (D23): "now", whatever month is shown. Tap one to filter by it.
function renderAccounts() {
  const list = activeMethods();
  const total = list.reduce((sum, m) => sum + m.balance, 0);
  const card = (label, amount, id) => {
    const on = String(money.method) === String(id ?? "");
    return el("button", {
      type: "button", class: `acct card${on ? " on" : ""}`, "aria-pressed": String(on),
      onclick: () => { money.method = id == null ? "" : String(id); run(() => renderMoney()); },
    }, el("span", { class: "acct-name" }, label),
    el("strong", { class: `acct-bal${amount < 0 ? " neg" : ""}` }, fmtMoney(amount)));
  };
  $("m-accounts").replaceChildren(card("All accounts", total, null), ...list.map((m) => card(m.name, m.balance, m.id)));
}

// ---- Add / edit entry (4.1k) -----------------------------------------------------------

const LAST_CAT = (kind) => `lm_last_cat_${kind}`;
const LAST_METHOD = "lm_last_method";
let entryDone = null; // what to re-render after saving

function entryKind() {
  const k = document.querySelector("input[name=e-kind]:checked").value;
  return k === "expense" && $("e-refund").checked ? "refund" : k;
}

function radioChips(container, name, items, selected, render) {
  container.replaceChildren(...items.map((it) => el("label", { class: "chip-radio" },
    el("input", { type: "radio", name, value: String(it.id), checked: String(it.id) === String(selected) }),
    render(it))));
}

function drawEntryChoices(keep = {}) {
  const kind = document.querySelector("input[name=e-kind]:checked").value;
  const catKind = kind === "income" ? "income" : "expense";
  const cats = activeCats(catKind);
  const lastCat = keep.category_id ?? localStorage.getItem(LAST_CAT(catKind)) ?? (cats[0] && cats[0].id);
  // An edited entry may use a hidden category: show it so it stays selected.
  const extra = keep.category_id && !cats.some((c) => c.id === keep.category_id)
    ? money.categories.filter((c) => c.id === keep.category_id) : [];
  radioChips($("e-cats"), "e-cat", [...cats, ...extra], lastCat, (c) =>
    el("span", { class: "cat-tile", "data-color": c.color }, pic(c.picture, 44), el("span", {}, c.name)));
  $("e-cats").querySelectorAll(".cat-tile").forEach((t) => {
    if (t.dataset.color) t.style.setProperty("--cat", t.dataset.color);
  });
  const methods = activeMethods();
  const lastMethod = keep.method_id ?? localStorage.getItem(LAST_METHOD) ?? (methods[0] && methods[0].id);
  radioChips($("e-methods"), "e-method", methods, lastMethod, (m) => el("span", {}, m.name));
  const to = keep.to_method_id ?? (methods.find((m) => String(m.id) !== String(lastMethod)) || {}).id;
  radioChips($("e-to"), "e-to", methods, to, (m) => el("span", {}, m.name));

  const transfer = kind === "transfer";
  $("e-cats").hidden = transfer;
  $("e-refund-row").hidden = kind !== "expense";
  $("e-to").hidden = $("e-to-label").hidden = !transfer;
  $("e-from-label").textContent = transfer ? "From account" : kind === "income" ? "Received in"
    : $("e-refund").checked ? "Refunded to" : "Paid from";
}

function setEntryDay(iso) {
  $("e-day").value = iso;
  document.querySelectorAll("[data-eday]").forEach((b) => {
    const want = b.dataset.eday === "today" ? state.today : addDays(state.today, -1);
    b.classList.toggle("on", want === iso);
    b.setAttribute("aria-pressed", String(want === iso));
  });
}

// Indian grouping while typing: 120000 -> 1,20,000. Keeps up to two decimals.
function groupAmount(text) {
  let t = text.replace(/[^\d.]/g, "");
  const dot = t.indexOf(".");
  let whole = dot < 0 ? t : t.slice(0, dot);
  let frac = dot < 0 ? null : t.slice(dot + 1).replace(/\./g, "").slice(0, 2);
  whole = whole.replace(/^0+(?=\d)/, "").slice(0, 11);
  const grouped = whole ? Number(whole).toLocaleString("en-IN") : (frac != null ? "0" : "");
  return frac == null ? grouped : `${grouped}.${frac}`;
}

async function openEntry(entry = null, onDone = null, preset = {}) {
  await run(async () => {
    if (!money.categories.length) await loadMoneyBasics();
    if (!state.today) state.today = (await api("GET", "/today")).day;
  });
  if (!money.categories.length) return;
  money.editing = entry;
  entryDone = onDone;
  const kind = entry ? (entry.kind === "refund" ? "expense" : entry.kind) : preset.kind || "expense";
  document.querySelector(`input[name=e-kind][value=${kind}]`).checked = true;
  $("e-refund").checked = entry ? entry.kind === "refund" : false;
  $("entry-title").textContent = entry ? "Edit entry" : "New entry";
  $("entry-delete").hidden = !entry;
  $("entry-again").hidden = !!entry;
  $("e-sym").textContent = currencySymbol();
  $("e-amount").value = entry ? groupAmount((entry.amount / 100).toFixed(entry.amount % 100 ? 2 : 0)) : "";
  $("e-desc").value = entry ? entry.description : "";
  $("e-note").value = entry ? entry.note : "";
  showNote(!!(entry && entry.note), false);
  fitAmount();
  $("e-day").max = state.today;
  setEntryDay(entry ? entry.day : state.today);
  $("e-error").hidden = true;
  drawEntryChoices(entry ? { category_id: entry.category_id, method_id: entry.method_id, to_method_id: entry.to_method_id } : {});
  $("e-amount").readOnly = !desktop.matches; // The phone uses the number pad below.
  $("entry-sheet").showModal();
  if (desktop.matches) setTimeout(() => $("e-amount").focus(), 50);
}

function showNote(show, focus = true) {
  $("e-note").hidden = !show;
  $("e-note-btn").hidden = show;
  $("e-note-btn").setAttribute("aria-expanded", String(show));
  if (show && focus) $("e-note").focus();
}

function entryBody() {
  const kind = entryKind();
  const val = (name) => (document.querySelector(`input[name=${name}]:checked`) || {}).value;
  return {
    kind,
    amount: $("e-amount").value,
    day: $("e-day").value || state.today,
    category_id: kind === "transfer" ? null : Number(val("e-cat")) || null,
    method_id: Number(val("e-method")) || null,
    to_method_id: kind === "transfer" ? Number(val("e-to")) || null : null,
    description: $("e-desc").value.trim(),
    note: $("e-note").value.trim(),
  };
}

function entryProblem(b) {
  if (!b.amount || !/[1-9]/.test(b.amount)) return "Enter an amount.";
  if (b.kind !== "transfer" && !b.category_id) return "Choose a category.";
  if (b.kind === "transfer" && b.method_id === b.to_method_id) return "Choose two different payment methods.";
  return null;
}

async function saveEntry(again) {
  const b = entryBody();
  const problem = entryProblem(b);
  const err = $("e-error");
  if (problem) { err.textContent = problem; err.hidden = false; return; }
  err.hidden = true;
  await run(async () => {
    const saved = money.editing
      ? await api("PATCH", `/money/entries/${money.editing.id}`, b)
      : await api("POST", "/money/entries", b);
    if (b.category_id) localStorage.setItem(LAST_CAT(b.kind === "income" ? "income" : "expense"), String(b.category_id));
    if (b.method_id) localStorage.setItem(LAST_METHOD, String(b.method_id));
    const amt = signedAmount(saved).text;
    toast(`${money.editing ? "Updated" : "Saved"} ${amt} · ${saved.kind === "transfer" ? "Transfer" : saved.category.name}`);
    if (again) {
      $("e-amount").value = "";
      $("e-desc").value = "";
      $("e-note").value = "";
      showNote(false, false);
      fitAmount();
      if (desktop.matches) $("e-amount").focus();
    } else {
      $("entry-sheet").close();
    }
    if (entryDone) await entryDone();
  });
}

async function deleteEntry() {
  const e = money.editing;
  if (!e) return;
  await run(async () => {
    await api("DELETE", `/money/entries/${e.id}`);
    $("entry-sheet").close();
    const done = entryDone;
    toast(`Deleted ${signedAmount(e).text}`, {
      action: "Undo",
      onAction: () => run(async () => {
        await api("POST", "/money/entries", {
          kind: e.kind, amount: (e.amount / 100).toFixed(2), day: e.day, category_id: e.category_id,
          method_id: e.method_id, to_method_id: e.to_method_id, description: e.description, note: e.note,
        });
        if (done) await done();
      }),
    });
    if (done) await done();
  });
}

function fitAmount() {
  const input = $("e-amount");
  input.size = Math.max(1, (input.value || input.placeholder).length);
}

function keypadPress(key) {
  const input = $("e-amount");
  let raw = input.value.replace(/,/g, "");
  if (key === "back") raw = raw.slice(0, -1);
  else if (key === ".") { if (!raw.includes(".")) raw = (raw || "0") + "."; }
  else if (!(raw.includes(".") && raw.split(".")[1].length >= 2)) raw += key;
  input.value = groupAmount(raw);
  fitAmount();
  $("e-error").hidden = true;
}

// ---- Settings (4.1i) ---------------------------------------------------------------------

let picFor = null; // category whose picture is being chosen

function settingsRow(item, list, kind) {
  const isCat = kind !== "method";
  let balance = null;
  if (!isCat && !item.archived) {
    balance = el("input", { class: "bal-input", inputmode: "decimal", maxlength: 20, autocomplete: "off",
      value: plainAmount(item.balance), "aria-label": `Balance of ${item.name} now` });
    balance.addEventListener("change", () => {
      const v = balance.value.trim();
      if (!v) { balance.value = plainAmount(item.balance); return; }
      run(async () => {
        const saved = await api("PATCH", `/money/methods/${item.id}`, { balance: v });
        toast(`${item.name}: ${fmtMoney(saved.balance)}`);
        await renderSettings();
      });
    });
    balance.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); balance.blur(); } });
  }
  const path = isCat ? `/money/categories/${item.id}` : `/money/methods/${item.id}`;
  const visible = list.filter((x) => !x.archived);
  const i = visible.indexOf(item);
  const name = el("input", { value: item.name, maxlength: 60, "aria-label": `Name of ${item.name}`, autocomplete: "off" });
  const saveName = () => {
    const v = name.value.trim();
    if (!v || v === item.name) { name.value = item.name; return; }
    run(async () => { await api("PATCH", path, { name: v }); toast("Renamed"); await renderSettings(); });
  };
  name.addEventListener("change", saveName);
  name.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); name.blur(); } });
  const move = (j) => run(async () => {
    const other = visible[j];
    await api("PATCH", path, { sort: other.sort });
    await api("PATCH", isCat ? `/money/categories/${other.id}` : `/money/methods/${other.id}`, { sort: item.sort });
    await renderSettings();
  });
  return el("li", { class: `set-row${item.archived ? " archived" : ""}` },
    isCat ? el("button", { type: "button", class: "pic-btn", "aria-label": `Picture for ${item.name}`,
      onclick: () => { picFor = item; openPicChooser(); } }, pic(item.picture, 36)) : null,
    name,
    item.archived ? null : el("button", { type: "button", class: "icon-btn", "aria-label": `Move ${item.name} up`,
      disabled: i === 0, onclick: () => move(i - 1) }, icon("up")),
    item.archived ? null : el("button", { type: "button", class: "icon-btn", "aria-label": `Move ${item.name} down`,
      disabled: i === visible.length - 1, onclick: () => move(i + 1) }, icon("down")),
    el("button", { type: "button", class: "btn small ghost",
      onclick: () => run(async () => {
        await api("PATCH", path, { archived: !item.archived });
        toast(item.archived ? `${item.name} shown again` : `${item.name} hidden. Old entries keep it.`);
        await renderSettings();
      }) }, item.archived ? "Show" : "Hide"),
    balance ? el("label", { class: "bal-row" }, el("span", { "aria-hidden": "true" }, "Balance now"),
      el("span", { class: "bal-sym", "aria-hidden": "true" }, currencySymbol()), balance) : null);
}

// 1250000 -> "12,500"; -200050 -> "-2,000.50". For editing a balance.
function plainAmount(paise) {
  const sign = paise < 0 ? "-" : "";
  const abs = Math.abs(paise);
  return sign + (abs / 100).toLocaleString("en-IN", { minimumFractionDigits: abs % 100 ? 2 : 0, maximumFractionDigits: 2 });
}

async function renderSettings() {
  await loadMoneyBasics();
  if (!state.today) state.today = (await api("GET", "/today")).day;
  if (!$("x-start").value) $("x-start").value = `${monthOf(state.today)}-01`;
  if (!$("x-end").value) $("x-end").value = state.today;
  $("x-start").max = $("x-end").max = state.today;
  const sel = $("s-currency");
  const codes = CURRENCIES.includes(money.currency) ? CURRENCIES : [money.currency, ...CURRENCIES];
  sel.replaceChildren(...codes.map((c) => el("option", { value: c }, `${c} (${currencySymbol(c)})`)));
  sel.value = money.currency;
  const sorted = (xs) => [...xs.filter((x) => !x.archived), ...xs.filter((x) => x.archived)];
  for (const kind of ["expense", "income"]) {
    const list = money.categories.filter((c) => c.kind === kind);
    $(`s-cats-${kind}`).replaceChildren(...sorted(list).map((c) => settingsRow(c, list, kind)));
  }
  $("s-methods").replaceChildren(...sorted(money.methods).map((m) => settingsRow(m, money.methods, "method")));
  await renderSyncState();
  await renderIdeas();
}

function openPicChooser() {
  $("pic-grid").replaceChildren(...PICTURES.map((p) => el("button", {
    type: "button", class: `pic-choice${picFor && picFor.picture === p ? " on" : ""}`,
    "aria-label": p.replace(/_/g, " "), "aria-pressed": String(!!picFor && picFor.picture === p),
    onclick: () => run(async () => {
      await api("PATCH", `/money/categories/${picFor.id}`, { picture: p });
      $("pic-sheet").close();
      await renderSettings();
    }),
  }, pic(p, 44))));
  $("pic-sheet").showModal();
}

// ---- Wiring --------------------------------------------------------------------------------

function wireMoney() {
  // Number pad (phone).
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9", ".", "0", "back"];
  $("e-keypad").replaceChildren(...keys.map((k) => el("button", {
    type: "button", class: "key", "aria-label": k === "back" ? "Delete last digit" : k === "." ? "Decimal point" : k,
    onclick: () => keypadPress(k),
  }, k === "back" ? icon("backspace") : k)));
  $("e-amount").addEventListener("input", (e) => { e.target.value = groupAmount(e.target.value); fitAmount(); });
  $("e-note-btn").addEventListener("click", () => showNote(true));
  document.querySelectorAll("input[name=e-kind]").forEach((r) => r.addEventListener("change", () => drawEntryChoices()));
  $("e-refund").addEventListener("change", () => {
    $("e-from-label").textContent = $("e-refund").checked ? "Refunded to" : "Paid from";
  });
  document.querySelectorAll("[data-eday]").forEach((b) => b.addEventListener("click", () =>
    setEntryDay(b.dataset.eday === "today" ? state.today : addDays(state.today, -1))));
  $("e-day").addEventListener("change", () => setEntryDay($("e-day").value || state.today));
  $("entry-form").addEventListener("submit", (e) => { e.preventDefault(); saveEntry(false); });
  $("entry-again").addEventListener("click", () => saveEntry(true));
  $("entry-cancel").addEventListener("click", () => $("entry-sheet").close());
  $("entry-delete").addEventListener("click", deleteEntry);
  $("entry-sheet").addEventListener("click", (e) => { if (e.target === $("entry-sheet")) $("entry-sheet").close(); });

  // Today card, add sheet.
  $("add-expense").addEventListener("click", () => openEntry(null, () => refresh()));
  $("add-money").addEventListener("click", () => { $("add-sheet").close(); openEntry(null, () => refresh()); });

  // Money page filters.
  $("m-prev").addEventListener("click", () => { shiftPeriod(-1); run(() => renderMoney()); });
  $("m-next").addEventListener("click", () => { shiftPeriod(1); run(() => renderMoney()); });
  document.querySelectorAll("input[name=m-period]").forEach((r) => r.addEventListener("change", () => {
    money.period = r.value;
    run(() => renderMoney());
  }));
  $("m-budget-edit").addEventListener("click", openBudgets);
  $("budget-form").addEventListener("submit", saveBudgets);
  $("budget-cancel").addEventListener("click", () => $("budget-sheet").close());
  $("x-go").addEventListener("click", exportCsv);
  let searchTimer = null;
  $("m-q").addEventListener("input", () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => { money.q = $("m-q").value.trim(); run(() => renderMoney()); }, 250);
  });
  $("m-cat").addEventListener("change", () => { money.category = $("m-cat").value; run(() => renderMoney()); });
  $("m-method").addEventListener("change", () => { money.method = $("m-method").value; run(() => renderMoney()); });
  $("m-more").addEventListener("click", () => run(() => renderMoney(true)));

  // Settings.
  $("s-currency").addEventListener("change", () => {
    const code = $("s-currency").value;
    if (code === money.currency) return;
    if (!confirm(`Show all amounts in ${code}? Only the symbol changes: amounts are not converted.`)) {
      $("s-currency").value = money.currency;
      return;
    }
    run(async () => { await api("PATCH", "/settings", { currency: code }); toast(`Currency set to ${code}`); await renderSettings(); });
  });
  document.querySelectorAll(".set-add").forEach((f) => f.addEventListener("submit", (e) => {
    e.preventDefault();
    const input = f.querySelector("input");
    const name = input.value.trim();
    if (!name) return;
    const kind = f.dataset.add;
    run(async () => {
      const bal = f.querySelector(".bal-input");
      if (kind === "method") await api("POST", "/money/methods", { name, balance: bal.value.trim() || null });
      if (bal) bal.value = "";
      else await api("POST", "/money/categories", { name, kind, picture: kind === "income" ? "coin" : "bookmark_tabs", color: "#9ca3af" });
      input.value = "";
      toast(`${name} added`);
      await renderSettings();
    });
  }));
  $("pic-close").addEventListener("click", () => $("pic-sheet").close());
}
