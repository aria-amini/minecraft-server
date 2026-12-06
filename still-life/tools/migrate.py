"""Mechanical (format-only) port of Still Life 0.3 (MC 1.21.8) to MC 26.3.

Usage:
  python3 -I tools/migrate.py --src <Still Life 0.3 pack dir> \
      --old <vanilla 1.21.8 data root> --new <vanilla 26.3 data root> --out <dir>

<vanilla ... data root> is a directory containing data/minecraft/... extracted
from the matching client jar (`unzip client.jar 'data/*'`).

Writes the converted pack to --out. Files whose port needs judgment (the
overworld noise_settings and the overworld/erosion density function, which
must be rebuilt on top of Lithosphere 26.3) are skipped here; rebase.py
produces them. Everything else is converted by the rules in sl_convert.py.
"""

import argparse
import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sl_convert as C  # noqa: E402

PACK_FORMAT = 121  # data_major of 26.3 (version.json "pack_version")

# Handled by rebase.py (judgment, not format).
REBASED = {
    "data/minecraft/worldgen/noise_settings/overworld.json",
    "data/minecraft/worldgen/density_function/overworld/erosion.json",
}
# Unreferenced leftovers in 0.3 that would still have to parse in 26.3.
DROPPED = {
    "data/minecraft/worldgen/noise_settings/overworld_old.json",
}


def load(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def dump(p, o):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(o, f, indent=2, ensure_ascii=False)
        f.write("\n")


class Tags:
    """Biome tag resolution over vanilla 1.21.8 + the pack (pack wins / appends)."""

    def __init__(self, old_root, src_root):
        self.roots = [old_root, src_root]

    def _values(self, tag):
        nsp, path = C.ns(tag).split(":", 1)
        vals = []
        for r in self.roots:
            p = os.path.join(r, "data", nsp, "tags/worldgen/biome", path + ".json")
            if os.path.exists(p):
                d = load(p)
                if d.get("replace"):
                    vals = []
                vals += d["values"]
        return vals

    def members(self, tag, seen=None):
        seen = set() if seen is None else seen
        out = set()
        for v in self._values(tag):
            v = v if isinstance(v, str) else v["id"]
            if v.startswith("#"):
                if v not in seen:
                    seen.add(v)
                    out |= self.members(v[1:], seen)
            else:
                out.add(C.ns(v))
        return out


def rel_id(rel, base):
    """data/<ns>/<base>/<path>.json -> ns:path"""
    parts = rel.split("/")
    nsp = parts[1]
    path = "/".join(parts[2 + len(base.split("/")):])[:-5]
    return nsp + ":" + path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--old", required=True)
    ap.add_argument("--new", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if os.path.exists(a.out):
        shutil.rmtree(a.out)
    tags = Tags(a.old, a.src)
    removed_tag_members = {t: tags.members("minecraft:" + t) for t in C.REMOVED_BIOME_TAGS}

    for root, _, files in os.walk(a.src):
        for fn in sorted(files):
            sp = os.path.join(root, fn)
            rel = os.path.relpath(sp, a.src).replace(os.sep, "/")
            if rel in REBASED or rel in DROPPED:
                continue
            if not rel.startswith("data/"):
                if rel == "pack.mcmeta":
                    continue
                os.makedirs(os.path.dirname(os.path.join(a.out, rel)) or a.out, exist_ok=True)
                shutil.copyfile(sp, os.path.join(a.out, rel))
                continue
            parts = rel.split("/")
            kind = "/".join(parts[2:4]) if parts[2] == "worldgen" else parts[2]
            if kind == "worldgen/biome_colors.json":
                kind = "c-biome-colors"
            out_rel = rel
            o = load(sp)
            if kind == "worldgen/biome":
                bid = rel_id(rel, "worldgen/biome")
                o = C.biome(o, {t for t, m in removed_tag_members.items() if bid in m})
            elif kind == "worldgen/configured_feature":
                out_rel = rel.replace("/worldgen/configured_feature/", "/worldgen/feature/", 1)
                C.CURRENT_ID[0] = rel_id(rel, "worldgen/configured_feature")
                o = C.feature(o)
            elif kind == "worldgen/placed_feature":
                C.CURRENT_ID[0] = rel_id(rel, "worldgen/placed_feature").replace(":", ":placed/", 1)
                o = C.placed(o)
            elif kind == "worldgen/configured_carver":
                out_rel = rel.replace("/worldgen/configured_carver/", "/worldgen/carver/", 1)
                o = C.carver(o)
            elif kind == "worldgen/noise":
                o = C.noise(o)
            elif kind == "worldgen/density_function":
                o = C.density(o)
            elif kind == "worldgen/noise_settings":
                raise SystemExit("unexpected noise_settings " + rel)
            elif kind == "tags" and parts[3:5] == ["worldgen", "biome"] and parts[1] == "minecraft" \
                    and fn[:-5] in C.REMOVED_BIOME_TAGS and len(parts) == 6:
                # 26.3 replaced these tags with biome attributes (see C.biome).
                continue
            elif kind == "wolf_variant":
                # 26.3 added required baby textures; take them from vanilla.
                van = load(os.path.join(a.new, rel))
                o = {**van, "spawn_conditions": o["spawn_conditions"]}
            elif kind in ("tags", "dimension", "c-biome-colors"):
                o = C.generic(o)
            else:
                raise SystemExit("no converter for " + rel)
            dump(os.path.join(a.out, out_rel), o)

    for fid, o in sorted(C.EXTRA_FEATURES.items()):
        nsp, path = fid.split(":", 1)
        dump(os.path.join(a.out, "data", nsp, "worldgen/feature", path + ".json"), o)

    dump(os.path.join(a.out, "pack.mcmeta"), {
        "pack": {
            "description": "Still Life by Jayzet, ported to 26.3",
            "min_format": PACK_FORMAT,
            "max_format": PACK_FORMAT,
        }
    })


if __name__ == "__main__":
    main()
