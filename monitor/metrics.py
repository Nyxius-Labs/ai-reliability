"""Metrics for the AI reliability page, computed from the normalised incident store.

Definitions (also shown on the page):
  incident        an entry the provider posted on its status page (scheduled maintenance excluded)
  start, end      posted start (Statuspage: started_at, else created_at) and resolution time, UTC
  incident-hours  hours in which at least one incident was open (overlapping incidents count once)
  major/critical  provider-assigned impact, or the worst component status where the page has no
                  impact field (see providers.py); 'unknown' when the page publishes no severity
  time to resolve end - start, resolved incidents only
Incidents longer than CAP_HOURS count as CAP_HOURS in hour-based measures; open incidents run to now.
Months before a provider's coverage start are null (no data), not zero.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import median

CAP_HOURS = 72
MAJOR = ("major", "critical")
IMPACTS = ("none", "minor", "major", "critical", "unknown")
HERE = Path(__file__).resolve().parent


def P(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def interval(r, now):
    st = P(r["start"])
    en = P(r["end"]) or now
    en = min(en, st + timedelta(hours=CAP_HOURS), now)
    return st, max(en, st)


def union_hours(ivs, lo, hi):
    """Total hours covered by the union of intervals, clipped to [lo, hi)."""
    segs = sorted((max(a, lo), min(b, hi)) for a, b in ivs if b > lo and a < hi)
    tot, cur_a, cur_b = 0.0, None, None
    for a, b in segs:
        if b <= a:
            continue
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                tot += (cur_b - cur_a).total_seconds()
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        tot += (cur_b - cur_a).total_seconds()
    return tot / 3600


def month_bounds(m):
    y, mo = map(int, m.split("-"))
    a = datetime(y, mo, 1, tzinfo=timezone.utc)
    b = datetime(y + (mo == 12), 1 if mo == 12 else mo + 1, 1, tzinfo=timezone.utc)
    return a, b


def last_months(now, n):
    out, y, m = [], now.year, now.month
    for _ in range(n):
        out.append(f"{y}-{m:02d}")
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def q(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    k = (len(xs) - 1) * p
    f = int(k)
    return xs[f] + (xs[min(f + 1, len(xs) - 1)] - xs[f]) * (k - f)


def window_stats(rs, lo, hi, now, cov):
    lo = max(lo, cov) if cov else lo
    if lo >= hi:
        return None
    inw = [r for r in rs if lo <= P(r["start"]) < hi]
    ivs = [interval(r, now) for r in rs]
    ivs_mc = [interval(r, now) for r in rs if r["impact"] in MAJOR]
    span = (hi - lo).total_seconds() / 3600
    ttr = [r["duration_hours"] for r in inw if r.get("end") and (r.get("duration_hours") or 0) > 0]
    by = {k: sum(r["impact"] == k for r in inw) for k in IMPACTS}
    return dict(
        n=len(inw), by_impact=by, n_mc=by["major"] + by["critical"],
        hours=round(union_hours(ivs, lo, hi), 1), hours_mc=round(union_hours(ivs_mc, lo, hi), 1),
        share_mc=round(union_hours(ivs_mc, lo, hi) / span, 5) if span else None,
        share_any=round(union_hours(ivs, lo, hi) / span, 5) if span else None,
        ttr_median=round(median(ttr), 2) if ttr else None,
        ttr_q1=round(q(ttr, .25), 2) if ttr else None, ttr_q3=round(q(ttr, .75), 2) if ttr else None,
        n_resolved=len(ttr), longest=round(max(ttr), 1) if ttr else None,
        window_start=lo.strftime("%Y-%m-%d"), window_days=round(span / 24, 1),
        severity_known=by["unknown"] < len(inw) or not inw,
    )


SEV = {"none": 1, "unknown": 1, "minor": 2, "major": 3, "critical": 4}


def daily_strip(rs, now, cov, days=90):
    """One cell per UTC day for the last `days` days: worst impact (0 none open .. 4 critical,
    -1 before coverage), incidents started, hours open (overlaps not merged, capped)."""
    end = now.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    out = []
    for k in range(days, 0, -1):
        a, b = end - timedelta(days=k), end - timedelta(days=k - 1)
        if cov and b <= cov:
            out.append([-1, 0, 0]); continue
        w, n, h = 0, 0, 0.0
        for r in rs:
            st = P(r["start"]); en = P(r["end"]) if r.get("end") else now
            en = min(en, st + timedelta(hours=CAP_HOURS))
            if st < b and (en > a or (st >= a and en == st)):
                w = max(w, SEV.get(r["impact"], 1))
                if a <= st < b:
                    n += 1
                h += max(0.0, (min(en, b, now) - max(st, a)).total_seconds() / 3600)
        out.append([w, n, round(min(h, 24), 1)])
    return out


def build(incidents, meta, missing, now):
    months = last_months(now, 24)
    cov = {m["id"]: (datetime.fromisoformat(m["coverage_start"]).replace(tzinfo=timezone.utc)
                     if m.get("coverage_start") else None) for m in meta}
    scoped = [r for r in incidents if r.get("in_scope", True) and r.get("start")]
    views = {}
    for view, keep in (("api", lambda r: r["api_coding"]), ("all", lambda r: True)):
        V = dict(monthly={}, last90={}, last365={}, heat={}, recent=[], latest={}, daily={})
        heat_all = [[0] * 24 for _ in range(7)]
        for m in meta:
            pid = m["id"]
            rs = [r for r in scoped if r["provider"] == pid and keep(r)]
            c = cov[pid]
            mo = {k: [] for k in ("none", "minor", "major", "critical", "unknown", "hours", "hours_mc", "covered")}
            for mm in months:
                a, b = month_bounds(mm)
                if c and b <= c:
                    for k in mo:
                        mo[k].append(None)
                    continue
                s = window_stats(rs, a, min(b, now), now, c)
                for k in IMPACTS:
                    mo[k].append(s["by_impact"][k] if s else 0)
                mo["hours"].append(s["hours"] if s else 0)
                mo["hours_mc"].append(s["hours_mc"] if s else 0)
                mo["covered"].append(1 if (not c or a >= c) else round((b - c).total_seconds() / (b - a).total_seconds(), 2))
            V["monthly"][pid] = mo
            V["last90"][pid] = window_stats(rs, now - timedelta(days=90), now, now, c)
            V["last365"][pid] = window_stats(rs, now - timedelta(days=365), now, now, c)
            h = [[0] * 24 for _ in range(7)]
            for r in rs:
                st = P(r["start"])
                if st >= now - timedelta(days=365):
                    h[st.weekday()][st.hour] += 1
                    heat_all[st.weekday()][st.hour] += 1
            V["heat"][pid] = h
            V["daily"][pid] = daily_strip(rs, now, c)
            rs_sorted = sorted(rs, key=lambda r: r["start"], reverse=True)
            open_now = [r for r in rs_sorted if not r.get("end")]
            last = rs_sorted[0] if rs_sorted else None
            V["latest"][pid] = dict(
                open=[dict(t=r["title"][:140], i=r["impact"], s=r["start"], u=r["url"]) for r in open_now[:3]],
                last=dict(t=last["title"][:140], i=last["impact"], s=last["start"], e=last["end"], u=last["url"]) if last else None)
        V["heat"]["_all"] = heat_all
        rec = sorted((r for r in scoped if keep(r)), key=lambda r: r["start"], reverse=True)[:30]
        V["recent"] = [dict(p=r["provider"], t=r["title"][:140], i=r["impact"], s=r["start"], e=r["end"],
                            d=r["duration_hours"], u=r["url"]) for r in rec]
        views[view] = V

    capped = sum(1 for r in scoped if r.get("duration_hours") and r["duration_hours"] > CAP_HOURS)
    paper = json.loads((HERE / "paper_estimates.json").read_text())
    a365 = views["api"]["last365"].get("anthropic") or {}
    paper["live"] = dict(window="last 365 days", n_mc=a365.get("n_mc"), hours_mc=a365.get("hours_mc"),
                         n=a365.get("n"))
    return dict(
        generated=now.strftime("%Y-%m-%dT%H:%M:%SZ"), months=months, cap_hours=CAP_HOURS,
        n_capped=capped, n_zero=sum(1 for r in scoped if r.get("duration_hours") == 0), n_incidents=len(scoped), providers=meta, missing=missing, views=views, paper=paper,
    )
