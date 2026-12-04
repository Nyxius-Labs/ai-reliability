/* AI Reliability dashboard: draws every panel from data.json (built hourly by monitor/build.py).
   Plain JS and inline SVG, no libraries. Repo: Nyxius-Labs/ai-reliability. */
(() => {
  const NS = "http://www.w3.org/2000/svg";
  const INK = "#f2f2f2", MUTED = "#8c8c8c", RULE = "#1c1c1c";
  // Impact is ordered, so it uses one grey ramp: brighter = more severe.
  const SEVF = ["#161616", "#3f3f3f", "#7a7a7a", "#c4c4c4", "#ffffff"];
  const SEVN = ["no incident", "no impact posted", "minor", "major", "critical"];
  const MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let D = null, view = "api", measure = "n", sortKey = "n", sortDir = -1;
  const $ = (id) => document.getElementById(id);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const providers = () => D.providers.slice().sort((a, b) => a.name.localeCompare(b.name));
  const V = () => D.views[view];

  // ------------------------------------------------------------ helpers
  function el(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  }
  function svg(w, h, label) {
    return el("svg", { viewBox: `0 0 ${w} ${h}`, role: "img", "aria-label": label, "font-family": "JetBrains Mono, ui-monospace, monospace" });
  }
  function text(parent, x, y, str, o) {
    o = o || {};
    const t = el("text", { x, y, "font-size": o.size || 11, fill: o.fill || MUTED, "text-anchor": o.anchor || "start" }, parent);
    if (o.serif) t.setAttribute("font-family", "Source Serif 4, Georgia, serif");
    t.textContent = str;
    return t;
  }
  const fmtDate = (s) => { if (!s) return ""; const d = new Date(s); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  const fmtShort = (s) => { const d = new Date(s); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`; };
  const fmtMonth = (m) => { const [y, mo] = m.split("-"); return `${MON[+mo - 1]} ${y}`; };
  function fmtDur(h) {
    if (h == null) return "open";
    if (h === 0) return "no duration";
    if (h < 1) return `${Math.max(1, Math.round(h * 60))} min`;
    if (h < 48) return `${h.toFixed(h < 10 ? 1 : 0)} h`;
    return `${(h / 24).toFixed(1)} d`;
  }
  function ago(iso) {
    const h = (new Date(D.generated) - new Date(iso)) / 3.6e6;
    if (h < 1) return `${Math.max(1, Math.round(h * 60))}m ago`;
    if (h < 48) return `${Math.round(h)}h ago`;
    const d = h / 24;
    return d < 60 ? `${Math.round(d)}d ago` : `${Math.round(d / 30.4)}mo ago`;
  }
  const num = (x) => (x == null ? "n/a" : x.toLocaleString("en-US"));
  const sevLabel = (i) => (i === "unknown" ? "severity n/a" : i);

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
  }
  function legend(id, html) { $(id).innerHTML = html; }
  const swatch = (css, label) => `<span><i style="background:${css}"></i>${label}</span>`;

  // ------------------------------------------------------------ 90-day strip
  function strip() {
    const ps = providers(), days = 90;
    const W = 860, L = 112, R = 34, T = 4, rowH = 22, B = 20, H = T + rowH * ps.length + B;
    const cw = (W - L - R) / days, base = T + rowH * ps.length;
    const s = svg(W, H, "Worst incident each day over the last 90 days, by status page");
    const end = new Date(D.generated); end.setUTCHours(0, 0, 0, 0);
    const dayOf = (k) => new Date(end.getTime() - (days - 1 - k) * 864e5);
    ps.forEach((p, i) => {
      const row = (V().daily || {})[p.id] || [];
      const y = T + i * rowH;
      text(s, L - 10, y + rowH / 2 + 4, p.name, { anchor: "end", fill: INK, size: 12.5, serif: true });
      let n = 0, covered = false;
      row.forEach(([w, ni, h], k) => {
        const x = L + k * cw;
        if (w < 0) { el("rect", { x: x + 0.6, y: y + 5, width: cw - 1.2, height: rowH - 10, fill: "none", stroke: "#1e1e1e", rx: 1.5 }, s); return; }
        covered = true; n += ni;
        const r = el("rect", { x: x + 0.6, y: y + 4, width: cw - 1.2, height: rowH - 8, fill: SEVF[w], rx: 1.5 }, s);
        hover(r, `<b>${esc(p.name)}</b> · ${fmtDate(dayOf(k).toISOString())}<br>` +
          (w === 0 ? "No incident open" : `Worst: ${SEVN[w]}${p.id === "openrouter" ? " (severity not published)" : ""}<br>${ni} started · ${h} h open`));
      });
      text(s, W - R + 8, y + rowH / 2 + 4, covered ? String(n) : "", { fill: INK });
    });
    text(s, W - R + 8, base + 14, "total", {});
    for (let k = 0; k < days; k++) {
      const d = dayOf(k), x = L + k * cw;
      if (d.getUTCDate() === 1 && x < W - R - 30) {
        el("line", { x1: x, x2: x, y1: base, y2: base + 5, stroke: MUTED }, s);
        text(s, x + 3, base + 14, MON[d.getUTCMonth()], {});
      }
    }
    $("strip").replaceChildren(s);
  }

  // ------------------------------------------------------------ provider table
  function provTable() {
    const L = V().latest || {}, S = V().last90;
    const rows = providers().map((p) => {
      const s = S[p.id], x = L[p.id] || { open: [], last: null };
      return { p, s, x, open: x.open.length, name: p.name, n: s ? s.n : null, n_mc: s && s.severity_known && p.id !== "openrouter" ? s.n_mc : null,
               hours: s ? s.hours : null, ttr: s ? s.ttr_median : null, last: x.open.length ? Infinity : (x.last ? +new Date(x.last.s) : 0) };
    });
    rows.sort((a, b) => {
      const u = a[sortKey], v = b[sortKey];
      if (u == null) return 1; if (v == null) return -1;
      return (typeof u === "string" ? u.localeCompare(v) : u - v) * sortDir;
    });
    const cols = [["name", "Provider", ""], ["last", "Status", ""], ["n", "Inc.", "num"], ["n_mc", "Maj/crit", "num"], ["hours", "Hours", "num"], ["ttr", "Median fix", "num"]];
    const t = $("prov");
    t.innerHTML = "<thead><tr>" + cols.map(([k, lab, c]) => `<th class="${c}" data-k="${k}" aria-sort="${sortKey === k ? (sortDir > 0 ? "ascending" : "descending") : "none"}">${lab}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map((r) => {
        const st = r.open ? `${r.open} open` : (r.x.last ? `last ${ago(r.x.last.s)}` : "none");
        const short = r.s && r.s.window_days < 89 ? `<span title="Coverage since ${fmtDate(r.s.window_start)}">*</span>` : "";
        return `<tr data-id="${r.p.id}"><td><span class="st${r.open ? " open" : ""}"></span>${esc(r.name)}${short}</td>` +
          `<td class="now${r.open ? " open" : ""}">${st}</td>` +
          `<td class="num">${num(r.n)}</td><td class="num${r.n_mc == null ? " dim" : ""}">${r.n_mc == null ? "n/a" : num(r.n_mc)}</td>` +
          `<td class="num">${r.hours == null ? "n/a" : num(Math.round(r.hours))}</td><td class="num">${r.ttr == null ? "n/a" : fmtDur(r.ttr)}</td></tr>`;
      }).join("") + "</tbody>";
    t.querySelectorAll("th").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.k; sortDir = sortKey === k ? -sortDir : (k === "name" ? 1 : -1); sortKey = k; provTable();
    }));
    t.querySelectorAll("tbody tr").forEach((tr) => {
      const r = rows.find((q) => q.p.id === tr.dataset.id);
      const show = r.open ? r.x.open[0] : r.x.last;
      if (show) hover(tr, `<b>${esc(r.name)}</b>${r.open ? " · open now" : ""}<br>${esc(show.t)}<br><span class="m">${fmtDate(show.s)} · ${sevLabel(show.i)}</span>`);
    });
  }

  // ------------------------------------------------------------ provider x month / hour matrix
  function matrix() {
    const ps = providers();
    const isT = measure === "t";
    const cols = isT ? Array.from({ length: 24 }, (_, i) => i) : D.months;
    const W = 620, L = 112, R = 6, T = 4, rowH = 20, B = 20, H = T + rowH * ps.length + B;
    const cw = (W - L - R) / cols.length, base = T + rowH * ps.length;
    const s = svg(W, H, isT ? "Incident starts by hour of day and provider" : "Incidents per month by provider");
    const val = (p, j) => {
      if (isT) { const h = V().heat[p.id]; return h ? h.reduce((a, row) => a + row[j], 0) : 0; }
      const m = V().monthly[p.id];
      if (m.covered[j] == null) return null;
      return measure === "n" ? ["none", "minor", "major", "critical", "unknown"].reduce((a, k) => a + (m[k][j] || 0), 0) : m.hours[j];
    };
    let max = 0;
    ps.forEach((p) => cols.forEach((_, j) => { const v = val(p, j); if (v != null) max = Math.max(max, v); }));
    const shade = (v) => { if (!v) return "#141414"; const t = Math.sqrt(v / max); const g = Math.round(55 + t * 200); return `rgb(${g},${g},${g})`; };
    ps.forEach((p, i) => {
      const y = T + i * rowH;
      text(s, L - 10, y + rowH / 2 + 4, p.name, { anchor: "end", fill: INK, size: 12.5, serif: true });
      cols.forEach((c, j) => {
        const v = val(p, j), x = L + j * cw;
        if (v == null) { el("rect", { x: x + 0.8, y: y + 3, width: cw - 1.6, height: rowH - 6, fill: "none", stroke: "#1e1e1e", rx: 1.5 }, s); return; }
        const r = el("rect", { x: x + 0.8, y: y + 2.5, width: cw - 1.6, height: rowH - 5, fill: shade(v), rx: 1.5 }, s);
        let html;
        if (isT) html = `<b>${esc(p.name)}</b> · ${String(c).padStart(2, "0")}:00–${String(c + 1).padStart(2, "0")}:00 UTC<br>${v} incident${v === 1 ? "" : "s"} started, last 12 months`;
        else {
          const m = V().monthly[p.id];
          html = measure === "n"
            ? `<b>${esc(p.name)}</b> · ${fmtMonth(c)}<br>${v} incident${v === 1 ? "" : "s"}<br><span class="m">critical ${m.critical[j]} · major ${m.major[j]} · minor ${m.minor[j]}${m.unknown[j] ? ` · n/a ${m.unknown[j]}` : ""}</span>`
            : `<b>${esc(p.name)}</b> · ${fmtMonth(c)}<br>${fmtDur(v)} with an incident open<br><span class="m">major or critical: ${fmtDur(m.hours_mc[j])}</span>`;
          if (m.covered[j] < 1) html += `<br><span class="m">page covers part of this month</span>`;
        }
        hover(r, html);
      });
    });
    cols.forEach((c, j) => {
      const x = L + j * cw + cw / 2;
      if (isT) { if (j % 3 === 0) text(s, x, base + 14, String(c).padStart(2, "0"), { anchor: "middle" }); return; }
      const mo = +c.slice(5, 7);
      if (mo % 3 === 1) text(s, x, base + 14, mo === 1 ? c.slice(0, 4) : MON[mo - 1], { anchor: "middle", fill: mo === 1 ? INK : MUTED });
    });
    $("month").replaceChildren(s);
    $("mtitle").textContent = isT ? "When incidents start (UTC, 12 months)" : measure === "n" ? "Incidents per month" : "Hours with an incident open, per month";
    const unit = isT ? "starts" : measure === "n" ? "incidents" : "hours";
    legend("legend-m", `<span>0</span><span class="ramp" style="background:linear-gradient(90deg,#373737,#fff)"></span><span>${num(Math.round(max))} ${unit}</span>` +
      (isT ? "" : swatch("transparent;outline:1px solid #2a2a2a", "before coverage")));
  }

  // ------------------------------------------------------------ time to resolve
  function ttr() {
    const ps = providers().filter((p) => V().last365[p.id] && V().last365[p.id].ttr_median != null);
    const W = 340, rowH = 21, L = 96, R = 44, T = 4, B = 22, H = T + B + rowH * ps.length;
    const s = svg(W, H, "Time to resolve by status page, median and middle half");
    const lo = Math.log(0.1), hi = Math.log(100);
    const x = (h) => L + (Math.log(Math.max(0.1, Math.min(100, h))) - lo) / (hi - lo) * (W - L - R);
    for (const [v, lab] of [[0.25, "15m"], [1, "1h"], [4, "4h"], [24, "1d"]]) {
      el("line", { x1: x(v), x2: x(v), y1: T, y2: H - B + 3, stroke: RULE }, s);
      text(s, x(v), H - B + 15, lab, { anchor: "middle" });
    }
    ps.forEach((p, i) => {
      const st = V().last365[p.id], cy = T + i * rowH + rowH / 2;
      text(s, L - 8, cy + 4, p.name, { anchor: "end", fill: INK, size: 12, serif: true });
      el("line", { x1: x(st.ttr_q1), x2: x(st.ttr_q3), y1: cy, y2: cy, stroke: "#6b6b6b", "stroke-width": 3, "stroke-linecap": "round" }, s);
      el("circle", { cx: x(st.ttr_median), cy, r: 4, fill: INK, stroke: "#070707", "stroke-width": 2 }, s);
      text(s, W - R + 6, cy + 4, fmtDur(st.ttr_median), { fill: INK });
      const hit = el("rect", { x: 0, y: cy - rowH / 2, width: W, height: rowH, fill: "transparent" }, s);
      hover(hit, `<b>${esc(p.name)}</b>, last 12 months<br>Median ${fmtDur(st.ttr_median)}<br>Middle half ${fmtDur(st.ttr_q1)} to ${fmtDur(st.ttr_q3)}<br><span class="m">${st.n_resolved} resolved · posted durations</span>`);
    });
    $("ttr").replaceChildren(s);
  }

  // ------------------------------------------------------------ feed
  function feed() {
    const names = Object.fromEntries(D.providers.map((p) => [p.id, p.name]));
    $("feed").innerHTML = V().recent.map((r) =>
      `<li><span class="w">${fmtShort(r.s)} · ${esc(names[r.p])} · <span class="imp ${r.i}">${sevLabel(r.i)}</span> · ${r.e ? fmtDur(r.d) : "open"}</span><a href="${esc(r.u)}">${esc(r.t)}</a></li>`).join("");
  }

  // ------------------------------------------------------------ about dialog
  function about() {
    $("viewnote").textContent = view === "api"
      ? "Showing incidents that affect each provider's API or coding product (for example the Claude API and Claude Code, the OpenAI API and Codex, GitHub Copilot). The rule for each page is in the table below."
      : "Showing every incident on each page, including chat apps and websites. GitHub and Google Cloud are limited to their AI products.";
    $("srctable").innerHTML = "<thead><tr><th>Page</th><th>Severity</th><th>API or coding product</th><th>Since</th></tr></thead><tbody>" +
      providers().map((p) => `<tr><td><a href="${esc(p.url)}">${esc(p.name)}</a><br><span class="note">${esc(p.product)}</span>${p.ok === false ? `<br><span class="err">last fetch failed; stored data</span>` : ""}</td><td>${esc(p.definition)}</td><td>${esc(p.api_rule)}</td><td class="num">${fmtDate(p.coverage_start)}</td></tr>`).join("") + "</tbody>";
    $("missing").innerHTML = D.missing.map((m) => `<li><a href="${esc(m.url)}">${esc(m.name)}</a>: ${esc(m.reason)}</li>`).join("");
  }

  function drawView() { strip(); provTable(); matrix(); ttr(); feed(); about(); }

  function init(data) {
    D = data;
    const g = new Date(D.generated);
    $("updated").textContent = `updated ${fmtDate(D.generated)} ${String(g.getUTCHours()).padStart(2, "0")}:${String(g.getUTCMinutes()).padStart(2, "0")} UTC · ${D.providers.length} providers`;
    document.querySelectorAll(".capH").forEach((e) => { e.textContent = D.cap_hours; });
    $("ncapped").textContent = D.n_capped;
    $("nzero").textContent = D.n_zero ?? 0;
    legend("legend-s", [4, 3, 2, 1].map((w) => swatch(SEVF[w], SEVN[w])).join("") + swatch(SEVF[0], "none"));
    document.querySelectorAll("[data-view]").forEach((b) => b.addEventListener("click", () => {
      view = b.dataset.view;
      document.querySelectorAll("[data-view]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      drawView();
    }));
    document.querySelectorAll("[data-m]").forEach((b) => b.addEventListener("click", () => {
      measure = b.dataset.m;
      document.querySelectorAll("[data-m]").forEach((x) => x.setAttribute("aria-pressed", String(x === b)));
      matrix();
    }));
    const dlg = $("about");
    for (const id of ["aboutbtn", "aboutbtn2"]) $(id).addEventListener("click", () => dlg.showModal());
    $("aboutclose").addEventListener("click", () => dlg.close());
    dlg.addEventListener("click", (e) => { if (e.target === dlg) dlg.close(); });
    drawView();
  }

  fetch("data.json", { cache: "no-cache" })
    .then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); })
    .then(init)
    .catch((e) => { $("updated").textContent = `could not load data (${e.message})`; console.error(e); });
})();
