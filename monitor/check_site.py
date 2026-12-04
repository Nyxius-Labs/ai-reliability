"""Sanity checks on site/data.json, mirroring what the page draws. Prints the headline table.

    python3 monitor/check_site.py [path/to/data.json]
Exits non-zero if an invariant fails.
"""
import json
import sys
from pathlib import Path

p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "site" / "data.json"
D = json.loads(p.read_text())
fails = []


def check(cond, msg):
    if not cond:
        fails.append(msg)


months = D["months"]
check(len(months) == 24 and months == sorted(months), "months: 24 sorted")
ids = [x["id"] for x in D["providers"]]
for view in ("api", "all"):
    V = D["views"][view]
    for pid in ids:
        m = V["monthly"][pid]
        for k, arr in m.items():
            check(len(arr) == 24, f"{view}/{pid}/{k}: length {len(arr)}")
        for i in range(24):
            if m["covered"][i] is None:
                check(all(m[k][i] is None for k in m), f"{view}/{pid}: month {months[i]} null mismatch")
                continue
            check(m["hours_mc"][i] <= m["hours"][i] + 1e-6, f"{view}/{pid}: hours_mc > hours in {months[i]}")
            check(m["hours"][i] <= 24 * 31 + 1e-6, f"{view}/{pid}: hours > month in {months[i]}")
        s = V["last90"][pid]
        if s:
            check(0 <= s["share_mc"] <= s["share_any"] <= 1, f"{view}/{pid}: share out of range")
            check(sum(s["by_impact"].values()) == s["n"], f"{view}/{pid}: impact counts")
            if s["ttr_median"] is not None:
                check(s["ttr_q1"] <= s["ttr_median"] <= s["ttr_q3"], f"{view}/{pid}: quartiles")
        h = V["heat"][pid]
        check(len(h) == 7 and all(len(r) == 24 for r in h), f"{view}/{pid}: heat shape")
        y = V["last365"][pid]
        if y:
            check(sum(map(sum, h)) == y["n"] or y["window_start"] > months[0], f"{view}/{pid}: heat total {sum(map(sum, h))} vs n {y['n']}")
    a, b = D["views"]["api"]["last365"], D["views"]["all"]["last365"]
    for pid in ids:
        if a[pid] and b[pid]:
            check(a[pid]["n"] <= b[pid]["n"], f"{pid}: api view larger than all")
check(set(D["paper"]["values"]) >= {"effCHeavy", "pCHeavy", "lostPerHour"}, "paper values")

print(f"generated {D['generated']}, {D['n_incidents']} in-scope incidents, {D['n_capped']} capped at {D['cap_hours']} h, {D.get('n_zero')} zero-length")
print(f"{'page':16s} {'cover from':10s} | last 365 days: {'all':>4s} {'api':>4s} {'api M/C':>7s} {'api hrs':>7s} {'api M/C share':>13s} {'api median TTR':>14s} | last 90: {'api':>4s} {'M/C':>4s}")
for x in sorted(D["providers"], key=lambda x: x["name"]):
    pid = x["id"]
    a, b = D["views"]["api"]["last365"][pid] or {}, D["views"]["all"]["last365"][pid] or {}
    q = D["views"]["api"]["last90"][pid] or {}
    ttr = a.get("ttr_median")
    print(f"{x['name'][:16]:16s} {x['coverage_start'] or '':10s} | {b.get('n', 0):>19d} {a.get('n', 0):>4d} {a.get('n_mc', 0):>7d} {a.get('hours', 0):>7.0f} "
          f"{100 * (a.get('share_mc') or 0):>12.2f}% {('%.2f h' % ttr) if ttr is not None else 'n/a':>14s} | {q.get('n', 0):>13d} {q.get('n_mc', 0):>4d}")
lv = D["paper"]["live"]
print(f"Claude API/Claude Code major or critical, last 365 days: {lv['n_mc']} incidents, {lv['hours_mc']} hours")
if fails:
    print("FAILED:\n  " + "\n  ".join(fails[:40]))
    sys.exit(1)
print("all checks passed")
