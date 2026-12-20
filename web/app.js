/* Bill Decoder front end: plain JavaScript, no build step. */
(() => {
  "use strict";

  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const state = { result: null, sid: null, lang: "English", summaries: {} };

  const PROVIDER_NAMES = { KE: "K-Electric", LESCO: "LESCO", IESCO: "IESCO" };
  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const SHORT = MONTHS.map((m) => m.slice(0, 3));
  const TYPE_NAMES = {
    energy: "Energy (units used)", fixed: "Fixed charges", fpa: "Fuel price adjustment", quarterly_adjustment: "Quarterly adjustment",
    surcharge: "Surcharge", meter_rent: "Meter rent", subsidy: "Subsidy", other: "Other charge",
    gst: "Sales tax (GST)", electricity_duty: "Electricity duty", income_tax: "Income tax", municipal_tax: "Municipal tax", other_tax: "Other tax",
  };
  const CHARGE_VARS = ["--c1", "--c2", "--c3", "--c4", "--c5", "--c6", "--c7", "--c8"];
  const TAX_VARS = ["--t1", "--t2", "--t3", "--t4", "--t5"];
  const LEVEL_TEXT = { alert: "Act now", watch: "Worth a look", good: "Good news", info: "Good to know" };
  const SUGGESTED = [
    "How can I lower my next bill?",
    "How much of my bill is taxes?",
    "How many months in my history went above 200 units?",
    "Why is my bill higher or lower than last month?",
    "How much extra will I pay if I pay late?",
    "What is my average monthly usage?",
    "What is the cost per unit on this bill?",
    "Estimate my next bill if my usage stays the same.",
  ];

  // ---------------- helpers ----------------
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const num = (v) => typeof v === "number" && isFinite(v);
  const pkr = (v, dp) => {
    if (!num(v)) return "not shown";
    const d = dp ?? (Number.isInteger(v) ? 0 : 2);
    const s = Math.abs(v).toLocaleString("en-PK", { minimumFractionDigits: d, maximumFractionDigits: d });
    return `${v < 0 ? "−" : ""}PKR ${s}`;
  };
  const fmt = (v) => (num(v) ? v.toLocaleString("en-PK", { maximumFractionDigits: 2 }) : "—");
  const dateText = (iso) => {
    if (!iso) return null;
    const [y, m, d] = iso.split("-").map(Number);
    return `${d} ${MONTHS[m - 1]} ${y}`;
  };
  const monthText = (ym, short = false) => {
    if (!ym) return "—";
    const [y, m] = ym.split("-").map(Number);
    return short ? `${SHORT[m - 1]} ${String(y).slice(2)}` : `${MONTHS[m - 1]} ${y}`;
  };
  const cssVar = (name) => `var(${name})`;
  const toast = (msg) => {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => (t.hidden = true), 2400);
  };
  async function api(path, opts = {}) {
    const res = await fetch(path, opts);
    let body = null;
    try { body = await res.json(); } catch { /* not JSON */ }
    if (!res.ok) {
      const detail = body && body.detail;
      throw new Error(typeof detail === "string" ? detail : `Request failed (${res.status}).`);
    }
    return body;
  }
  const postJSON = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

  // ring: progress circle with a label in the middle
  function ring(fraction, big, small, cls = "") {
    const r = 52, c = 2 * Math.PI * r;
    const f = Math.max(0, Math.min(1, fraction));
    return `<div class="ring ${cls}"><svg viewBox="0 0 120 120" aria-hidden="true">
        <circle class="track" cx="60" cy="60" r="${r}" fill="none" stroke-width="12"/>
        <circle class="value" cx="60" cy="60" r="${r}" fill="none" stroke-width="12" stroke-linecap="round"
          stroke-dasharray="${c}" stroke-dashoffset="${c * (1 - f)}"/></svg>
      <div class="ring-label"><b>${big}</b><span>${small}</span></div></div>`;
  }

  // donut: segments [{value, color, label}]
  function donut(segments, centerTop, centerBottom, size = 220) {
    const total = segments.reduce((s, x) => s + x.value, 0);
    if (!total) return "";
    const r = 80, c = 2 * Math.PI * r, gap = segments.length > 1 ? 2 : 0;
    let offset = 0;
    const arcs = segments.map((s, i) => {
      const len = Math.max((s.value / total) * c - gap, 0.5);
      const el = `<circle class="seg" data-i="${i}" cx="100" cy="100" r="${r}" fill="none" stroke="${s.color}" stroke-width="30"
        stroke-dasharray="${len} ${c - len}" stroke-dashoffset="${-offset}"><title>${esc(s.label)}: ${pkr(s.value)}</title></circle>`;
      offset += (s.value / total) * c;
      return el;
    }).join("");
    return `<svg viewBox="0 0 200 200" width="${size}" role="img" aria-label="Bill split chart">
      <g transform="rotate(-90 100 100)">${arcs}</g>
      <text x="100" y="96" text-anchor="middle" font-size="11" fill="var(--muted)">${esc(centerTop)}</text>
      <text class="donut-center" x="100" y="116" text-anchor="middle" font-size="17" font-weight="800" fill="var(--ink)">${esc(centerBottom)}</text></svg>`;
  }

  // ---------------- theme ----------------
  $("#theme-btn").addEventListener("click", () => {
    const next = document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark";
    document.documentElement.setAttribute("data-theme", next);
    try { localStorage.setItem("theme", next); } catch { /* storage blocked */ }
  });

  // ---------------- start-up ----------------
  async function init() {
    try {
      const b = await api("/api/branding");
      if (b.logo) {
        const mark = $("#brand-mark");
        mark.classList.add("has-logo");
        mark.innerHTML = `<img src="${esc(b.logo)}" alt="Women Tech Quest">`;
        $("#brand-name").innerHTML = `${esc(b.name)}<small>Women Tech Quest Build Track</small>`;
      } else {
        $("#brand-name").textContent = b.name;
      }
      document.title = b.name;
    } catch { /* branding is optional */ }

    const badge = $("#model-badge");
    try {
      const cfg = await api("/api/config");
      badge.querySelector("span").textContent = `${cfg.provider} / ${cfg.model}`;
      badge.classList.add(cfg.problem ? "bad" : "ok");
      if (cfg.problem) {
        const w = $("#config-warning");
        w.textContent = `Setup needed: ${cfg.problem}`;
        w.hidden = false;
      }
    } catch {
      badge.querySelector("span").textContent = "server offline";
      badge.classList.add("bad");
    }

    try {
      const samples = await api("/api/samples");
      $("#gallery").innerHTML = samples.map((s) => {
        const prov = s.name.split("_")[0].replace("KESC", "KE");
        return `<button class="thumb" data-file="${esc(s.file)}">
          <img src="/api/samples/${encodeURIComponent(s.file)}" alt="" loading="lazy">
          <span>${esc(s.name)}<em>${esc(prov)}</em></span></button>`;
      }).join("") || `<p class="hint">Put bill images in the samples folder to see them here.</p>`;
    } catch { /* optional */ }

    if ("webkitSpeechRecognition" in window || "SpeechRecognition" in window) $("#mic").hidden = false;
    $("#chips").innerHTML = SUGGESTED.map((q) => `<button type="button">${esc(q)}</button>`).join("");
    loadPresets();
  }

  // ---------------- views ----------------
  function showView(name) {
    $$(".view-btn").forEach((x) => x.classList.toggle("is-active", x.dataset.view === name));
    $("#view-decode").hidden = name !== "decode";
    $("#view-batch").hidden = name !== "batch";
    window.scrollTo({ top: 0 });
  }
  $$(".view-btn").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));

  // ---------------- choosing a bill ----------------
  const drop = $("#drop");
  $("#file").addEventListener("change", (e) => e.target.files[0] && decode({ file: e.target.files[0] }));
  ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.remove("is-over"); }));
  drop.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) decode({ file: f }); });
  $("#gallery").addEventListener("click", (e) => { const t = e.target.closest(".thumb"); if (t) decode({ sample: t.dataset.file }); });
  $("#new-btn").addEventListener("click", () => {
    $("#workspace").hidden = true;
    $("#start").hidden = false;
    $("#file").value = "";
    window.scrollTo({ top: 0 });
  });
  $("#zoom-btn").addEventListener("click", (e) => {
    const on = $("#paper").classList.toggle("is-zoomed");
    e.currentTarget.setAttribute("aria-pressed", String(on));
  });
  $("#toggle-bill").addEventListener("click", (e) => {
    const hidden = $("#workspace").classList.toggle("bill-hidden");
    e.currentTarget.textContent = hidden ? "Show bill" : "Hide bill";
    e.currentTarget.setAttribute("aria-pressed", String(hidden));
  });

  // ---------------- decoding ----------------
  let stepTimer = null;
  function setStep(i) {
    $$("#steps li").forEach((li) => {
      const n = Number(li.dataset.step);
      li.classList.toggle("is-done", n < i);
      li.classList.toggle("is-active", n === i);
    });
  }

  async function decode({ file, sample }) {
    $("#start").hidden = true;
    $("#workspace").hidden = false;
    $("#result").hidden = true;
    $("#error").hidden = true;
    $("#loading").hidden = false;
    $("#crumbs").innerHTML = "";
    $("#chat").innerHTML = "";
    state.summaries = {};
    const name = file ? file.name : sample;
    $("#bill-name").textContent = name;
    $("#bill-img").src = file ? URL.createObjectURL(file) : `/api/samples/${encodeURIComponent(sample)}`;
    $("#scan").classList.add("is-on");
    window.scrollTo({ top: 0 });

    let step = 0;
    setStep(0);
    clearInterval(stepTimer);
    stepTimer = setInterval(() => { if (step < 2) setStep(++step); }, 1800);

    const fd = new FormData();
    if (file) fd.append("file", file); else fd.append("sample", sample);
    try {
      const result = await api("/api/extract", { method: "POST", body: fd });
      setStep(3);
      state.result = result;
      state.sid = result.session_id;
      render(result);
      setStep(4);
      $("#loading").hidden = true;
      $("#result").hidden = false;
      if (result.error) showError(`The AI could not read this bill: ${result.error}`, true);
    } catch (err) {
      $("#loading").hidden = true;
      showError(err.message);
    } finally {
      clearInterval(stepTimer);
      $("#scan").classList.remove("is-on");
    }
  }

  function showError(msg, keepResult = false) {
    const box = $("#error");
    box.textContent = msg;
    box.hidden = false;
    if (!keepResult) $("#result").hidden = true;
  }

  // ---------------- render everything ----------------
  function render(r) {
    renderCrumbs(r);
    renderHero(r);
    renderKpis(r);
    renderInsights(r);
    renderCharges(r);
    renderUsage(r);
    renderWhatIf(r);
    renderAudit(r);
    renderFields(r);
    renderSummaryCta();
    selectTab("overview");
  }

  function renderCrumbs(r) {
    const l = r.level1;
    const tags = [];
    if (l.provider) tags.push(`<span class="tag provider">${esc(PROVIDER_NAMES[l.provider] || l.provider)}</span>`);
    if (l.bill_month) tags.push(`<span class="tag">${monthText(l.bill_month)}</span>`);
    if (l.tariff) tags.push(`<span class="tag">Tariff ${esc(l.tariff)}</span>`);
    if (r.from_cache) tags.push(`<span class="tag">Saved result</span>`);
    $("#crumbs").innerHTML = tags.join("");
  }

  function renderHero(r) {
    const l = r.level1;
    const pay = l.payable_within_due_date;
    const credit = num(pay) && pay < 0;
    const hero = $("#hero");
    hero.classList.toggle("credit", credit || pay === 0);

    let ringHtml = "";
    if (credit || pay === 0) {
      ringHtml = ring(1, "✓", "nothing to pay");
    } else if (l.due_date) {
      const today = new Date(new Date().toDateString());
      const due = new Date(l.due_date);
      const issue = l.issue_date ? new Date(l.issue_date) : new Date(due - 14 * 86400000);
      const left = Math.round((due - today) / 86400000);
      const windowDays = Math.max(1, Math.round((due - issue) / 86400000));
      if (left < 0) ringHtml = ring(1, "!", "past due", "late");
      else ringHtml = ring(left / windowDays, left, left === 1 ? "day left" : "days left", left <= 3 ? "soon" : "");
    }
    const extra = num(l.payable_after_due_date) && num(pay) ? l.payable_after_due_date - pay : null;
    hero.innerHTML = `
      <div>
        <p class="label">${credit ? "Your account is in credit by" : "Amount to pay"}</p>
        <p class="amount">${num(pay) ? pkr(Math.abs(pay)) : "Not shown"}</p>
        <p class="when">${credit || pay === 0 ? "Nothing to pay this month." : l.due_date ? `Pay by <b>${dateText(l.due_date)}</b>` : "Due date not shown on the bill"}</p>
        ${extra > 0 ? `<p class="late-note">After the due date it becomes ${pkr(l.payable_after_due_date)}, that is <b>${pkr(extra)} more</b>.</p>` : ""}
      </div>${ringHtml}`;
  }

  function renderKpis(r) {
    const l = r.level1, s = r.standard || {};
    const delta = (v, suffix, invert = false) => {
      if (!num(v)) return "";
      const up = v > 0;
      const cls = Math.abs(v) < 1 ? "" : (up !== invert ? "up" : "down");
      return `<span class="delta ${cls}">${up ? "▲" : "▼"} ${Math.abs(v).toFixed(1)}% ${suffix}</span>`;
    };
    const arrears = l.arrears;
    const tiles = [
      ["Units used", num(l.units_consumed) ? `${fmt(l.units_consumed)} units` : "—", delta(s.change_vs_previous_month_pct, "on last month")],
      ["This month's bill", num(l.current_bill) ? pkr(l.current_bill) : "—",
        num(s.tax_share_of_bill_pct) ? `<span class="delta">${s.tax_share_of_bill_pct.toFixed(1)}% is tax</span>` : ""],
      ["Cost per unit", num(s.cost_per_unit_incl_taxes) ? `PKR ${s.cost_per_unit_incl_taxes.toFixed(2)}` : "—", `<span class="delta">including taxes</span>`],
      [num(arrears) && arrears < 0 ? "Credit carried forward" : "Arrears",
        num(arrears) ? pkr(Math.abs(arrears)) : "None", num(arrears) && arrears > 0 ? `<span class="delta up">unpaid before</span>` : num(arrears) && arrears < 0 ? `<span class="delta down">lowers your bill</span>` : ""],
    ];
    $("#kpis").innerHTML = tiles.map(([k, v, d]) => `<dl class="kpi"><dt>${k}</dt><dd title="${esc(v)}">${esc(v)}</dd>${d}</dl>`).join("");
  }

  // ---------------- insights ----------------
  function renderInsights(r) {
    const list = r.insights || [];
    const act = list.filter((i) => i.level === "alert" || i.level === "watch").length;
    const count = $("#insights-count");
    count.textContent = list.length || "";
    count.className = `count ${act ? "alert" : ""}`;
    $("#insights-hint").textContent = list.length
      ? `${act ? `${act} worth acting on. ` : "No problems found. "}Worked out from this bill's own numbers, nothing is guessed.`
      : "Not enough information on this bill for insights.";
    $("#insights").innerHTML = list.map((i) => `
      <li class="insight ${i.level}">
        <div class="insight-top"><h4>${esc(i.title)}</h4><span class="level">${LEVEL_TEXT[i.level] || ""}</span></div>
        <p>${esc(i.detail)}</p>
        ${i.action ? `<p class="action"><b>What you can do:</b> ${esc(i.action)}</p>` : ""}
        ${i.estimate ? `<span class="est">Includes an estimate, calculated from this bill's own numbers.</span>` : ""}
        <button type="button" class="link ask-more" data-q="${esc(`Explain this to me: ${i.title}`)}">Ask about this</button>
      </li>`).join("");
    $("#mini-insights").innerHTML = list.slice(0, 3).map((i) => `
      <li class="${i.level}" data-goto="insights"><i></i><div><b>${esc(i.title)}</b><span>${esc(i.detail)}</span></div></li>`).join("")
      || `<li><i></i><div><b>No insights</b><span>This bill did not have enough readable information.</span></div></li>`;
  }
  $("#insights").addEventListener("click", (e) => {
    const b = e.target.closest(".ask-more");
    if (b) { selectTab("ask"); ask(b.dataset.q); }
  });

  // ---------------- charges ----------------
  function lineItems(l) {
    const items = [];
    (l.charges || []).forEach((c) => items.push({ ...c, group: "charge" }));
    (l.taxes || []).forEach((t) => items.push({ ...t, group: "tax" }));
    if (!(l.taxes || []).length && num(l.total_taxes)) items.push({ type: "other_tax", label: "Taxes (combined)", amount: l.total_taxes, group: "tax" });
    return items;
  }

  function renderCharges(r) {
    const l = r.level1;
    const items = lineItems(l);
    const positive = items.filter((i) => i.amount > 0);
    const credits = items.filter((i) => i.amount < 0);
    let c = 0, t = 0;
    positive.forEach((i) => { i.color = cssVar(i.group === "tax" ? TAX_VARS[t++ % TAX_VARS.length] : CHARGE_VARS[c++ % CHARGE_VARS.length]); });
    const total = positive.reduce((s, i) => s + i.amount, 0);
    const taxShare = r.standard && r.standard.tax_share_of_bill_pct;
    $("#money-hint").textContent = num(taxShare) ? `Taxes are ${taxShare.toFixed(1)}% of this month's bill. Hover a line to find it in the chart.` : "";

    if (!total) {
      $("#donut").innerHTML = "";
      $("#legend").innerHTML = `<li class="hint">No itemised charges could be read from this bill.</li>`;
    } else {
      $("#donut").innerHTML = donut(positive.map((i) => ({ value: i.amount, color: i.color, label: i.label || TYPE_NAMES[i.type] })),
        "charges + taxes", pkr(Math.round(total)));
      const row = (i, idx) => `
        <li class="row" data-i="${idx}"><i style="background:${i.color}"></i>
          <span>${esc(i.label || TYPE_NAMES[i.type])}<small>${esc(TYPE_NAMES[i.type] || i.type)}</small></span>
          <b>${pkr(i.amount)}<small>${((i.amount / total) * 100).toFixed(1)}%</small></b></li>`;
      const indexed = positive.map((i, idx) => ({ i, idx }));
      const ch = indexed.filter((x) => x.i.group === "charge"), tx = indexed.filter((x) => x.i.group === "tax");
      $("#legend").innerHTML =
        (ch.length ? `<li class="legend-group">Electricity charges</li>${ch.map((x) => row(x.i, x.idx)).join("")}` : "")
        + credits.map((i) => `<li class="row credit-row"><i style="background:var(--green)"></i>
            <span>${esc(i.label || TYPE_NAMES[i.type])}<small>Credit, lowers your bill</small></span><b>${pkr(i.amount)}</b></li>`).join("")
        + (tx.length ? `<li class="legend-group">Taxes and duties</li>${tx.map((x) => row(x.i, x.idx)).join("")}` : "");
    }

    // mini donut on the overview: charges vs taxes vs credits
    const chargeSum = positive.filter((i) => i.group === "charge").reduce((s, i) => s + i.amount, 0);
    const taxSum = positive.filter((i) => i.group === "tax").reduce((s, i) => s + i.amount, 0);
    const creditSum = Math.abs(credits.reduce((s, i) => s + i.amount, 0));
    const parts = [
      { label: "Electricity charges", value: chargeSum, color: "var(--c2)" },
      { label: "Taxes and duties", value: taxSum, color: "var(--t1)" },
    ].filter((p) => p.value > 0);
    $("#mini-donut").innerHTML = parts.length ? `${donut(parts, "this month", pkr(Math.round(chargeSum + taxSum)), 130)}
      <ul>${parts.map((p) => `<li><i style="background:${p.color}"></i><span>${p.label}</span><b>${(p.value / (chargeSum + taxSum) * 100).toFixed(1)}%</b></li>`).join("")}
      ${creditSum ? `<li><i style="background:var(--green)"></i><span>Credits</span><b>${pkr(-creditSum)}</b></li>` : ""}</ul>`
      : `<p class="hint">No itemised charges on this bill.</p>`;

    const rows = [
      ["Electricity charges", l.total_charges], ["Taxes and duties", l.total_taxes], ["This month's bill", l.current_bill],
      ["Arrears / previous balance", l.arrears], ["Payable by the due date", l.payable_within_due_date], ["Payable after the due date", l.payable_after_due_date],
    ];
    $("#totals").innerHTML = rows.map(([k, v]) => `<tr><th>${k}</th><td>${num(v) ? pkr(v) : "not shown"}</td></tr>`).join("");
  }
  // link legend rows and donut segments
  $("#legend").addEventListener("mouseover", (e) => {
    const row = e.target.closest(".row[data-i]");
    $$("#donut .seg").forEach((s) => s.classList.toggle("dim", !!row && s.dataset.i !== row.dataset.i));
  });
  $("#legend").addEventListener("mouseleave", () => $$("#donut .seg").forEach((s) => s.classList.remove("dim")));

  // ---------------- usage ----------------
  function renderUsage(r) {
    const l = r.level1, s = r.standard || {};
    const stat = (k, v, d = "") => `<dl class="kpi"><dt>${k}</dt><dd>${esc(v)}</dd>${d}</dl>`;
    $("#usage-stats").innerHTML = [
      stat("This month", num(l.units_consumed) ? `${fmt(l.units_consumed)} units` : "—"),
      stat("Average before", num(s.history_avg_units_excl_current) ? `${fmt(s.history_avg_units_excl_current)} units` : "—",
        num(s.history_months_count) && s.history_months_count ? `<span class="delta">${s.history_months_count} months</span>` : ""),
      stat("Highest month", num(s.history_max_units_excl_current) ? `${fmt(s.history_max_units_excl_current)} units` : "—",
        s.history_max_month_excl_current ? `<span class="delta">${monthText(s.history_max_month_excl_current)}</span>` : ""),
      stat("Vs same month last year", num(s.change_vs_same_month_last_year_pct) ? `${s.change_vs_same_month_last_year_pct > 0 ? "+" : ""}${s.change_vs_same_month_last_year_pct.toFixed(1)}%` : "—"),
    ].join("");

    const hist = (r.extras && r.extras.usage_history) || [];
    const rows = hist.filter((h) => num(h.units)).map((h) => ({ month: h.month, units: h.units }));
    if (l.bill_month && num(l.units_consumed) && !rows.some((h) => h.month === l.bill_month)) rows.push({ month: l.bill_month, units: l.units_consumed });
    rows.sort((a, b) => a.month.localeCompare(b.month));
    const parts = [];
    if (num(s.change_vs_previous_month_pct)) parts.push(`${s.change_vs_previous_month_pct >= 0 ? "Up" : "Down"} ${Math.abs(s.change_vs_previous_month_pct).toFixed(1)}% on last month.`);
    parts.push("The highlighted bar is this bill's month; the dashed line is your average before it.");
    $("#usage-hint").textContent = parts.join(" ");

    if (rows.length < 2) {
      $("#usage-chart").innerHTML = `<p class="empty">This bill does not print a usage history.</p>`;
    } else {
      const W = 760, H = 270, padL = 64, padB = 34, padT = 22;
      const vals = rows.map((d) => d.units);
      const max = Math.max(...vals, 1), min = Math.min(...vals, 0);
      const span = max - min || 1;
      const y = (v) => padT + (H - padT - padB) * (1 - (v - min) / span);
      const bw = (W - padL - 10) / rows.length;
      const prev = rows.filter((d) => d.month !== l.bill_month).map((d) => d.units);
      const avg = prev.length ? prev.reduce((a, b) => a + b, 0) / prev.length : null;
      const bars = rows.map((d, i) => {
        const x = padL + i * bw + bw * 0.16, w = bw * 0.68;
        const cur = d.month === l.bill_month;
        const top = y(d.units), y0 = Math.min(top, y(0)), h = Math.max(Math.abs(y(0) - top), 1);
        return `<g><title>${monthText(d.month)}: ${fmt(d.units)} units</title>
          <rect x="${x}" y="${y0}" width="${w}" height="${h}" rx="3" fill="${cur ? "var(--mark)" : "var(--bar)"}" ${cur ? 'stroke="var(--ink)" stroke-width="1.5"' : ""}/>
          <text x="${x + w / 2}" y="${d.units >= 0 ? y0 - 6 : y0 + h + 14}" text-anchor="middle" font-size="11" fill="var(--ink)" font-weight="${cur ? 800 : 500}">${fmt(d.units)}</text>
          <text x="${x + w / 2}" y="${H - 11}" text-anchor="middle" font-size="11" fill="var(--muted)" font-weight="${cur ? 800 : 400}">${monthText(d.month, true)}</text></g>`;
      }).join("");
      const avgLine = num(avg) ? `<line x1="${padL}" x2="${W - 6}" y1="${y(avg)}" y2="${y(avg)}" stroke="var(--purple)" stroke-dasharray="6 4" stroke-width="1.6"/>
        <text x="${padL - 8}" y="${y(avg) + 4}" text-anchor="end" font-size="11" font-weight="800" fill="var(--purple)">avg ${fmt(Math.round(avg))}</text>` : "";
      const zero = min < 0 ? `<line x1="${padL}" x2="${W - 6}" y1="${y(0)}" y2="${y(0)}" stroke="var(--line-strong)"/>` : "";
      $("#usage-chart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Monthly units used">${zero}${bars}${avgLine}</svg>`;
    }
    const n = (r.extras && r.extras.notices) || [];
    $("#notices").innerHTML = n.map((t) => `<li>${esc(t)}</li>`).join("");
  }

  function renderWhatIf(r) {
    const l = r.level1;
    const block = $("#whatif-block");
    const energy = (l.charges || []).filter((c) => c.type === "energy").reduce((s, c) => s + c.amount, 0);
    const units = l.units_consumed;
    if (!(energy > 0) || !(units > 0)) { block.hidden = true; return; }
    block.hidden = false;
    const rate = energy / units;
    const taxRatio = num(l.total_taxes) && num(l.total_charges) && l.total_charges > 0 ? l.total_taxes / l.total_charges : 0;
    const update = () => {
      const pct = Number($("#whatif").value);
      const saved = Math.round(units * pct / 100);
      const money = Math.round(saved * rate * (1 + taxRatio));
      $("#whatif-out").innerHTML = pct === 0 ? `<p>Move the slider to see how much you could save.</p>`
        : `<span class="big">${pkr(money)}</span><p>a month by using <b>${pct}% fewer units</b> (${saved} units).</p>
           <span class="hint">Estimate: ${saved} units × PKR ${rate.toFixed(2)}, this bill's average energy rate${taxRatio ? `, plus taxes in the same ratio (${(taxRatio * 100).toFixed(1)}%)` : ""}. Slab changes are not included.</span>`;
    };
    $("#whatif").oninput = update;
    update();
  }

  // ---------------- audit ----------------
  function renderAudit(r) {
    const score = r.score ?? 0;
    const cls = score >= 85 ? "good" : score >= 60 ? "mid" : "bad";
    const pill = $("#audit-pill");
    pill.textContent = `${score}%`;
    pill.className = `count ${cls}`;
    const icons = { pass: "✓", warn: "!", fail: "×", skip: "–" };
    $("#audit-head").innerHTML = `${ring(score / 100, `${score}%`, "checks", cls === "good" ? "" : cls === "mid" ? "soon" : "late")}
      <div><strong>${score >= 85 ? "The numbers on this bill add up." : score >= 60 ? "Mostly consistent, with a few things to look at." : "Several values did not add up."}</strong>
      <span class="hint">${r.verified ? "A second, targeted re-read was done. " : ""}${r.from_cache ? "Loaded from a saved result. " : ""}${num(r.seconds) ? `Read in ${r.seconds}s.` : ""}</span></div>`;
    $("#checks").innerHTML = (r.checks || []).map((c) => `
      <li class="${c.status}"><span class="ico" aria-label="${c.status}">${icons[c.status]}</span>
      <div><strong>${esc(c.label)}</strong><span>${esc(c.detail)}</span></div></li>`).join("");
  }

  // ---------------- data ----------------
  const FIELD_LABELS = [
    ["provider", "Provider"], ["tariff", "Tariff"], ["sanctioned_load_kw", "Sanctioned load (kW)"], ["bill_month", "Bill month"],
    ["reading_date", "Reading date"], ["issue_date", "Issue date"], ["due_date", "Due date"], ["previous_reading", "Previous reading"],
    ["current_reading", "Current reading"], ["units_consumed", "Units consumed"], ["total_charges", "Total charges"],
    ["total_taxes", "Total taxes"], ["current_bill", "Current bill"], ["arrears", "Arrears"],
    ["payable_within_due_date", "Payable within due date"], ["payable_after_due_date", "Payable after due date"],
  ];
  const cell = (v) => (v === null || v === undefined ? `<span class="null">null</span>` : esc(typeof v === "number" ? fmt(v) : v));
  function renderFields(r) {
    const l = r.level1;
    const main = FIELD_LABELS.map(([k, label]) => `<tr><th>${label}</th><td class="${typeof l[k] === "number" ? "num" : ""}">${cell(l[k])}</td></tr>`).join("");
    const items = (list) => list.length ? list.map((i) => `<tr><th>${esc(i.label || "—")}</th><td><span class="type-tag">${esc(i.type)}</span></td><td class="num">${fmt(i.amount)}</td></tr>`).join("")
      : `<tr><td colspan="3" class="null">[] empty list</td></tr>`;
    $("#fields-table").innerHTML = `
      <table class="ftable"><caption>Bill details</caption>${main}</table>
      <table class="ftable"><caption>Charges</caption>${items(l.charges || [])}</table>
      <table class="ftable"><caption>Taxes</caption>${items(l.taxes || [])}</table>`;
    $("#raw-json").textContent = JSON.stringify(r.submission, null, 2);
  }
  $("#copy-json").addEventListener("click", async () => {
    try { await navigator.clipboard.writeText(JSON.stringify(state.result.submission, null, 2)); toast("JSON copied"); }
    catch { toast("Copy is blocked by the browser"); }
  });
  $("#download-json").addEventListener("click", () => {
    const blob = new Blob([JSON.stringify(state.result.submission, null, 2)], { type: "application/json" });
    Object.assign(document.createElement("a"), { href: URL.createObjectURL(blob), download: `${state.result.name || "bill"}.json` }).click();
  });
  $("#toggle-raw").addEventListener("click", (e) => {
    const show = $("#raw-json").hidden;
    $("#raw-json").hidden = !show;
    $("#fields-table").hidden = show;
    e.currentTarget.setAttribute("aria-pressed", String(show));
    e.currentTarget.textContent = show ? "Show table" : "Show raw JSON";
  });

  // ---------------- tabs ----------------
  function selectTab(name) {
    $$(".tab").forEach((t) => { const on = t.dataset.tab === name; t.classList.toggle("is-active", on); t.setAttribute("aria-selected", String(on)); });
    $$(".panel").forEach((p) => (p.hidden = p.dataset.panel !== name));
  }
  $$(".tab").forEach((t) => t.addEventListener("click", () => selectTab(t.dataset.tab)));
  document.addEventListener("click", (e) => {
    const g = e.target.closest("[data-goto]");
    if (g) { selectTab(g.dataset.goto); $("#result").scrollIntoView({ behavior: "smooth", block: "start" }); }
  });

  // ---------------- plain-language summary ----------------
  function renderSummaryCta() {
    const box = $("#summary");
    box.removeAttribute("dir");
    box.innerHTML = `<div class="summary-cta"><button class="primary" id="summary-btn">Explain this bill</button>
      <p>A short explanation in simple words. Switch to اردو for Urdu.</p></div>`;
  }
  async function loadSummary() {
    const box = $("#summary");
    const lang = state.lang;
    if (state.summaries[lang]) return paintSummary(state.summaries[lang], lang);
    box.removeAttribute("dir");
    box.innerHTML = `<p class="empty">${lang === "Urdu" ? "Writing the explanation in Urdu…" : "Writing a plain-language explanation…"}</p>`;
    try {
      const s = await postJSON("/api/summary", { session_id: state.sid, language: lang });
      state.summaries[lang] = s;
      paintSummary(s, lang);
    } catch (err) {
      box.innerHTML = `<p class="empty">${esc(err.message)}</p>`;
    }
  }
  function paintSummary(s, lang) {
    const box = $("#summary");
    box.setAttribute("dir", lang === "Urdu" ? "rtl" : "ltr");
    box.setAttribute("lang", lang === "Urdu" ? "ur" : "en");
    box.innerHTML = `<h4>${esc(s.headline)}</h4><ul>${(s.points || []).map((p) => `<li>${esc(p)}</li>`).join("")}</ul>`;
  }
  $("#summary").addEventListener("click", (e) => { if (e.target.id === "summary-btn") loadSummary(); });
  $$(".lang-btn").forEach((b) => b.addEventListener("click", () => {
    $$(".lang-btn").forEach((x) => x.classList.toggle("is-active", x === b));
    state.lang = b.dataset.lang;
    if (state.sid) loadSummary();
  }));

  // ---------------- ask ----------------
  async function ask(question) {
    question = question.trim();
    if (!question || !state.sid) return;
    const chat = $("#chat");
    chat.insertAdjacentHTML("beforeend", `<div class="msg q">${esc(question)}</div>`);
    const pending = document.createElement("div");
    pending.className = "msg a pending";
    pending.textContent = "Working it out from your bill";
    chat.appendChild(pending);
    pending.scrollIntoView({ behavior: "smooth", block: "end" });
    try {
      const res = await postJSON("/api/ask", { session_id: state.sid, question });
      pending.classList.remove("pending");
      const calcs = (res.calculations || []).filter((c) => c.value !== null && c.value !== undefined);
      pending.innerHTML = `${esc(res.answer)}${calcs.length ? `
        <details><summary>Show the math</summary>
        ${calcs.map((c) => `<div><code>${esc(c.expr)}</code> = <b>${esc(Array.isArray(c.value) ? c.value.join(", ") : c.value)}</b>${c.meaning ? ` (${esc(c.meaning)})` : ""}</div>`).join("")}
        <div>Calculated with Python, not by the AI model.</div></details>` : ""}`;
    } catch (err) {
      pending.classList.remove("pending");
      pending.textContent = err.message;
    }
  }
  $("#ask-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const input = $("#ask-input");
    ask(input.value);
    input.value = "";
  });
  $("#chips").addEventListener("click", (e) => { if (e.target.tagName === "BUTTON") ask(e.target.textContent); });
  $("#mic").addEventListener("click", () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SR) return;
    const rec = new SR();
    rec.lang = state.lang === "Urdu" ? "ur-PK" : "en-US";
    rec.interimResults = false;
    const mic = $("#mic");
    mic.classList.add("is-listening");
    rec.onresult = (ev) => { $("#ask-input").value = ev.results[0][0].transcript; };
    rec.onerror = () => toast("Could not hear that. Try again or type the question.");
    rec.onend = () => mic.classList.remove("is-listening");
    rec.start();
  });

  // ---------------- batch ----------------
  async function loadPresets() {
    try {
      const presets = await api("/api/batch/presets");
      $("#presets").innerHTML = presets.map((p) => `
        <button type="button" class="preset" data-bills="${esc(p.bills_dir)}" data-csv="${esc(p.csv_dir)}" data-out="${esc(p.out_dir)}">
          <b>${esc(p.label)}</b><span>${esc(p.bills_dir)} + ${esc(p.csv_dir)}</span>
          <span class="state ${p.ready ? "ready" : "missing"}">${p.ready ? "✓ Ready" : p.id === "test" ? "Add the test folder after 12:30" : "Not found"}</span>
        </button>`).join("");
      const ready = presets.find((p) => p.ready && p.id === "test") || presets.find((p) => p.ready);
      if (ready) applyPreset($(`.preset[data-bills="${ready.bills_dir}"]`));
    } catch { /* presets optional */ }
  }
  function applyPreset(btn) {
    if (!btn) return;
    $$(".preset").forEach((p) => p.classList.toggle("is-active", p === btn));
    const f = $("#batch-form");
    f.bills_dir.value = btn.dataset.bills;
    f.csv_dir.value = btn.dataset.csv;
    f.out_dir.value = btn.dataset.out;
  }
  $("#presets").addEventListener("click", (e) => applyPreset(e.target.closest(".preset")));

  let poll = null;
  $("#batch-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const data = Object.fromEntries(new FormData(e.target));
    if (!data.csv_dir) delete data.csv_dir;
    $("#batch-run").disabled = true;
    $("#batch-progress").hidden = false;
    $("#batch-done").hidden = true;
    $("#batch-list").innerHTML = "";
    $("#batch-bar").style.width = "0";
    $("#batch-status").textContent = "Starting…";
    try {
      await postJSON("/api/batch", data);
      clearInterval(poll);
      poll = setInterval(pollBatch, 1200);
    } catch (err) {
      $("#batch-status").textContent = err.message;
      $("#batch-run").disabled = false;
    }
  });

  async function pollBatch() {
    let s;
    try { s = await api("/api/batch/status"); } catch { return; }
    const start = s.events.find((e) => e.event === "start");
    const bills = {};
    s.events.forEach((e) => {
      if (!e.bill_id) return;
      const b = (bills[e.bill_id] ||= { l1: false, l2: false, error: null, score: null });
      if (e.event === "extracted") { b.l1 = true; b.error = e.error; b.score = e.score; }
      if (e.event === "answered") b.l2 = true;
    });
    const total = start ? start.bills : 0;
    const done = Object.values(bills).filter((b) => b.l2).length;
    $("#batch-bar").style.width = total ? `${(done / total) * 100}%` : "0";
    $("#batch-status").textContent = start ? `${done} of ${total} bills finished` : "Starting…";
    $("#batch-list").innerHTML = Object.entries(bills).map(([id, b]) => {
      const cls = b.error ? "err" : b.l2 ? "done" : "";
      const label = b.error ? "Error" : b.l2 ? `✓ Done, check ${b.score ?? 0}%` : b.l1 ? "Answering…" : "Reading…";
      return `<li class="${cls}"><span>${esc(id)}</span><span class="state">${label}</span></li>`;
    }).join("");
    const err = s.events.find((e) => e.event === "error");
    if (err) $("#batch-status").textContent = `Stopped: ${err.message}`;
    if (!s.running && (s.summary || err)) {
      clearInterval(poll);
      $("#batch-run").disabled = false;
      if (s.summary) {
        $("#batch-done").hidden = false;
        $("#batch-problems").innerHTML = s.problems.length
          ? `<div class="bad-box"><strong>Fix before submitting:</strong><br>${s.problems.map(esc).join("<br>")}</div>`
          : `<div class="ok-box">✓ Both CSV files are complete and valid. Average bill check: ${s.summary.avg_audit_score}%.</div>`;
        $("#batch-status").textContent = `Finished ${s.summary.bills} bills and ${s.summary.answers} answers.`;
      }
    }
  }

  init();
})();
