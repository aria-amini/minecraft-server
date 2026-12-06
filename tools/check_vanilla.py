"""Run the converters over vanilla 1.21.8 data and diff against vanilla 26.3.

Usage: python3 -I tools/check_vanilla.py <mc1218 data root> <mc263 data root> [kind]

Each root is a directory holding data/minecraft/... extracted from the
client jar. Prints, per file, the JSON paths where the converted 1.21.8 file
differs from the 26.3 one. Differences that are vanilla content changes
(not format changes) are expected; the point is to spot format rules the
converter is missing.
"""

import collections
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sl_convert as C  # noqa: E402


def load(p):
    with open(p) as f:
        return json.load(f)


def norm(o):
    """Normalise numbers and namespaces so cosmetic differences vanish."""
    if isinstance(o, dict) and set(o) == {"id"} and isinstance(o["id"], str):
        return C.ns(o["id"])
    if isinstance(o, dict):
        return {k: (C.ns(v) if k in ("type", "predicate_type") else norm(v)) for k, v in o.items()}
    if isinstance(o, list):
        return [norm(x) for x in o]
    if isinstance(o, bool):
        return o
    if isinstance(o, (int, float)):
        return float(o)
    return o


def diff(a, b, path="", out=None):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                out.append(("added", path + "/" + k))
            elif k not in b:
                out.append(("removed", path + "/" + k))
            else:
                diff(a[k], b[k], path + "/" + k, out)
    elif isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for i, (x, y) in enumerate(zip(a, b)):
            diff(x, y, path + "[%d]" % i, out)
    elif a != b:
        out.append(("changed", path, json.dumps(a)[:150], json.dumps(b)[:150]))
    return out


def tag_members(root, tag, seen=None):
    seen = set() if seen is None else seen
    p = os.path.join(root, "data/minecraft/tags/worldgen/biome", tag + ".json")
    res = set()
    for v in load(p)["values"]:
        v = v if isinstance(v, str) else v["id"]
        if v.startswith("#"):
            t = v[1:].split(":")[1]
            if t not in seen:
                seen.add(t)
                res |= tag_members(root, t, seen)
        else:
            res.add(C.ns(v))
    return res


def main():
    old, new = sys.argv[1], sys.argv[2]
    kinds = sys.argv[3:] or ["feature", "placed", "carver", "noise", "biome"]
    W = "data/minecraft/worldgen/"
    jobs = {
        "feature": ("configured_feature", "feature", C.feature),
        "placed": ("placed_feature", "placed_feature", C.placed),
        "carver": ("configured_carver", "carver", C.carver),
        "noise": ("noise", "noise", C.noise),
        "biome": ("biome", "biome", None),
    }
    btags = {t: tag_members(old, t) for t in C.REMOVED_BIOME_TAGS}
    summary = collections.Counter()
    for kind in kinds:
        od, nd, fn = jobs[kind]
        for f in sorted(os.listdir(old + "/" + W + od)):
            np_ = os.path.join(new, W, nd, f)
            if not f.endswith(".json") or not os.path.exists(np_):
                continue
            src = load(os.path.join(old, W, od, f))
            try:
                if kind == "biome":
                    bid = "minecraft:" + f[:-5]
                    got = C.biome(src, {t for t, m in btags.items() if bid in m})
                else:
                    got = fn(src)
            except Exception as e:  # noqa: BLE001
                print("ERROR", kind, f, repr(e))
                summary["error"] += 1
                continue
            d = diff(norm(got), norm(load(np_)))
            summary["files"] += 1
            if d:
                summary["differ"] += 1
                print("==", kind, f)
                for x in d[:12]:
                    print("   ", *x)
    print(dict(summary))


if __name__ == "__main__":
    main()
