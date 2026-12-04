"""Fetch incident histories from public AI provider status pages and normalise them.

Each provider has one public status page. Pages run on a few platforms, each with its own
machine-readable feed:

  statuspage   Atlassian Statuspage: /history.json?page=N lists incident codes, and
               /api/v2/incidents/<code>.json gives start, end, impact and components.
               Same parsing as code/analyze_full.py:incidents() in the paper (start =
               started_at or created_at, end = resolved_at, components from the incident).
  incidentio   incident.io: /proxy/<host>/incidents?start_at=..&end_at=.. (windows of at most
               ~92 days) gives incidents with per-component impact periods.
  compat       A Statuspage-compatible /api/v2/incidents.json that only returns the most recent
               50 incidents (Mistral, xAI). History builds up in the store from day to day.
  flashduty    Flashduty pages (DeepSeek): the incident list is embedded in /history?month=YYYY-MM.
  rss          RSS only (OpenRouter on Datadog status pages, xAI's full feed).
  gcp          Google Cloud Service Health incidents.json, filtered to AI products.

Every fetcher returns a list of normalised records (see `record()`), and never raises for a
single provider: failures are reported in the run log so one broken page does not stop the build.
"""
from __future__ import annotations

import email.utils
import html
import json
import re
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

UA = "research-monitor/0.1"
PAUSE = 0.35          # seconds between requests to the same page
TIMEOUT = 40

IMPACTS = ("none", "minor", "major", "critical")


# ----------------------------------------------------------------------------- HTTP

def http_get(url: str, accept: str = "application/json", tries: int = 4) -> bytes:
    """GET with a generic User-Agent, a pause before every request, and backoff on 429/5xx."""
    last = None
    for k in range(tries):
        time.sleep(PAUSE * (1 + 2 * k))
        req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": accept})
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504):
                time.sleep(5 * (k + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            last = e
            time.sleep(3 * (k + 1))
    raise last


def get_json(url: str):
    return json.loads(http_get(url))


# ----------------------------------------------------------------------------- helpers

def ts(x) -> datetime | None:
    """Parse ISO-8601 / RFC-822 / epoch seconds to an aware UTC datetime."""
    if x is None or x == "":
        return None
    if isinstance(x, (int, float)):
        return datetime.fromtimestamp(x, tz=timezone.utc)
    s = str(x).strip()
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        d = email.utils.parsedate_to_datetime(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.astimezone(timezone.utc)


def iso(d: datetime | None) -> str | None:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ") if d else None


def record(provider, incident_id, title, impact, impact_raw, components, start, end, status,
           url, api_coding, in_scope=True):
    start, end = ts(start), ts(end)
    dur = round((end - start).total_seconds() / 3600, 3) if (start and end) else None
    return dict(
        provider=provider, incident_id=str(incident_id), title=(title or "").strip(),
        impact=impact if impact in IMPACTS else "unknown", impact_raw=impact_raw,
        components=sorted(set(c for c in components if c)),
        start=iso(start), end=iso(end), duration_hours=dur,
        status=status, url=url, api_coding=bool(api_coding), in_scope=bool(in_scope),
    )


def strip_html(s: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


# Worst component status -> impact. Same mapping Statuspage uses when it computes an
# incident's impact from component statuses.
STATUS_TO_IMPACT = {
    "operational": "none", "under_maintenance": "none", "maintenance": "none",
    "degraded_performance": "minor", "degraded": "minor",
    "partial_outage": "major",
    "full_outage": "critical", "major_outage": "critical",
}
RANK = {k: i for i, k in enumerate(IMPACTS)}


def worst(statuses) -> str:
    imps = [STATUS_TO_IMPACT.get(s, "none") for s in statuses]
    return max(imps, key=lambda i: RANK[i]) if imps else "none"


# ----------------------------------------------------------------------------- Statuspage

def statuspage_incident(base: str, code: str, cache: Path) -> dict | None:
    f = cache / f"{code}.json"
    if f.exists():
        try:
            d = json.loads(f.read_text())
            i = d.get("incident") or {}
            if i.get("resolved_at") or i.get("status") in ("resolved", "postmortem", "completed"):
                return i
        except json.JSONDecodeError:
            pass
    d = get_json(f"{base}/api/v2/incidents/{code}.json")
    cache.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(d))
    return d.get("incident")


def statuspage(cfg, since: datetime, known: dict, full: bool, cache: Path, log):
    """known: incident_id -> stored record (to skip resolved incidents we already have)."""
    base = cfg["base"]
    codes: dict[str, dict] = {}
    # 1. The 50 most recent incidents come with full detail.
    for i in get_json(f"{base}/api/v2/incidents.json").get("incidents", []):
        codes[i["id"]] = i
    # 2. Walk the history pages (newest first) for older incident codes.
    page, max_pages = 1, (400 if full else 2)
    while page <= max_pages:
        d = get_json(f"{base}/history.json?page={page}")
        months = d.get("months", [])
        if not months:
            break
        n = 0
        for m in months:
            for i in m.get("incidents", []):
                codes.setdefault(i["code"], None)
                n += 1
        oldest = datetime(months[-1]["year"], datetime.strptime(months[-1]["name"], "%B").month, 1,
                          tzinfo=timezone.utc)
        if oldest < since or (n == 0 and page > 1 and oldest < since):
            break
        page += 1
    log(f"  {cfg['id']}: {len(codes)} incident codes from {page} history page(s)")
    out, skipped = [], 0
    for code, inc in codes.items():
        k = known.get(code)
        if inc is None:
            if k and k.get("end"):
                out.append(k)                                    # resolved and stored: keep
                continue
            try:
                inc = statuspage_incident(base, code, cache)
            except urllib.error.HTTPError as e:
                if e.code == 404:        # scheduled maintenance: listed in history, not an incident
                    skipped += 1
                    continue
                log(f"  {cfg['id']}: could not fetch {code}: {e}")
                if k:
                    out.append(k)
                continue
            except Exception as e:                               # noqa: BLE001
                log(f"  {cfg['id']}: could not fetch {code}: {e}")
                if k:
                    out.append(k)
                continue
        if not inc:
            continue
        st = inc.get("started_at") or inc.get("created_at")
        if ts(st) < since:
            continue
        comps = [c["name"] for c in inc.get("components", [])]
        out.append(record(
            cfg["id"], inc["id"], inc["name"], inc.get("impact"), inc.get("impact"), comps,
            st, inc.get("resolved_at"), inc.get("status"),
            inc.get("shortlink") or f"{base}/incidents/{inc['id']}",
            cfg["api_coding"](comps, inc["name"]), cfg.get("in_scope", lambda c, t: True)(comps, inc["name"])))
    if skipped:
        log(f"  {cfg['id']}: skipped {skipped} history entries without an incident record (scheduled maintenance)")
    return out


# ----------------------------------------------------------------------------- incident.io

def incidentio(cfg, since: datetime, known: dict, full: bool, cache: Path, log):
    base, host = cfg["base"], cfg["base"].split("//")[1]
    summ = get_json(f"{base}/proxy/{host}")["summary"]
    names = {}
    for item in summ.get("structure", {}).get("items", []):
        if "group" in item:
            g = item["group"]
            for c in g.get("components", []):
                names[c["component_id"]] = f"{g['name']} / {c['name']}"
        elif "component" in item:
            c = item["component"]
            names[c["component_id"]] = c["name"]
    for c in summ.get("components", []):
        names.setdefault(c.get("id"), c.get("name"))
    now = datetime.now(timezone.utc)
    start = since if full or not known else now - timedelta(days=60)
    raw = {}
    t0 = start
    while t0 < now:
        t1 = min(t0 + timedelta(days=60), now + timedelta(days=1))
        url = f"{base}/proxy/{host}/incidents?start_at={iso(t0)}&end_at={iso(t1)}"
        try:
            for i in get_json(url).get("incidents", []):
                raw[i["id"]] = i
        except urllib.error.HTTPError as e:
            log(f"  {cfg['id']}: window {iso(t0)} failed: HTTP {e.code}")
        t0 = t1
    log(f"  {cfg['id']}: {len(raw)} incidents from incident.io windows since {start.date()}")
    out = [k for kid, k in known.items() if kid not in raw and k.get("end")]
    for i in raw.values():
        if i.get("type", "incident") != "incident":
            continue
        imps = i.get("component_impacts", [])
        comps = [names.get(c["component_id"], c["component_id"]) for c in imps] + \
                [names.get(c["component_id"], c["component_id"]) for c in i.get("affected_components", [])]
        st = min([ts(i["published_at"])] + [ts(c["start_at"]) for c in imps if c.get("start_at")])
        resolved = [ts(u["published_at"]) for u in i.get("updates", []) if u.get("to_status") == "resolved"]
        ends = [ts(c["end_at"]) for c in imps if c.get("end_at")]
        en = max(resolved) if resolved else (max(ends) if ends and i.get("status") == "resolved" else None)
        statuses = [c.get("status") for c in imps] + [s.get("worst_component_status") for s in i.get("status_summaries", [])]
        imp = worst([s for s in statuses if s])
        if st < since:
            continue
        out.append(record(cfg["id"], i["id"], i["name"], imp, "worst component status: " + (
            max([s for s in statuses if s], key=lambda s: RANK[STATUS_TO_IMPACT.get(s, "none")]) if any(statuses) else "none"),
            comps, st, en, i.get("status"), f"{base}/incidents/{i['id']}",
            cfg["api_coding"](comps, i["name"]), cfg.get("in_scope", lambda c, t: True)(comps, i["name"])))
    return out


# ----------------------------------------------------------------------------- compat (recent 50)

def compat(cfg, since, known, full, cache, log):
    d = get_json(cfg["compat"])
    out = {k: v for k, v in known.items() if v.get("end")}
    n = 0
    for i in d.get("incidents", []):
        comps = [c["name"] for c in i.get("components", [])]
        st = i.get("started_at") or i.get("created_at")
        if ts(st) < since:
            continue
        out[str(i["id"])] = record(cfg["id"], i["id"], i["name"], i.get("impact"), i.get("impact"), comps, st,
                                   i.get("resolved_at"), i.get("status"), i.get("shortlink") or "",
                                   cfg["api_coding"](comps, i["name"]), cfg.get("in_scope", lambda c, t: True)(comps, i["name"]))
        n += 1
    log(f"  {cfg['id']}: {n} incidents from the compat feed (most recent only); {len(out)} in store")
    return list(out.values())


# ----------------------------------------------------------------------------- xAI (compat + RSS)

XAI_SEVERITY = {"info": "none", "disruption": "minor", "outage": "major"}


def xai(cfg, since, known, full, cache, log):
    """status.x.ai (which status.cursor.com now redirects to). The compat feed has impact and
    components for the latest 50 incidents; the RSS feed goes further back and gives the product
    (from the link path), a severity word, start (pubDate) and resolution time."""
    recs = {r["incident_id"]: r for r in compat(cfg, since, known, full, cache, lambda m: None)}
    root = ET.fromstring(http_get(cfg["rss"], accept="application/rss+xml"))
    n, rss_seen = 0, {}
    for it in root.findall(".//item"):
        gid = (it.findtext("guid") or "").strip()
        desc = it.findtext("description") or ""
        title = re.sub(r"^\[[^\]]+\]\s*", "", it.findtext("title") or "")
        prod = re.match(r"^\[([^\]]+)\]", it.findtext("title") or "")
        prod = prod.group(1) if prod else (it.findtext("link") or "").split("/")[3]
        sev = re.search(r"Severity:\s*(\w+)", desc)
        sev = sev.group(1).lower() if sev else None
        res = re.search(r"Resolved:\s*([^<]+)<", desc)
        st = ts(it.findtext("pubDate"))
        if st < since:
            continue
        n += 1
        if gid in recs and recs[gid]["impact"] != "unknown":
            if prod not in recs[gid]["components"]:
                recs[gid]["components"] = sorted(set(recs[gid]["components"] + [prod]))
                recs[gid]["api_coding"] = cfg["api_coding"](recs[gid]["components"], recs[gid]["title"])
            continue
        comps = [prod]
        if gid in recs and rss_seen.get(gid):          # same incident listed under several products
            recs[gid]["components"] = sorted(set(recs[gid]["components"] + comps))
            recs[gid]["api_coding"] = cfg["api_coding"](recs[gid]["components"], recs[gid]["title"])
            continue
        rss_seen[gid] = True
        recs[gid] = record(cfg["id"], gid, title, XAI_SEVERITY.get(sev, "unknown"), f"rss severity: {sev}", comps, st,
                           res.group(1).strip() if res else None,
                           "resolved" if res else (it.findtext("category") or ""), it.findtext("link"),
                           cfg["api_coding"](comps, title))
    log(f"  {cfg['id']}: {n} RSS items; {len(recs)} in store")
    return list(recs.values())


# ----------------------------------------------------------------------------- Flashduty (DeepSeek)

def flashduty(cfg, since, known, full, cache, log):
    base = cfg["base"]
    now = datetime.now(timezone.utc)
    months = []
    y, m = (since.year, since.month) if (full or not known) else ((now - timedelta(days=62)).year, (now - timedelta(days=62)).month)
    while (y, m) <= (now.year, now.month):
        months.append(f"{y}-{m:02d}")
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    raw = {}
    for mo in months[1::2] + ([months[-1]] if len(months) % 2 == 1 else []):   # each page covers ~2 months
        b = http_get(f"{base}/history?month={mo}", accept="text/html").decode("utf8", "replace")
        key = 'initialChanges\\":'
        j = b.find(key)
        if j < 0:
            log(f"  {cfg['id']}: no incident list in page for {mo}")
            continue
        s = b[j + len(key):][:3_000_000].encode().decode("unicode_escape").encode("latin1").decode("utf8", "replace")
        arr, _ = json.JSONDecoder().raw_decode(s)
        for a in arr:
            raw[a["change_id"]] = a
    log(f"  {cfg['id']}: {len(raw)} changes from {len(months)} months")
    out = {k: v for k, v in known.items() if v.get("end")}
    for a in raw.values():
        if a.get("type") != "incident":
            continue
        comps = [c["name"] for c in a.get("affected_components", [])]
        statuses = [c.get("status") for u in a.get("updates", []) for c in u.get("component_changes", [])]
        st = ts(a["start_at_seconds"])
        if st < since:
            continue
        en = ts(a["close_at_seconds"]) if a.get("close_at_seconds") else None
        out[str(a["change_id"])] = record(
            cfg["id"], a["change_id"], a["title"], worst(statuses),
            "worst component status: " + (",".join(sorted(set(statuses))) or "none"), comps, st, en, a.get("status"),
            f"{base}/incidents/{a['change_id']}", cfg["api_coding"](comps, a["title"]))
    return list(out.values())


# ----------------------------------------------------------------------------- RSS (OpenRouter)

def rss_updates(cfg, since, known, full, cache, log):
    """Datadog status pages publish only an RSS feed. Each item lists its updates as
    '<small>Mon DD, HH:MM UTC</small><br><strong>Status</strong> - text'. Start = first update,
    end = the 'Resolved' update. No severity is published, so impact is 'unknown'."""
    root = ET.fromstring(http_get(cfg["rss"], accept="application/rss+xml"))
    out = {k: v for k, v in known.items() if v.get("end")}
    for it in root.findall(".//item"):
        if (it.findtext("category") or "incident").lower() not in ("incident", ""):
            continue
        gid = (it.findtext("guid") or it.findtext("link")).rstrip("/").split("/")[-1]
        desc = it.findtext("description") or ""
        pub = ts(it.findtext("pubDate"))
        ups = re.findall(r"<small>([^<]+)</small><br\s*/?><strong>([^<]+)</strong>", desc)
        times = []
        for when, status in ups:
            w = re.sub(r"\s*UTC\s*$", "", when.strip())
            for yr in (pub.year, pub.year - 1):
                try:
                    d = datetime.strptime(f"{w} {yr}", "%b %d, %H:%M %Y").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                if d <= pub + timedelta(days=2):
                    times.append((d, status.strip().lower()))
                    break
        st = min([t for t, _ in times], default=pub)
        res = [t for t, s in times if s == "resolved"]
        title = it.findtext("title") or ""
        if st < since:
            continue
        out[gid] = record(cfg["id"], gid, title, "unknown", "not published", [], st, max(res) if res else None,
                          "resolved" if res else "open", it.findtext("link"), cfg["api_coding"]([], title))
    log(f"  {cfg['id']}: {len(out)} incidents in store (RSS)")
    return list(out.values())


# ----------------------------------------------------------------------------- Google Cloud

GCP_SEVERITY = {"low": "minor", "medium": "major", "high": "critical"}


def gcp(cfg, since, known, full, cache, log):
    d = get_json(cfg["base"] + "/incidents.json")
    out = {k: v for k, v in known.items() if v.get("end")}
    n = 0
    for i in d:
        prods = [p.get("title") for p in i.get("affected_products", [])]
        if not cfg["in_scope"](prods, i.get("external_desc", "")):
            continue
        st = ts(i["begin"])
        if st < since:
            continue
        n += 1
        out[i["id"]] = record(cfg["id"], i["id"], i.get("external_desc", "")[:200], GCP_SEVERITY.get(i.get("severity")),
                              f"severity: {i.get('severity')}; {i.get('status_impact')}", prods, st, i.get("end"),
                              "resolved" if i.get("end") else "open", cfg["base"] + "/" + i.get("uri", ""),
                              cfg["api_coding"](prods, i.get("external_desc", "")))
    log(f"  {cfg['id']}: {n} AI-product incidents in the feed ({len(d)} incidents across all of Google Cloud)")
    return list(out.values())


FETCHERS = dict(statuspage=statuspage, incidentio=incidentio, compat=compat, xai=xai,
                flashduty=flashduty, rss=rss_updates, gcp=gcp)
