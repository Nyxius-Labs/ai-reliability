/* AI Reliability page: draws every chart from data.json (built by monitor/build.py in
   Nyxius-Labs/ai-outages). Plain JS and inline SVG, no libraries. Repo: Nyxius-Labs/ai-reliability. */
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const INK = "#ffffff", MUTED = "#8c8c8c", GRID = "#3a3a3a", RULE = "#262626";
  // Impact is ordered, so it uses one grey ramp: brighter = more severe.
  const IMP = [
    { k: "critical", label: "Critical", fill: "#ffffff" },
    { k: "major", label: "Major", fill: "#b5b5b5" },
    { k: "minor", label: "Minor", fill: "#6b6b6b" },
    { k: "none", label: "None", fill: "#3a3a3a" },
    { k: "unknown", label: "Not published", fill: "url(#hatch)" },
  ];
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  let D = null, view = "api";
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function el(tag, attrs = {}, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  }
  function svg(w, h, label) {
    const s = el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": label, "font-family": "Source Serif 4, Georgia, serif" });
    const defs = el("defs", {}, s);
    const p = el("pattern", { id: "hatch", width: 4, height: 4, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    el("rect", { width: 4, height: 4, fill: "#000" }, p);
    el("line", { x1: 0, y1: 0, x2: 0, y2: 4, stroke: MUTED, "stroke-width": 1.5 }, p);
    return s;
  }
  function text(parent, x, y, str, o = {}) {
    const t = el("text", { x, y, "font-size": o.size || 12, fill: o.fill || MUTED, "text-anchor": o.anchor || "start" }, parent);
    t.textContent = str;
    return t;
  }
  const fmtMonth = (m) => { const [y, mo] = m.split("-"); return `${MON[+mo - 1]} ${y}`; };
  const fmtDate = (s) => { if (!s) return ""; const d = new Date(s); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  function fmtDur(h) {
    if (h == null) return "open";
    if (h === 0) return "no duration posted";
    if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
    if (h < 48) return `${h.toFixed(h < 10 ? 1 : 0)} h`;
    return `${(h / 24).toFixed(1)} days`;
  }
  const pct = (x) => (x == null ? "n/a" : x === 0 ? "0%" : x < 0.001 ? "<0.1%" : `${(100 * x).toFixed(1)}%`);
  const num = (x) => (x == null ? "n/a" : x.toLocaleString("en-US"));

  // ---------------------------------------------------------------- tooltip
  const tip = $("tip");
  function showTip(evt, html) {
    tip.innerHTML = html; tip.style.display = "block";
    const r = tip.getBoundingClientRect();
    let x = evt.clientX + 14, y = evt.clientY + 14;
    if (x + r.width > innerWidth - 8) x = evt.clientX - r.width - 14;
    if (y + r.height > innerHeight - 8) y = evt.clientY - r.height - 14;
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  const hideTip = () => { tip.style.display = "none"; };
  function hover(node, html) {
    node.addEventListener("mousemove", (e) => showTip(e, html));
    node.addEventListener("mouseleave", hideTip);
    node.style.cursor = "default";
  }

  const providers = () => D.providers.slice().sort((a, b) => a.name.localeCompare(b.name));
  const V = () => D.views[view];

  // ---------------------------------------------------------------- league table
  let sortKey = "name", sortDir = 1;
  function league() {
    const cols = [
      { k: "name", t: "Status page" },
      { k: "n", t: "Incidents", num: true },
      { k: "n_mc", t: "Major or critical", num: true },
      { k: "hours", t: "Hours open", num: true },
      { k: "share_mc", t: "Share of hours with major or critical open", num: true },
      { k: "ttr_median", t: "Median time to resolve", num: true },
    ];
    const rows = providers().map((p) => ({ p, s: V().last90[p.id] }));
    const val = (r, k) => (k === "name" ? r.p.name : r.s ? r.s[k] : null);
    rows.sort((a, b) => {
      const x = val(a, sortKey), y = val(b, sortKey);
      if (x == null) return 1; if (y == null) return -1;
      return (typeof x === "string" ? x.localeCompare(y) : x - y) * sortDir;
    });
    const t = $("league");
    t.innerHTML = "<thead><tr>" + cols.map((c) => `<th class="${c.num ? "num" : ""}" data-k="${c.k}" aria-sort="${sortKey === c.k ? (sortDir > 0 ? "ascending" : "descending") : "none"}">${c.t}</th>`).join("") + "</tr></thead>";
    const tb = document.createElement("tbody");
    const notes = [];
    for (const { p, s } of rows) {
      const tr = document.createElement("tr");
      if (!s) {
        tr.innerHTML = `<td class="prov">${esc(p.name)}</td><td class="num dim" colspan="5">no data for this window</td>`;
      } else {
        const sevOk = s.severity_known && p.id !== "openrouter";
        const short = s.window_days < 89 ? "*" : "";
        if (short) notes.push(`${p.name}: since ${fmtDate(s.window_start)}`);
        tr.innerHTML = `<td class="prov">${esc(p.name)}${short}</td>` +
          `<td class="num">${num(s.n)}</td>` +
          `<td class="num ${sevOk ? "" : "dim"}">${sevOk ? num(s.n_mc) : "n/a"}</td>` +
          `<td class="num">${num(Math.round(s.hours))}</td>` +
          `<td class="num ${sevOk ? "" : "dim"}">${sevOk ? pct(s.share_mc) : "n/a"}</td>` +
          `<td class="num">${s.ttr_median == null ? "n/a" : fmtDur(s.ttr_median)}</td>`;
      }
      tb.appendChild(tr);
    }
    t.appendChild(tb);
    t.querySelectorAll("th").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.k; sortDir = sortKey === k ? -sortDir : (k === "name" ? 1 : -1); sortKey = k; league();
    }));
    $("leaguenote").textContent = (notes.length ? "* Coverage shorter than 90 days: " + notes.join("; ") + ". " : "") +
      "n/a: the page publishes no severity (OpenRouter), or there were no resolved incidents.";
  }

  // ---------------------------------------------------------------- small multiples
  function legend(id, items) {
    $(id).innerHTML = items.map((i) => `<span><i style="background:${i.css}"></i>${i.label}</span>`).join("");
  }
  const HATCH_CSS = `repeating-linear-gradient(45deg, ${MUTED} 0 1.5px, #000 1.5px 4px)`;

  function multiples(kind) {
    const box = $(kind === "n" ? "mult-n" : "mult-h");
    box.innerHTML = "";
    const months = D.months;
    const W = 260, H = 118, L = 30, R = 6, T = 10, B = 22;
    const pw = W - L - R, ph = H - T - B, bw = pw / months.length;
    let max = 0;
    const series = {};
    for (const p of providers()) {
      const m = V().monthly[p.id];
      const tot = months.map((_, i) => kind === "n"
        ? (m.covered[i] == null ? null : IMP.reduce((a, c) => a + (m[c.k][i] || 0), 0))
        : m.hours[i]);
      series[p.id] = tot;
      for (const v of tot) if (v != null) max = Math.max(max, v);
    }
    const nice = (x) => { if (x <= 5) return 5; const e = Math.pow(10, Math.floor(Math.log10(x))); for (const f of [1, 2, 2.5, 5, 10]) if (f * e >= x) return f * e; return x; };
    max = nice(max || 1);
    const y = (v) => T + ph - (v / max) * ph;
    for (const p of providers()) {
      const m = V().monthly[p.id];
      const fig = document.createElement("figure");
      const last12 = series[p.id].slice(-12);
      const has = last12.filter((v) => v != null);
      const sum = has.reduce((a, b) => a + b, 0);
      fig.innerHTML = `<p class="mt">${esc(p.name)}</p><p class="ms">${has.length ? (kind === "n" ? `${num(sum)} incidents` : `${num(Math.round(sum))} hours`) + (has.length < 12 ? ` in ${has.length} months with data` : " in the last 12 months") : "no data"}</p>`;
      const s = svg(W, H, `${p.name}: ${kind === "n" ? "incidents" : "hours with an open incident"} per month`);
      for (const g of [0, max / 2, max]) {
        el("line", { x1: L, x2: W - R, y1: y(g), y2: y(g), stroke: g === 0 ? GRID : RULE, "stroke-width": 1 }, s);
        text(s, L - 5, y(g) + 4, String(g), { anchor: "end", size: 11 });
      }
      months.forEach((mo, i) => {
        const x = L + i * bw + 1, w = Math.max(1, bw - 2);
        if (mo.endsWith("-01") || i === 0) text(s, x, H - 6, i === 0 && !mo.endsWith("-01") ? MON[+mo.slice(5) - 1] + " " + mo.slice(2, 4) : mo.slice(0, 4), { size: 10.5 });
        if (m.covered[i] == null) {
          el("line", { x1: x, x2: x + w, y1: y(0) - 1, y2: y(0) - 1, stroke: GRID, "stroke-dasharray": "1 2" }, s);
          const hit = el("rect", { x: L + i * bw, y: T, width: bw, height: ph, fill: "transparent" }, s);
          hover(hit, `<b>${fmtMonth(mo)}</b><br><span class="m">before this page's coverage starts</span>`);
          return;
        }
        let yy = y(0);
        const parts = kind === "n"
          ? IMP.slice().reverse().map((c) => ({ v: m[c.k][i] || 0, fill: c.fill, label: c.label }))
          : [{ v: Math.max(0, (m.hours[i] || 0) - (m.hours_mc[i] || 0)), fill: "#6b6b6b", label: "Other" }, { v: m.hours_mc[i] || 0, fill: INK, label: "Major or critical" }];
        for (const pt of parts) {
          if (!pt.v) continue;
          const hgt = (pt.v / max) * ph;
          el("rect", { x, y: yy - hgt, width: w, height: Math.max(hgt - (hgt > 3 ? 1 : 0), 0.8), fill: pt.fill }, s);
          yy -= hgt;
        }
        const hit = el("rect", { x: L + i * bw, y: T, width: bw, height: ph, fill: "transparent" }, s);
        const html = kind === "n"
          ? `<b>${esc(p.name)}, ${fmtMonth(mo)}</b><br>${IMP.filter((c) => m[c.k][i]).map((c) => `${c.label}: ${m[c.k][i]}`).join("<br>") || "No incidents"}` + (m.covered[i] < 1 ? `<br><span class="m">coverage starts during this month</span>` : "")
          : `<b>${esc(p.name)}, ${fmtMonth(mo)}</b><br>${(m.hours[i] || 0).toFixed(1)} hours with an incident open<br>${(m.hours_mc[i] || 0).toFixed(1)} with a major or critical one`;
        hover(hit, html);
      });
      fig.appendChild(s);
      box.appendChild(fig);
    }
  }

  // ---------------------------------------------------------------- time to resolve
  function ttr() {
    const ps = providers().filter((p) => V().last365[p.id] && V().last365[p.id].ttr_median != null);
    const W = 760, rowH = 30, L = 150, R = 110, T = 16, B = 40, H = T + B + rowH * ps.length;
    const s = svg(W, H, "Time to resolve by status page, median and interquartile range");
    const lo = Math.log(0.1), hi = Math.log(200);
    const x = (h) => L + (Math.log(Math.max(0.1, Math.min(200, h))) - lo) / (hi - lo) * (W - L - R);
    for (const [v, lab] of [[0.25, "15 min"], [1, "1 h"], [4, "4 h"], [24, "1 day"], [96, "4 days"]]) {
      el("line", { x1: x(v), x2: x(v), y1: T - 6, y2: H - B + 4, stroke: RULE }, s);
      text(s, x(v), H - B + 20, lab, { anchor: "middle" });
    }
    text(s, L + (W - L - R) / 2, H - 6, "Hours from posted start to resolution (log scale)", { anchor: "middle", size: 13 });
    ps.forEach((p, i) => {
      const st = V().last365[p.id], cy = T + i * rowH + rowH / 2;
      text(s, L - 12, cy + 4, p.name, { anchor: "end", fill: INK, size: 13 });
      el("line", { x1: x(st.ttr_q1), x2: x(st.ttr_q3), y1: cy, y2: cy, stroke: MUTED, "stroke-width": 2 }, s);
      el("circle", { cx: x(st.ttr_median), cy, r: 4.5, fill: INK, stroke: "#000", "stroke-width": 2 }, s);
      text(s, W - R + 12, cy + 4, `${fmtDur(st.ttr_median)} (n = ${st.n_resolved})`, { size: 12 });
      const hit = el("rect", { x: 0, y: cy - rowH / 2, width: W, height: rowH, fill: "transparent" }, s);
      hover(hit, `<b>${esc(p.name)}</b>, last 12 months<br>Median ${fmtDur(st.ttr_median)}<br>Middle half ${fmtDur(st.ttr_q1)} to ${fmtDur(st.ttr_q3)}<br>Longest ${fmtDur(st.longest)}<br><span class="m">${st.n_resolved} resolved incidents</span>`);
    });
    $("ttr").innerHTML = ""; $("ttr").appendChild(s);
    const cap = document.createElement("figcaption");
    cap.textContent = "Pages with no resolved incidents in the window are left out. Providers differ in when they open and close incidents, so these are posted durations, not measured outage lengths.";
    $("ttr").appendChild(cap);
  }

  // ---------------------------------------------------------------- heatmap
  function heat() {
    const sel = $("heatsel");
    if (!sel.options.length) {
      sel.innerHTML = `<option value="_all">All pages</option>` + providers().map((p) => `<option value="${p.id}">${esc(p.name)}</option>`).join("");
      sel.addEventListener("change", heat);
    }
    const id = sel.value || "_all";
    const h = V().heat[id];
    const W = 760, L = 44, T = 10, cw = (W - L - 8) / 24, ch = 26, H = T + ch * 7 + 34;
    const s = svg(W, H, "Incident starts by day of week and hour, UTC");
    let max = 0; h.forEach((r) => r.forEach((v) => { max = Math.max(max, v); }));
    const shade = (v) => { if (!v) return "#0d0d0d"; const t = Math.sqrt(v / max); const g = Math.round(40 + t * 215); return `rgb(${g},${g},${g})`; };
    h.forEach((row, d) => {
      text(s, L - 8, T + d * ch + ch / 2 + 4, DAYS[d], { anchor: "end" });
      row.forEach((v, hr) => {
        const r = el("rect", { x: L + hr * cw + 1, y: T + d * ch + 1, width: cw - 2, height: ch - 2, fill: shade(v), rx: 1 }, s);
        hover(r, `<b>${DAYS[d]} ${String(hr).padStart(2, "0")}:00 to ${String(hr + 1).padStart(2, "0")}:00 UTC</b><br>${v} incident${v === 1 ? "" : "s"} started`);
      });
    });
    for (let hr = 0; hr < 24; hr += 3) text(s, L + hr * cw + cw / 2, T + 7 * ch + 18, String(hr).padStart(2, "0"), { anchor: "middle" });
    $("heat").innerHTML = ""; $("heat").appendChild(s);
    const total = h.flat().reduce((a, b) => a + b, 0);
    const cap = document.createElement("figcaption");
    cap.textContent = `${total} incident starts. Brighter cells have more. Start times are when the provider posted or backdated the start, which can be after users first saw errors.`;
    $("heat").appendChild(cap);
  }

  // ---------------------------------------------------------------- paper panel
  function cost() {
    const P = D.paper.values, live = D.paper.live || {};
    const v = (k) => P[k].value;
    $("cost").innerHTML = `
      <p class="note" style="margin-top:0">Estimates from our paper <a href="https://github.com/Nyxius-Labs/ai-outages">When the Model Goes Down</a>, for Claude only. They come from public GitHub activity around Claude's own incidents and do not carry over to other providers.</p>
      <div class="grid">
        <div><p class="big">about 11%</p><p class="lbl">less code pushed by heavy Claude Code users during major or critical incidents affecting the API or Claude Code, relative to developers who use no AI tools (${v("effCHeavy")} log points, p = ${v("pCHeavy")}). Pre-registered test, ${v("cIncidents")} incidents, October 2025 to August 2026.</p></div>
        <div><p class="big">no catch-up</p><p class="lbl">in the three hours after an incident (+${v("effCPost")} log points, p = ${v("pCPost").toFixed(2)}). Users of other AI tools show no drop (+${v("effCOther")}, adjusted p = ${v("holmCOther").toFixed(2)}).</p></div>
        <div><p class="big">~${v("lostPerHour")}</p><p class="lbl">public Claude-tagged commits lost per fully covered incident hour in 2025, when they averaged ${v("meanTagged")} an hour. In the incident hour, tagged commits fell ${Math.abs(v("evZero"))}%.</p></div>
        <div><p class="big">${live.hours_mc == null ? "n/a" : Math.round(live.hours_mc)} h</p><p class="lbl">with a major or critical Claude incident affecting the API or Claude Code open in the last 365 days, from the data on this page (${live.n_mc ?? "n/a"} incidents). This is the kind of incident the paper studies.</p></div>
      </div>
      <p class="note">The per-hour figure is from June to September 2025 (${num(v("lostTotal"))} tagged commits over four months, ${v("lostShareTotal")}% of the total) and cannot be updated: GitHub stopped publishing commit messages in October 2025. Public repositories are a small part of AI-assisted work, so these numbers are a floor, not the full cost. The <a href="https://github.com/Nyxius-Labs/ai-outages">paper and code</a> are public.</p>`;
  }

  // ---------------------------------------------------------------- recent, sources
  function recent() {
    const names = Object.fromEntries(D.providers.map((p) => [p.id, p.name]));
    $("recent").innerHTML = V().recent.slice(0, 15).map((r) =>
      `<li><span class="when">${fmtDate(r.s)}</span><span class="who">${esc(names[r.p])}</span>` +
      `<span><a href="${esc(r.u)}">${esc(r.t)}</a><span class="imp ${r.i}">${r.i === "unknown" ? "severity n/a" : r.i}</span> <span class="note mono">${fmtDur(r.d)}</span></span></li>`).join("");
  }
  function ago(iso) {
    const h = (new Date(D.generated) - new Date(iso)) / 3.6e6;
    if (h < 1) return `${Math.max(1, Math.round(h * 60))} min ago`;
    if (h < 48) return `${Math.round(h)} h ago`;
    const d = h / 24;
    return d < 60 ? `${Math.round(d)} days ago` : `${Math.round(d / 30.4)} months ago`;
  }
  function nowCards() {
    const L = V().latest || {};
    $("nowgrid").innerHTML = providers().map((p) => {
      const x = L[p.id] || { open: [], last: null };
      const open = x.open.length > 0;
      const state = open ? `${x.open.length} open incident${x.open.length > 1 ? "s" : ""}` : (p.ok === false ? "feed unavailable, stored data" : "no open incident");
      const show = open ? x.open[0] : x.last;
      const line = show
        ? `${open ? "" : `Last: ${ago(show.s)}`}${open ? `Since ${ago(show.s)}` : ""}<span class="imp ${show.i}">${show.i === "unknown" ? "severity n/a" : show.i}</span><br><a href="${esc(show.u)}">${esc(show.t)}</a>`
        : "No incidents in the data";
      return `<div class="card${open ? " open" : ""}"><div class="top"><span class="st" aria-hidden="true"></span>${esc(p.name)}</div><div class="state">${state}</div><div class="last">${line}</div></div>`;
    }).join("");
  }
  function sourcesTable() {
    $("srctable").innerHTML = "<thead><tr><th>Page</th><th>Severity</th><th>API or coding product</th><th>Coverage from</th></tr></thead><tbody>" +
      providers().map((p) => `<tr><td class="prov"><a href="${esc(p.url)}">${esc(p.name)}</a><br><span class="note">${esc(p.product)}</span>${p.ok === false ? `<br><span class="err">last fetch failed; showing stored data</span>` : ""}</td><td>${esc(p.definition)}</td><td>${esc(p.api_rule)}</td><td class="num">${fmtDate(p.coverage_start)}</td></tr>`).join("") + "</tbody>";
    $("missing").innerHTML = D.missing.map((m) => `<li><a href="${esc(m.url)}">${esc(m.name)}</a>: ${esc(m.reason)}</li>`).join("");
  }

  function drawView() {
    $("viewnote").textContent = view === "api"
      ? "Incidents that affect the provider's API or coding product (for example the Claude API and Claude Code, the OpenAI API and Codex, GitHub Copilot). The rule for each page is listed under Sources."
      : "Every incident on each page, including chat apps and websites. GitHub and Google Cloud are limited to their AI products.";
    nowCards(); league(); multiples("n"); multiples("h"); ttr(); heat(); recent();
  }

  function init(data) {
    D = data;
    const g = new Date(D.generated);
    $("updated").textContent = `Updated ${fmtDate(D.generated)}, ${String(g.getUTCHours()).padStart(2, "0")}:${String(g.getUTCMinutes()).padStart(2, "0")} UTC · ${num(D.n_incidents)} incidents from ${D.providers.length} status pages`;
    document.querySelectorAll(".capH").forEach((e) => { e.textContent = D.cap_hours; });
    $("ncapped").textContent = D.n_capped;
    $("nzero").textContent = D.n_zero ?? 0;
    legend("legend-n", IMP.map((c) => ({ label: c.label, css: c.k === "unknown" ? HATCH_CSS : c.fill })));
    legend("legend-h", [{ label: "Major or critical open", css: INK }, { label: "Only minor, none or unpublished severity open", css: "#6b6b6b" }]);
    document.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
      view = b.dataset.view;
      document.querySelectorAll("[data-view]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      drawView();
    }));
    cost(); sourcesTable(); drawView();
  }

  fetch("data.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(init)
    .catch((e) => { $("updated").textContent = `Could not load data.json (${e.message}).`; });
})();
