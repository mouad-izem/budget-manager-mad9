"use strict";
// Tout le contenu dynamique passe par textContent / createElement : pas d'injection HTML possible.

const $ = (id) => document.getElementById(id);
const NS = "http://www.w3.org/2000/svg";
const state = { categories: [] };

function mad(cents) {
  const sign = cents < 0 ? "-" : "";
  const abs = Math.abs(cents);
  const whole = Math.floor(abs / 100).toString().replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
  return `${sign}${whole},${String(abs % 100).padStart(2, "0")} MAD`;
}

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  Object.assign(node, props);
  children.forEach((c) => node.append(c));
  return node;
}

function bar(pct, cls = "") {
  const fill = el("i");
  fill.style.width = `${Math.min(100, Math.max(0, pct))}%`;
  return el("div", { className: `bar ${cls}` }, fill);
}

async function api(path, options) {
  const res = await fetch(path, options);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || "Erreur");
  return data;
}

function renderKpis(s) {
  $("k-income").textContent = mad(s.income_cents);
  $("k-expense").textContent = mad(s.expense_cents);
  const bal = $("k-balance");
  bal.textContent = mad(s.balance_cents);
  bal.className = s.balance_cents >= 0 ? "pos" : "neg";
  $("k-rate").textContent = s.savings_rate === null ? "—" : `${s.savings_rate} %`;
}

function renderSeries(series) {
  const box = $("series");
  box.replaceChildren();
  const max = Math.max(1, ...series.flatMap((m) => [m.income_cents, m.expense_cents]));
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("viewBox", "0 0 360 180");
  svg.setAttribute("role", "img");
  svg.setAttribute("aria-label", "Revenus et dépenses sur 6 mois");
  const slot = 360 / series.length;
  series.forEach((m, i) => {
    [["income_cents", "#1f8a5b", 0], ["expense_cents", "#c9453a", 1]].forEach(([key, color, k]) => {
      const h = (m[key] / max) * 130;
      const rect = document.createElementNS(NS, "rect");
      rect.setAttribute("x", i * slot + slot * 0.15 + k * slot * 0.34);
      rect.setAttribute("y", 150 - h);
      rect.setAttribute("width", slot * 0.32);
      rect.setAttribute("height", h);
      rect.setAttribute("fill", color);
      const title = document.createElementNS(NS, "title");
      title.textContent = `${m.month} — ${key === "income_cents" ? "Revenus" : "Dépenses"} : ${mad(m[key])}`;
      rect.append(title);
      svg.append(rect);
    });
    const label = document.createElementNS(NS, "text");
    label.setAttribute("x", i * slot + slot / 2);
    label.setAttribute("y", 168);
    label.setAttribute("text-anchor", "middle");
    label.setAttribute("font-size", "11");
    label.setAttribute("fill", "currentColor");
    label.textContent = m.month.slice(5) + "/" + m.month.slice(2, 4);
    svg.append(label);
  });
  box.append(svg, el("small", { className: "empty", textContent: "Vert : revenus · Rouge : dépenses" }));
}

function renderBreakdown(rows) {
  const box = $("breakdown");
  box.replaceChildren();
  if (!rows.length) return box.append(el("p", { className: "empty", textContent: "Aucune dépense ce mois-ci." }));
  rows.forEach((r) => {
    box.append(
      el("div", { className: "row" },
        el("span", { textContent: `${r.category} (${r.share} %)` }),
        el("strong", { textContent: mad(r.total_cents) }),
        bar(r.share)));
  });
}

function renderBudgets(rows) {
  const box = $("budgets");
  box.replaceChildren();
  if (!rows.length) return box.append(el("p", { className: "empty", textContent: "Aucun budget défini pour ce mois (budget set …)." }));
  rows.forEach((b) => {
    box.append(
      el("div", { className: "row" },
        el("span", { textContent: `${b.category} — ${b.percent} %` }),
        el("span", { textContent: `${mad(b.spent_cents)} / ${mad(b.limit_cents)}` }),
        bar(b.percent, b.state)));
  });
}

function renderTransactions(rows, month) {
  const body = document.querySelector("#tx tbody");
  body.replaceChildren();
  if (!rows.length) {
    const td = el("td", { colSpan: 5, className: "empty", textContent: "Aucune transaction." });
    return body.append(el("tr", {}, td));
  }
  rows.forEach((t) => {
    const sign = t.kind === "income" ? 1 : -1;
    const del = el("button", { className: "del", textContent: "✕", title: "Supprimer" });
    del.setAttribute("aria-label", `Supprimer la transaction ${t.id}`);
    del.addEventListener("click", async () => {
      if (!confirm("Supprimer cette transaction ?")) return;
      await api(`/api/transactions/${t.id}`, { method: "DELETE" });
      load(month);
    });
    body.append(el("tr", {},
      el("td", { textContent: t.date }),
      el("td", { textContent: t.category }),
      el("td", { textContent: t.note }),
      el("td", { className: `r ${sign > 0 ? "pos" : "neg"}`, textContent: mad(sign * t.amount_cents) }),
      el("td", {}, del)));
  });
}

function fillCategories() {
  const type = $("f-type").value;
  const select = $("f-category");
  select.replaceChildren(...state.categories.filter((c) => c.kind === type).map((c) => el("option", { value: c.name, textContent: c.name })));
}

async function load(month) {
  const d = await api(`/api/dashboard?month=${encodeURIComponent(month)}`);
  state.categories = d.categories;
  renderKpis(d.summary);
  renderSeries(d.series);
  renderBreakdown(d.breakdown);
  renderBudgets(d.budgets);
  renderTransactions(d.transactions, month);
  fillCategories();
}

$("f-type").addEventListener("change", fillCategories);
$("month").addEventListener("change", (e) => e.target.value && load(e.target.value));
$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = $("msg");
  try {
    await api("/api/transactions", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        type: $("f-type").value, category: $("f-category").value,
        amount: $("f-amount").value, date: $("f-date").value, note: $("f-note").value,
      }),
    });
    msg.className = "ok"; msg.textContent = "Transaction ajoutée.";
    $("f-amount").value = ""; $("f-note").value = "";
    load($("month").value);
  } catch (err) {
    msg.className = "err"; msg.textContent = err.message;
  }
});

const now = new Date();
$("month").value = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}`;
load($("month").value).catch((err) => { $("msg").className = "err"; $("msg").textContent = err.message; });
