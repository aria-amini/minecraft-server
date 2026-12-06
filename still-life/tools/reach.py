"""Static estimate of how far (in blocks, x/z) a placed feature can place its
feature origin from the decorating chunk's corner. The 26.3 write zone for
features is chunk-relative [-16, 31]; anything past it logs "Detected
setBlock in a far chunk" / "unsafe terrain read". Feature footprints (tree
crowns etc.) come on top of this.

Usage: python3 -I tools/reach.py <pack dir> [vanilla 26.3 data root]
"""
import json
import os
import sys
from functools import lru_cache

pack = sys.argv[1]
roots = [pack] + sys.argv[2:]


def path_of(reg, rid):
    nsp, p = rid.split(":", 1)
    for r in roots:
        f = os.path.join(r, "data", nsp, "worldgen", reg, p + ".json")
        if os.path.exists(f):
            return f
    return None


def prov_range(p):
    if isinstance(p, (int, float)):
        return (p, p)
    t = p["type"].split(":")[-1]
    if t == "uniform":
        return (p["min_inclusive"], p["max_inclusive"])
    if t == "trapezoid":
        return (p["min"], p["max"])
    if t == "weighted_list":
        vs = [prov_range(e["data"]) for e in p["distribution"]]
        return (min(v[0] for v in vs), max(v[1] for v in vs))
    if t in ("clamped", "clamped_normal"):
        return (p.get("min_inclusive", -99), p.get("max_inclusive", 99))
    return (-99, 99)


def mods_range(mods):
    lo = hi = 0
    for m in mods:
        t = m["type"].split(":")[-1]
        if t == "in_square":
            hi += 15
        elif t == "offset":
            a, b = prov_range(m["x"])
            c, d = prov_range(m["z"])
            lo += min(a, c)
            hi += max(b, d)
        elif t == "randomly_selected":
            r = [mods_range([x]) for x in m["placements"]]
            lo += min(x[0] for x in r)
            hi += max(x[1] for x in r)
    return lo, hi


@lru_cache(None)
def feat_ref(rid):
    f = path_of("feature", rid)
    return feat(json.dumps(json.load(open(f)))) if f else (0, 0)


@lru_cache(None)
def placed_ref(rid):
    f = path_of("placed_feature", rid)
    return placed(json.dumps(json.load(open(f)))) if f else (0, 0)


def placed(js):
    o = json.loads(js)
    lo, hi = mods_range(o.get("placement", []))
    f = o["feature"]
    a, b = feat_ref(f) if isinstance(f, str) else feat(json.dumps(f))
    return lo + a, hi + b


def sub(x):
    return placed_ref(x) if isinstance(x, str) else placed(json.dumps(x))


def feat(js):
    o = json.loads(js)
    t = o["type"].split(":")[-1]
    kids = []
    if t == "random_selector":
        kids = [e["feature"] for e in o["features"]] + [o["default"]]
    elif t == "weighted_random_selector":
        kids = [e["data"] for e in o["features"]]
    elif t == "simple_random_selector":
        kids = o["features"] if isinstance(o["features"], list) else []
    elif t in ("vegetation_patch", "waterlogged_vegetation_patch"):
        r = prov_range(o["xz_radius"])
        k = sub(o["vegetation_feature"])
        return k[0] - r[1], k[1] + r[1]
    if not kids:
        return 0, 0
    rs = [sub(k) for k in kids]
    return min(r[0] for r in rs), max(r[1] for r in rs)


bad = []
for dp, _, fs in os.walk(os.path.join(pack, "data")):
    if "/worldgen/placed_feature" not in dp.replace(os.sep, "/"):
        continue
    for f in fs:
        p = os.path.join(dp, f)
        o = json.load(open(p))
        if not any(m["type"].split(":")[-1] == "in_square" for m in o.get("placement", [])):
            continue  # only top-level (chunk-decorating) placed features
        lo, hi = placed(json.dumps(o))
        if lo < -16 or hi > 31:
            bad.append((hi - lo, lo, hi, os.path.relpath(p, pack)))
for w, lo, hi, p in sorted(bad, reverse=True):
    print("%4d..%-4d %s" % (lo, hi, p))
print(len(bad), "placed features can reach outside [-16, 31]")
