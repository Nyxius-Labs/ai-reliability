"""Refresh the AI reliability monitor: fetch status-page incidents, update the store, compute
metrics, write site/data.json.

    python3 monitor/build.py                 # daily refresh (recent pages only, store keeps history)
    python3 monitor/build.py --full          # walk every history page again (first run, or repair)
    python3 monitor/build.py --offline       # no network: recompute metrics from the store
    python3 monitor/build.py --site-out ../nyxius-labs/ai-reliability/data.json   # extra copy

Outputs (monitor/data/):
    incidents.json   one record per incident, all providers (the store; committed)
    incidents.csv    the same, tidy, components joined with "; "
    sources.json     per-provider page, platform, coverage start, last fetch result
and monitor/site/data.json for the page. Standard library only, so the daily job needs no installs.
"""
from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import metrics  # noqa: E402
import sources  # noqa: E402
from providers import MISSING, PROVIDERS  # noqa: E402

DATA, SITE, RAW = HERE / "data", HERE / "site", HERE / "data" / "raw"
SEED = HERE.parent / "data" / "status"          # the paper's status-page snapshot (2026-12-02)
STORE = DATA / "incidents.json"
FIELDS = ["provider", "incident_id", "title", "impact", "impact_raw", "components", "start", "end",
          "duration_hours", "status", "api_coding", "in_scope", "url"]


def log(msg):
    print(msg, flush=True)


def seed_cache(cfg):
    """Copy the paper's per-incident Statuspage JSON into the raw cache so the first full run
    does not refetch ~1,200 incidents that are already on disk."""
    dst = RAW / cfg["id"]
    subs = cfg.get("seed", ["claude_incidents"] if cfg["id"] == "anthropic" else [])
    if dst.exists() or not subs:
        return
    dst.mkdir(parents=True, exist_ok=True)
    n = 0
    for sub in subs:
        for f in (SEED / sub).glob("*.json"):
            shutil.copy(f, dst / f.name)
            n += 1
    log(f"  {cfg['id']}: seeded raw cache with {n} incident files from data/status/")


def load_store():
    if STORE.exists():
        return json.loads(STORE.read_text())
    return {"incidents": [], "sources": {}}


def coverage_start(cfg, recs, since, prev):
    """First date from which the store should hold every incident the page published."""
    if cfg["platform"] == "statuspage":          # both pages predate --since
        return since.strftime("%Y-%m-%d")
    # other pages start later than --since, or (recent-only feeds) only reach back so far:
    # coverage starts with the earliest incident we have ever seen from them
    starts = sorted(r["start"] for r in recs if r.get("start"))
    first = starts[0][:10] if starts else None
    old = prev.get("coverage_start") if prev.get("coverage_start", "") > since.strftime("%Y-%m-%d") else None
    return min([x for x in (first, old) if x], default=None)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--full", action="store_true", help="walk every history page")
    ap.add_argument("--offline", action="store_true", help="no network; recompute from the store")
    ap.add_argument("--since", default="2023-01-01", help="earliest incident start kept (UTC date)")
    ap.add_argument("--only", default="", help="comma-separated provider ids to refresh")
    ap.add_argument("--site-out", action="append", default=[], help="extra path(s) to copy data.json to")
    a = ap.parse_args()

    since = datetime.fromisoformat(a.since).replace(tzinfo=timezone.utc)
    DATA.mkdir(exist_ok=True); SITE.mkdir(exist_ok=True)
    store = load_store()
    by_prov: dict[str, list] = {}
    for r in store["incidents"]:
        by_prov.setdefault(r["provider"], []).append(r)
    src = store.get("sources", {})
    now = datetime.now(timezone.utc)
    only = set(filter(None, a.only.split(",")))

    for cfg in PROVIDERS:
        pid = cfg["id"]
        prev = src.get(pid, {})
        if a.offline or (only and pid not in only):
            continue
        log(f"{pid}: {cfg['base']}")
        known = {r["incident_id"]: r for r in by_prov.get(pid, [])}
        full = a.full or not known
        try:
            if cfg["platform"] == "statuspage":
                seed_cache(cfg)
            recs = sources.FETCHERS[cfg["platform"]](cfg, since, known, full, RAW / pid, log)
            # keep stored incidents the fetch did not return (recent-only feeds forget old ones)
            got = {r["incident_id"] for r in recs}
            recs += [r for k, r in known.items() if k not in got]
            by_prov[pid] = recs
            src[pid] = dict(prev, ok=True, error=None, last_success=now.strftime("%Y-%m-%dT%H:%M:%SZ"),
                            n=len(recs))
            if full:
                src[pid]["last_full"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
        except Exception as e:  # noqa: BLE001  one broken page must not stop the build
            traceback.print_exc()
            log(f"  {pid}: FAILED ({type(e).__name__}: {e}); keeping {len(known)} stored incidents")
            src[pid] = dict(prev, ok=False, error=f"{type(e).__name__}: {str(e)[:200]}",
                            last_attempt=now.strftime("%Y-%m-%dT%H:%M:%SZ"))
    for cfg in PROVIDERS:
        pid = cfg["id"]
        src.setdefault(pid, {})
        src[pid]["coverage_start"] = coverage_start(
            cfg, [r for r in by_prov.get(pid, []) if r.get("in_scope", True)], since, src[pid])

    incidents = sorted((r for rs in by_prov.values() for r in rs),
                       key=lambda r: (r["provider"], r.get("start") or "", r["incident_id"]))
    # de-duplicate (same provider + id), last write wins
    seen = {}
    for r in incidents:
        seen[(r["provider"], r["incident_id"])] = r
    incidents = list(seen.values())
    # re-apply the current classification rules, so a rule change in providers.py takes effect
    cfgs = {c["id"]: c for c in PROVIDERS}
    for r in incidents:
        c = cfgs.get(r["provider"])
        if c:
            r["api_coding"] = bool(c["api_coding"](r["components"], r["title"]))
            if "in_scope" in c:
                r["in_scope"] = bool(c["in_scope"](r["components"], r["title"]))
    store = {"generated": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "since": a.since, "sources": src,
             "incidents": incidents}
    STORE.write_text(json.dumps(store, indent=0, ensure_ascii=False))
    with open(DATA / "incidents.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS, extrasaction="ignore")
        w.writeheader()
        for r in incidents:
            w.writerow({**r, "components": "; ".join(r.get("components", []))})
    meta = []
    for cfg in PROVIDERS:
        s = src.get(cfg["id"], {})
        meta.append(dict(id=cfg["id"], name=cfg["name"], product=cfg["product"], platform=cfg["platform"],
                         url=cfg["base"], definition=cfg["definition"], api_rule=cfg["api_rule"],
                         coverage_start=s.get("coverage_start"), ok=s.get("ok"), error=s.get("error"),
                         last_success=s.get("last_success")))
    (DATA / "sources.json").write_text(json.dumps({"providers": meta, "missing": MISSING}, indent=1))

    data = metrics.build(incidents, meta, MISSING, now)
    out = SITE / "data.json"
    out.write_text(json.dumps(data, separators=(",", ":"), ensure_ascii=False))
    for p in a.site_out:
        Path(p).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(out, p)
    failed = [m["id"] for m in meta if m["ok"] is False]
    log(f"wrote {len(incidents)} incidents, {out} ({out.stat().st_size // 1024} KB)"
        + (f"; FAILED providers: {', '.join(failed)}" if failed else ""))
    # Exit non-zero only if every provider failed (a total outage of the job, not of one page).
    if not a.offline and failed and len(failed) == len(PROVIDERS):
        sys.exit(1)


if __name__ == "__main__":
    main()
