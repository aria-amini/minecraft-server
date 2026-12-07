"""Judgment step: keep Still Life's scattered patches inside the area a chunk may edit.

A chunk's features may only touch its 3x3 neighbourhood: x/z within [-16, 31] of
the decorating chunk's corner (1.21.8 and 26.3 alike). Several 0.3 patches scatter
their sub-features up to 20+ blocks from a spot that in_square already put
anywhere in the chunk, so some land outside. Writes there are refused (mud disks
and giant mushrooms get cut straight at a chunk border, as in 0.3) and every read
logs "Detected unsafe terrain read during worldgen".

This scales each such feature's x/z scatter offsets down just enough that scatter
plus the sub-feature's own footprint stays inside [-16, 31]. Counts, y offsets and
everything else are unchanged; each offset still draws the same number of random
values, so other features' randomness is untouched. Features whose reach comes
from a nested in_square, a vegetation patch or trees need a structural change and
are only reported (PORTING.md, known issue 4).

Usage: python3 -I tools/contain.py <pack dir>
"""
import json
import math
import os
import sys

LO, HI = -16, 31          # writable x/z, relative to the decorating chunk's corner
SCATTER = 4               # offsets at least this wide are scatter; smaller ones shape a clump
pack = sys.argv[1]


class Unsupported(Exception):
    pass


def short(t):
    return t.split(":")[-1]


def path_of(reg, rid):
    nsp, p = rid.split(":", 1)
    f = os.path.join(pack, "data", nsp, "worldgen", reg, p + ".json")
    return f if os.path.exists(f) else None


def rng(p):
    """(min, max) of an int provider."""
    if isinstance(p, (int, float)):
        return p, p
    t = short(p["type"])
    if t == "uniform":
        return p["min_inclusive"], p["max_inclusive"]
    if t == "trapezoid":
        return p["min"], p["max"]
    if t == "constant":
        return p["value"], p["value"]
    if t in ("biased_to_bottom", "very_biased_to_bottom", "clamped", "clamped_normal"):
        return p["min_inclusive"], p["max_inclusive"]
    if t == "weighted_list":
        rs = [rng(e["data"]) for e in p["distribution"]]
        return min(r[0] for r in rs), max(r[1] for r in rs)
    raise Unsupported("int provider " + t)


def scale(p, k):
    """Shrink an int provider's range by k, rounding toward zero."""
    s = lambda v: int(math.trunc(v * k))
    if isinstance(p, (int, float)):
        return s(p)
    p = dict(p)
    t = short(p["type"])
    if t == "uniform":
        p["min_inclusive"], p["max_inclusive"] = s(p["min_inclusive"]), s(p["max_inclusive"])
    elif t == "trapezoid":
        p["min"], p["max"] = s(p["min"]), s(p["max"])
        p["plateau"] = min(s(p["plateau"]), p["max"] - p["min"])
    elif t == "constant":
        p["value"] = s(p["value"])
    else:
        raise Unsupported("scaling int provider " + t)
    return p


def side_reads(o):
    """Widest x/z offset of any block predicate inside a feature (e.g. a rule checking a neighbour)."""
    if isinstance(o, dict):
        off = o.get("offset")
        here = max(abs(off[0]), abs(off[2])) if isinstance(off, list) and len(off) == 3 else 0
        return max([here] + [side_reads(v) for v in o.values()])
    if isinstance(o, list):
        return max([0] + [side_reads(v) for v in o])
    return 0


def footprint(f):
    """Blocks a leaf feature reads or writes from its origin in x/z."""
    t = short(f["type"])
    if t in ("simple_block", "block_column"):
        size = 0
    elif t == "disk":
        size = rng(f["radius"])[1]
    elif t in ("huge_red_mushroom", "huge_brown_mushroom"):
        size = f.get("foliage_radius", 2)
    else:
        raise Unsupported(t)
    return size + side_reads(f)


def paths(node, top=False, shared=False):
    """Yield (offset modifiers along the path, footprint) for every leaf below a placed feature.
    Offsets may only be scaled where they are inline under this feature; one inside a file that
    other features reference (shared) is reported instead."""
    if isinstance(node, str):
        f = path_of("placed_feature", node)
        if not f:
            raise Unsupported("external placed feature " + node)
        node, shared = json.load(open(f)), True
    mods = []
    for m in node.get("placement", []):
        t = short(m["type"])
        if t == "in_square" and not top:
            raise Unsupported("nested in_square")
        if t == "offset":
            if shared and (rng(m["x"]) != (0, 0) or rng(m["z"]) != (0, 0)):
                raise Unsupported("scatter inside a shared placed feature")
            mods.append(m)
        elif t == "randomly_selected":
            raise Unsupported("randomly_selected")
    feat = node["feature"]
    if isinstance(feat, str):
        f = path_of("feature", feat)
        if not f:
            raise Unsupported("external feature " + feat)
        feat, shared = json.load(open(f)), True
    t = short(feat["type"])
    if t == "random_selector":
        kids = [e["feature"] for e in feat["features"]] + [feat["default"]]
    elif t == "weighted_random_selector":
        kids = [e["data"] for e in feat["features"]]
    elif t == "simple_random_selector":
        kids = feat["features"]
    else:
        yield mods, footprint(feat)
        return
    for k in kids:
        for sub, fp in paths(k, shared=shared):
            yield mods + sub, fp


def reach(mods, fp):
    lo = hi = 0
    for m in mods:
        ax, bx = rng(m["x"])
        az, bz = rng(m["z"])
        lo += min(ax, az)
        hi += max(bx, bz)
    return lo - fp, 15 + hi + fp


def contain(top):
    """Scale the offsets under one top-level placed feature in place. Returns (old, new, k) or None."""
    ps = list(paths(top, top=True))
    old = (min(reach(m, f)[0] for m, f in ps), max(reach(m, f)[1] for m, f in ps))
    if old[0] >= LO and old[1] <= HI:
        return None
    # Only the wide scatter offsets shrink; small ones shape a clump (a bush's +-2) and stay.
    wide = lambda m: max(abs(v) for a in ("x", "z") for v in rng(m[a])) >= SCATTER
    k = 1.0
    for mods, fp in ps:
        big = [m for m in mods if wide(m)]
        small = [m for m in mods if not wide(m)]
        room = -LO - fp - max(-reach(small, 0)[0], reach(small, 0)[1] - 15)   # each side has 16 blocks
        span = max(-reach(big, 0)[0], reach(big, 0)[1] - 15)
        if span and span > room:
            if room <= 0:
                raise Unsupported("footprint %d" % fp)
            k = min(k, room / span)
    seen = set()
    for mods, _ in ps:
        for m in mods:
            if id(m) in seen or not wide(m):
                continue
            seen.add(id(m))
            m["x"], m["z"] = scale(m["x"], k), scale(m["z"], k)
    new = (min(reach(m, f)[0] for m, f in ps), max(reach(m, f)[1] for m, f in ps))
    assert new[0] >= LO and new[1] <= HI, (new, k)
    return old, new, k


def dump(p, o):
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, indent=2, ensure_ascii=False)
        f.write("\n")


def main():
    changed, skipped = [], []
    for dp, _, fs in sorted(os.walk(os.path.join(pack, "data"))):
        if "/worldgen/placed_feature" not in dp.replace(os.sep, "/"):
            continue
        for fn in sorted(fs):
            p = os.path.join(dp, fn)
            o = json.load(open(p))
            if not any(short(m["type"]) == "in_square" for m in o.get("placement", [])):
                continue
            rel = os.path.relpath(p, pack)
            try:
                feat = o["feature"]
                if isinstance(feat, str):
                    # shared configured feature: edit it in its own file
                    fpath = path_of("feature", feat)
                    if not fpath:
                        continue
                    fo = json.load(open(fpath))
                    r = contain({"placement": o["placement"], "feature": fo})
                    if r:
                        dump(fpath, fo)
                else:
                    r = contain(o)
                    if r:
                        dump(p, o)
            except Unsupported as e:
                skipped.append((rel, str(e)))
                continue
            if r:
                changed.append((rel, *r))
    for rel, why in skipped:
        print(f"left alone ({why}): {rel}")
    for rel, old, new, k in changed:
        print(f"contained {old[0]:4d}..{old[1]:<4d} -> {new[0]:4d}..{new[1]:<4d} (x{k:.2f})  {rel}")
    print(f"{len(changed)} features contained")


main()
