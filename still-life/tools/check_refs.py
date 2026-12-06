"""Static reference check for the ported pack.

Usage: python3 -I tools/check_refs.py <pack dir> <vanilla 26.3 data root> \
          <26.3 reports dir> <lithosphere data root>...

Each data root holds data/<namespace>/... (Lithosphere: pass the jar root and
its overlay_26.x directories). <reports dir> is the output of the 26.3 server
data generator (`--reports`), used for blocks and built-in registries.

Reports:
  * resource locations that resolve in no registry or tag directory
  * biome feature lists / carvers / placed "feature" fields pointing at the
    wrong registry
  * block states with unknown blocks, properties or property values
"""

import json
import os
import re
import sys

RL = re.compile(r"^#?[a-z0-9_.-]+:[a-z0-9_./-]+$")


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def ids_in(root):
    """{registry dir: set(ids)} for one data root; tags are '#ns:path' under 'tags/<reg>'."""
    out = {}
    data = os.path.join(root, "data")
    if not os.path.isdir(data):
        return out
    for nsp in os.listdir(data):
        nroot = os.path.join(data, nsp)
        for dp, _, fs in os.walk(nroot):
            for f in fs:
                if not f.endswith(".json"):
                    continue
                parts = os.path.relpath(os.path.join(dp, f), nroot).replace(os.sep, "/")[:-5].split("/")
                if parts[0] == "tags":
                    n = 3 if parts[1] == "worldgen" else 2
                    prefix = "#"
                elif parts[0] == "worldgen":
                    n, prefix = 2, ""
                else:
                    n, prefix = 1, ""
                if len(parts) <= n:
                    continue
                out.setdefault("/".join(parts[:n]), set()).add(prefix + nsp + ":" + "/".join(parts[n:]))
    return out


def merge(dst, src):
    for k, v in src.items():
        dst.setdefault(k, set()).update(v)


def main():
    pack, van, reports = sys.argv[1:4]
    extra = sys.argv[4:]
    known = {}
    for r in [van, pack] + extra:
        merge(known, ids_in(r))
    # Built-in registries from the reports (blocks, sounds, particles, ...).
    regs = load(os.path.join(reports, "registries.json"))
    for name, reg in regs.items():
        known.setdefault("builtin/" + name.split(":")[1], set()).update(reg["entries"])
    blocks = load(os.path.join(reports, "blocks.json"))
    everything = set().union(*known.values())

    problems = []

    def need(reg, val, where):
        if val not in known.get(reg, ()):
            problems.append("%s: %s not in %s" % (where, val, reg))

    def check_state(o, where):
        bid = o["id"]
        b = blocks.get(bid if ":" in bid else "minecraft:" + bid)
        if b is None:
            problems.append("%s: unknown block %s" % (where, bid))
            return
        props = b.get("properties", {})
        for k, v in o.get("properties", {}).items():
            if k not in props:
                problems.append("%s: %s has no property %s" % (where, bid, k))
            elif str(v) not in props[k]:
                problems.append("%s: %s.%s=%s invalid" % (where, bid, k, v))

    def walk(o, where, parent_key=None):
        if isinstance(o, dict):
            if "id" in o and isinstance(o["id"], str) and set(o) <= {"id", "properties"}:
                check_state(o, where)
            for k, v in o.items():
                walk(v, where, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, where, parent_key)
        elif isinstance(o, str) and parent_key == "tag":
            if "#" + (o if ":" in o else "minecraft:" + o) not in everything:
                problems.append("%s: unresolved tag #%s" % (where, o))
        elif isinstance(o, str) and RL.match(o) and parent_key not in ("type", "predicate_type", "label", "random_name", "angry", "tame", "wild"):
            if o not in everything:
                problems.append("%s: unresolved %s (key %s)" % (where, o, parent_key))

    for dp, _, fs in os.walk(os.path.join(pack, "data")):
        for f in sorted(fs):
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, pack).replace(os.sep, "/")
            if not f.endswith(".json"):
                continue
            o = load(p)
            if re.match(r"data/[^/]+/worldgen/biome/", rel):
                for step in o["features"]:
                    for x in step:
                        need("worldgen/placed_feature", x, rel)
                for x in o["carvers"] if isinstance(o["carvers"], list) else [o["carvers"]]:
                    need("worldgen/carver", x, rel)
            if re.match(r"data/[^/]+/worldgen/placed_feature/", rel) and isinstance(o["feature"], str):
                need("worldgen/feature", o["feature"], rel)
            if "/tags/block/" in rel:
                for v in o["values"]:
                    v = v if isinstance(v, str) else v["id"]
                    if v.startswith("#"):
                        need("tags/block", v, rel)
                    elif ("minecraft:" + v if ":" not in v else v) not in blocks:
                        problems.append("%s: unknown block %s" % (rel, v))
                continue
            m = re.match(r"data/[^/]+/tags/(worldgen/[a-z_]+|[a-z_]+)/", rel)
            if m:
                reg = m.group(1)
                for v in o["values"]:
                    req = True
                    if not isinstance(v, str):
                        req = v.get("required", True)
                        v = v["id"]
                    if not req:
                        continue
                    if v.startswith("#"):
                        need("tags/" + reg, v, rel)
                    elif reg.startswith("worldgen/"):
                        need(reg, v, rel)
                continue
            walk(o, rel)

    for p in sorted(set(problems)):
        print(p)
    print("%d problems" % len(set(problems)))


if __name__ == "__main__":
    main()
