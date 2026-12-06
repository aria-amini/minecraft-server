"""Judgment step of the port: rebuild Still Life's overrides of Lithosphere's
terrain files on top of Lithosphere 26.3, and drop the More Density Functions
dependency.

Usage:
  python3 -I tools/rebase.py --src <Still Life 0.3 dir> --litho17 <Lithosphere 1.7 jar root> \
      --litho19 <Lithosphere 1.9 jar root> --out <ported pack dir (output of migrate.py)>

What it writes (see PORTING.md, "Upstream notes"):

* data/minecraft/worldgen/noise_settings/overworld.json
  Lithosphere 1.9's overlay_26.3 overworld noise settings, with the three
  things Still Life 0.3 changed relative to Lithosphere 1.7 re-applied:
    - noise_router.temperature / vegetation -> still_life:temperature / vegetation
    - the surface rule -> still_life:overworld material rule (below)
    - spawn_target continentalness ranges
* data/still_life/worldgen/material_rule/overworld.json
  Still Life's 1.21.8 surface rule, block states converted, with vanilla's
  copper and iron ore vein rules inserted after the bedrock floor (26.3 moved
  ore veins from noise_settings.ore_veins_enabled into the material rule).
* data/minecraft/worldgen/density_function/overworld/erosion.json
  Still Life's two-halves erosion remap applied to Lithosphere 1.9's
  (26.3) erosion instead of Lithosphere 1.7's.
* moredfs:z (More Density Functions mod, which has no 26.x build) replaced
  by a vanilla minecraft:gradient along z.
"""

import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sl_convert as C  # noqa: E402
from migrate import dump, load  # noqa: E402

MC = "minecraft:"

# Exact block z within +-1,000,000 (factor 1.0), clamped beyond. Values are
# limited to +-1e6 by DensityFunctions.NOISE_VALUE_CODEC. Still Life only uses
# z for its latitude bands, which saturate long before |z| = 1e6.
Z_GRADIENT = {
    "type": MC + "gradient", "axis": "z", "tiling": "clamp_to_edge",
    "from_coordinate": -1000000, "to_coordinate": 1000000,
    "from_value": -1000000.0, "to_value": 1000000.0,
}


def replace_moredfs(o):
    if isinstance(o, list):
        return [replace_moredfs(x) for x in o]
    if isinstance(o, dict):
        if o.get("type") == "moredfs:z":
            return copy.deepcopy(Z_GRADIENT)
        return {k: replace_moredfs(v) for k, v in o.items()}
    return o


# biome_is is a registry-checked HolderSet in 26.3 (it was a list of plain
# keys in 1.21.8, where unknown ids were silently ignored).
VANILLA_OVERWORLD_EXTRA = set()


def pack_biomes(out):
    res = []
    data = os.path.join(out, "data")
    for nsp in sorted(os.listdir(data)):
        d = os.path.join(data, nsp, "worldgen/biome")
        if os.path.isdir(d):
            for dp, _, fs in os.walk(d):
                for f in fs:
                    res.append(nsp + ":" + os.path.relpath(os.path.join(dp, f), d).replace(os.sep, "/")[:-5])
    return res


def drop_unknown_biomes(o, known):
    if isinstance(o, list):
        return [drop_unknown_biomes(x, known) for x in o]
    if not isinstance(o, dict):
        return o
    o = {k: drop_unknown_biomes(v, known) for k, v in o.items()}
    if C.short(o.get("type")) == "biome":
        ids = o["biome_is"] if isinstance(o["biome_is"], list) else [o["biome_is"]]
        keep = [b for b in ids if C.ns(b) in known or not C.ns(b).startswith("still_life:")]
        for b in ids:
            if b not in keep:
                print("material rule: dropping unknown biome %s (ignored in 1.21.8, an error in 26.3)" % b)
        o["biome_is"] = keep
    return o


def unwrap_cache(df):
    while isinstance(df, dict) and C.short(df.get("type")) == "cache":
        df = df["input"]
    return df


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--litho17", required=True)
    ap.add_argument("--litho19", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    W = "data/minecraft/worldgen/"
    L19 = os.path.join(a.litho19, "overlay_26.3")

    # --- moredfs:z -------------------------------------------------------
    dfdir = os.path.join(a.out, "data/still_life/worldgen/density_function")
    for f in sorted(os.listdir(dfdir)):
        p = os.path.join(dfdir, f)
        o = load(p)
        n = replace_moredfs(o)
        if n != o:
            dump(p, n)

    # --- noise settings ---------------------------------------------------
    sl = load(os.path.join(a.src, W, "noise_settings/overworld.json"))
    l17 = load(os.path.join(a.litho17, W, "noise_settings/overworld.json"))
    ns = load(os.path.join(L19, W, "noise_settings/overworld.json"))

    # Sanity: Still Life 0.3 = Lithosphere 1.7 + exactly these changes.
    changed = sorted(k for k in set(sl) | set(l17) if sl.get(k) != l17.get(k))
    assert changed == ["noise_router", "spawn_target", "surface_rule"], changed
    rchanged = sorted(k for k in sl["noise_router"] if sl["noise_router"][k] != l17["noise_router"][k])
    assert rchanged == ["temperature", "vegetation"], rchanged

    ns["noise_router"]["temperature"] = sl["noise_router"]["temperature"]
    ns["noise_router"]["vegetation"] = sl["noise_router"]["vegetation"]
    for e in ns["debug_functions"]:
        if e["label"] == "T":
            e["function"] = sl["noise_router"]["temperature"]
        elif e["label"] == "V":
            e["function"] = sl["noise_router"]["vegetation"]
    ns["material_rule"] = "still_life:overworld"

    # spawn_target: map 1.21.8 climate names onto the 26.3 density-function keys.
    key = {
        "temperature": sl["noise_router"]["temperature"],
        "humidity": sl["noise_router"]["vegetation"],
        "continentalness": MC + "overworld/continents",
        "erosion": MC + "overworld/erosion",
        "weirdness": MC + "overworld/ridges",
    }
    st = []
    for p in sl["spawn_target"]:
        assert p.get("depth", 0) == 0 and p.get("offset", 0) == 0, p
        st.append({key[k]: v for k, v in p.items() if k in key})
    ns["spawn_target"] = [dict(sorted(x.items())) for x in st]
    dump(os.path.join(a.out, W, "noise_settings/overworld.json"), ns)

    # --- material rule ----------------------------------------------------
    rule = drop_unknown_biomes(C.material_rule(sl["surface_rule"]), set(pack_biomes(a.out)) | VANILLA_OVERWORLD_EXTRA)
    seq = rule["sequence"]
    assert C.short(seq[0]["if_true"]["type"]) == "vertical_gradient" and seq[0]["if_true"]["random_name"] == MC + "bedrock_floor"
    # Lithosphere 1.9 injects vanilla's sulfur_caves biome near its volcanoes
    # (lithostitched biome_injector, also in Still Life worlds). Vanilla gives
    # that biome its sulfur bands through the overworld material rule, which
    # Still Life replaces, so add the band rule for that biome too.
    sulfur = {
        "type": MC + "condition",
        "if_true": {"type": MC + "biome", "biome_is": MC + "sulfur_caves"},
        "then_run": MC + "overworld/sulfur_cave_bands",
    }
    rule["sequence"] = [seq[0], MC + "overworld/copper_ore_vein", MC + "overworld/iron_ore_vein", sulfur] + seq[1:]
    dump(os.path.join(a.out, "data/still_life/worldgen/material_rule/overworld.json"), rule)

    # --- carvers --------------------------------------------------------------
    # Lithosphere 1.9 sets every overworld carver it overrides to probability 0
    # on 26.3 (its <=26.2 overlay keeps cave 0.01 / canyon 0.01 / extra 0.45).
    # Still Life overrides the same three files. Mirror Lithosphere where Still
    # Life only tuned Lithosphere's carver (canyon: 0.0075 vs Lithosphere's
    # 0.01); keep Still Life's own deep-canyon "cave" carver (its own design,
    # Lithosphere's cave was already 0) and cave_extra_underground (already 0).
    cdir = os.path.join(a.out, W, "carver")
    l19c = load(os.path.join(L19, W, "carver/canyon.json"))
    assert l19c["probability"] == 0.0
    can = load(os.path.join(cdir, "canyon.json"))
    can["probability"] = 0.0
    dump(os.path.join(cdir, "canyon.json"), can)

    # --- erosion ------------------------------------------------------------
    sl_ero = C.density(load(os.path.join(a.src, W, "density_function/overworld/erosion.json")))
    l19_ero = load(os.path.join(L19, W, "density_function/overworld/erosion.json"))
    body = unwrap_cache(sl_ero)
    # Still Life: add(range_choice(trenches -> +-0.5), mul(clamp(-1, 1, <Lithosphere erosion>), 0.49))
    assert C.short(body["type"]) == "add" and C.short(body["left"]["type"]) == "range_choice"
    mul = body["right"]
    assert C.short(mul["type"]) == "mul" and mul["right"] == 0.49 and C.short(mul["left"]["type"]) == "clamp"
    mul["left"]["input"] = unwrap_cache(l19_ero)
    dump(os.path.join(a.out, W, "density_function/overworld/erosion.json"), {"type": MC + "cache", "input": body})


if __name__ == "__main__":
    main()
