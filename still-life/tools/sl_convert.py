"""Format-only conversion of Minecraft 1.21.8 (pack format 80) worldgen JSON
to Minecraft 26.3 (data pack format 121).

Every rule here was derived by diffing the vanilla 1.21.8 and 26.3 data
(see check_vanilla.py, which runs these converters over vanilla 1.21.8 and
compares the result to vanilla 26.3), or from the 26.3 codecs.

The functions are pure: they take parsed JSON and return parsed JSON.
"""

import copy
import math

MC = "minecraft:"


def ns(s):
    """Normalise a resource location to include its namespace."""
    if isinstance(s, str) and ":" not in s and not s.startswith("#"):
        return MC + s
    return s


def short(t):
    return ns(t)[len(MC):] if isinstance(t, str) and ns(t).startswith(MC) else t


# ---------------------------------------------------------------------------
# Block states and block state providers
# ---------------------------------------------------------------------------

def is_old_state(o):
    return isinstance(o, dict) and "Name" in o and set(o) <= {"Name", "Properties"}


# Blocks renamed between 1.21.8 and 26.3 that Still Life uses.
BLOCK_RENAMES = {MC + "chain": MC + "iron_chain"}


def state(o):
    """{"Name", "Properties"} -> {"id", "properties"} (BlockState.FULL_CODEC form)."""
    out = {"id": BLOCK_RENAMES.get(ns(o["Name"]), ns(o["Name"]))}
    if o.get("Properties"):
        out["properties"] = dict(o["Properties"])
    return out


PROVIDER_RENAMES = {
    "weighted_state_provider": "weighted",
    "randomized_int_state_provider": "randomized_int",
    "noise_provider": "noise",
    "noise_threshold_provider": "noise_threshold",
    "dual_noise_provider": "dual_noise",
    "rotated_block_provider": "rotated",
}


def noise_params(o):
    """Old {firstOctave, amplitudes} noise parameters -> 26.3 NormalNoise parameters.

    "normalize": "legacy" reproduces the pre-26.x normalisation exactly
    (NormalNoise.computeParityNormalizationFactor). This is also how Jayzet
    converted Lithosphere's noises for 26.3.
    """
    if not isinstance(o, dict) or "firstOctave" not in o:
        return o
    amps = list(o["amplitudes"])
    out = {"base_octave": o["firstOctave"], "octave_count": len(amps), "normalize": "legacy"}
    if any(a != 1.0 for a in amps):
        out["amplitude_modifiers"] = amps
    return out


# ---------------------------------------------------------------------------
# Generic recursive pass
# ---------------------------------------------------------------------------

def generic(o):
    """Rules that are safe to apply anywhere in worldgen JSON."""
    if isinstance(o, list):
        return [generic(x) for x in o]
    if not isinstance(o, dict):
        return o
    if is_old_state(o):
        return state(o)
    o = {k: generic(v) for k, v in o.items()}
    t = short(o.get("type"))
    if t == "simple_state_provider":
        return o["state"]
    if t in PROVIDER_RENAMES:
        o["type"] = MC + PROVIDER_RENAMES[t]
        if "noise" in o:
            o["noise"] = noise_params(o["noise"])
        if "slow_noise" in o:
            o["slow_noise"] = noise_params(o["slow_noise"])
    # The untyped 1.21.8 RuleBasedBlockStateProvider (disk "state_provider").
    if "type" not in o and "rules" in o and set(o) <= {"fallback", "rules"} and all(
        isinstance(r, dict) and "if_true" in r and "then" in r for r in o["rules"]
    ):
        o = {"type": MC + "rule_based", **o}
    if t == "random_offset":
        o = {"type": MC + "offset", "x": o["xz_spread"], "y": o["y_spread"], "z": o["xz_spread"]}
    return o


# ---------------------------------------------------------------------------
# Configured features -> features
# ---------------------------------------------------------------------------

SOIL_BENEATH_TREE_RULE = {
    "type": MC + "not",
    "predicate": {"type": MC + "matching_block_tag", "tag": MC + "cannot_replace_below_tree_trunk"},
}


def tri(spread):
    """random.nextInt(s + 1) - random.nextInt(s + 1) == trapezoid(-s, s, plateau 0)."""
    return {"type": MC + "trapezoid", "max": spread, "min": -spread, "plateau": 0}


def wrap_placed(feature, placement):
    """A Feature that places `feature` through `placement` from its own origin.

    26.3 removed random_patch / seagrass. A random_selector with no weighted
    entries always runs its default placed feature, so this reproduces the old
    feature exactly while keeping the feature's id (and every reference to it).
    """
    return {"type": MC + "random_selector", "features": [], "default": {"feature": feature, "placement": placement}}


def uni(lo, hi):
    return lo if lo == hi else {"type": MC + "uniform", "max_inclusive": hi, "min_inclusive": lo}


def spread_parts(s):
    """Exact decomposition of tri(s) = U{0..s} - U{0..s} into placement steps.

    26.3's offset placement only takes int providers within [-16, 16], while
    random_patch spreads were unbounded. Returns (fine, coarse):
      fine:   int providers to apply as consecutive offsets (independent, summed)
      coarse: None, or [(offset, weight)] to pick one of by weight (feature-level branch)
    """
    if s <= 16:
        return [tri(s)], None
    if s <= 32:
        # A - B == (A - h) + (h - B), both uniform and within +-16.
        h = s // 2
        return [uni(-h, s - h), uni(h - s, h)], None
    # U{0..n-1} == U{0..m-1} + m * U{0..k-1} (n = m k), so
    # tri(s) == tri(m - 1) + m * (C1 - C2) with C1 - C2 in [-(k-1), k-1] weighted k - |d|.
    n = s + 1
    m = max(d for d in range(1, 18) if n % d == 0)
    k = n // m
    fine = [tri(m - 1)] if m > 1 else []
    coarse = [(d * m, k - abs(d)) for d in range(-(k - 1), k)]
    return fine, coarse


def chain(axis, value):
    """Offsets along one axis summing to `value`, each within [-16, 16]."""
    out = []
    sign = 1 if value >= 0 else -1
    v = abs(value)
    while v > 0:
        step = min(16, v)
        out.append({"type": MC + "offset", "x": 0, "y": 0, "z": 0, axis: sign * step})
        v -= step
    return out


# Features the converter had to split out into their own files (id -> json),
# filled while converting; migrate.py writes them. CURRENT_ID is the id of
# the file being converted, used to name them.
EXTRA_FEATURES = {}
CURRENT_ID = [None]


def random_patch(f):
    inner = placed(f["feature"])
    xz, y = f.get("xz_spread", 7), f.get("y_spread", 3)
    parts = {"x": spread_parts(xz), "y": spread_parts(y), "z": spread_parts(xz)}
    fine_n = max(len(p[0]) for p in parts.values())
    offsets = []
    for i in range(fine_n):
        offsets.append({"type": MC + "offset", **{a: (p[0][i] if i < len(p[0]) else 0) for a, p in parts.items()}})
    pl = [{"type": MC + "count", "count": f.get("tries", 128)}] + offsets
    coarse = [(a, p[1]) for a, p in parts.items() if p[1]]
    if not coarse:
        return generic(wrap_placed(inner["feature"], pl + inner.get("placement", [])))
    if len(coarse) > 1 and not (len(coarse) == 2 and {c[0] for c in coarse} == {"x", "z"}):
        raise ValueError("coarse spread on more than one axis")
    if len(coarse) > 1:
        raise ValueError("xz spread > 32 not supported")
    axis, branches = coarse[0]
    target = inner["feature"]
    if isinstance(target, dict):
        # Referenced by every branch: give it its own file instead of copying it.
        n = sum(1 for k in EXTRA_FEATURES if k.startswith(CURRENT_ID[0] + "__patch_"))
        name = "%s__patch_%d" % (CURRENT_ID[0], n)
        EXTRA_FEATURES[name] = generic(target)
        target = name
    sel = {"type": MC + "weighted_random_selector", "features": [
        {"data": {"feature": target, "placement": chain(axis, v) + generic(inner.get("placement", []))}, "weight": w}
        for v, w in branches
    ]}
    return generic(wrap_placed(sel, pl))


def feature(o):
    """Convert one configured feature (inline or file). Returns a 26.3 feature."""
    if not isinstance(o, dict) or "type" not in o:
        return o  # a reference
    o = copy.deepcopy(o)
    cfg = o.pop("config", {})
    t = short(o["type"])
    f = {"type": ns(o["type"]), **cfg}

    if t == "random_patch":
        return random_patch(f)

    if t == "seagrass":
        p = float(f.get("probability", 0.0))
        tall_w = round(p * 1000)
        entries = []
        if tall_w > 0:
            entries.append({"data": {
                "feature": {"type": MC + "simple_block", "to_place": {"id": MC + "tall_seagrass", "properties": {"half": "lower"}}},
                "placement": [{"type": MC + "block_predicate_filter", "predicate": {"type": MC + "matching_blocks", "blocks": MC + "water", "offset": [0, 1, 0]}}],
            }, "weight": tall_w})
        if 1000 - tall_w > 0:
            entries.append({"data": {"feature": {"type": MC + "simple_block", "to_place": {"id": MC + "seagrass"}}, "placement": []}, "weight": 1000 - tall_w})
        sel = {"type": MC + "weighted_random_selector", "features": entries}
        return wrap_placed(sel, [
            {"type": MC + "offset", "x": tri(7), "y": 0, "z": tri(7)},
            {"type": MC + "heightmap", "heightmap": "OCEAN_FLOOR"},
            {"type": MC + "block_predicate_filter", "predicate": {"type": MC + "matching_blocks", "blocks": MC + "water"}},
        ])

    f = generic(f)

    if t == "tree":
        dirt = f.pop("dirt_provider", {"id": MC + "dirt"})
        force = f.pop("force_dirt", False)
        if force:
            f["below_trunk_provider"] = dirt
        elif dirt == {"id": MC + "dirt"}:
            f["below_trunk_provider"] = MC + "soil_beneath_tree"
        else:
            f["below_trunk_provider"] = {"type": MC + "rule_based", "rules": [{"if_true": SOIL_BENEATH_TREE_RULE, "then": dirt}]}
        if "root_placer" in f:
            pass
        f["decorators"] = [decorator(d) for d in f.get("decorators", [])]
    elif t == "geode":
        for k in ("outer_wall_distance", "distribution_points", "point_offset"):
            v = f.get(k)
            if isinstance(v, dict) and "value" in v:
                # Pre-1.21.5 {"type", "value": {...}} int provider: invalid in
                # 1.21.8, where the geode codec fell back to the default
                # (fieldOf(...).orElse). 26.3 rejects it, so drop it to keep
                # 0.3's behaviour.
                del f[k]
    elif t in ("huge_brown_mushroom", "huge_red_mushroom"):
        f.setdefault("can_place_on", {"type": MC + "matching_block_tag", "tag": MC + t + "_can_place_on"})
    elif t == "fallen_tree":
        f["stump_decorators"] = [decorator(d) for d in f.get("stump_decorators", [])]
        f["log_decorators"] = [decorator(d) for d in f.get("log_decorators", [])]
    elif t in ("random_selector",):
        f["features"] = [{**e, "feature": placed(e["feature"])} for e in f["features"]]
        f["default"] = placed(f["default"])
    elif t == "simple_random_selector":
        fs = f["features"]
        f["features"] = [placed(x) for x in fs] if isinstance(fs, list) else placed(fs)
    elif t == "random_boolean_selector":
        f["feature_true"] = placed(f["feature_true"])
        f["feature_false"] = placed(f["feature_false"])
    elif t in ("vegetation_patch", "waterlogged_vegetation_patch"):
        f["vegetation_feature"] = placed(f["vegetation_feature"])
    return f


def decorator(d):
    if short(d.get("type", "")) == "alter_ground":
        # 1.21.8 AlterGroundDecorator only replaced a block when
        # Feature.isGrassOrDirt (the #minecraft:dirt tag) matched it. 26.3
        # replaces wherever the provider yields a state, and vanilla moves the
        # check into the provider (podzol_beneath_tree), so a plain provider
        # paints rings of soil in the air 2 blocks above the trunk base.
        d = {**d, "provider": {"type": MC + "rule_based", "rules": [
            {"if_true": {"type": MC + "matching_block_tag", "tag": MC + "dirt"}, "then": d["provider"]},
        ]}}
    return d


# ---------------------------------------------------------------------------
# Placed features
# ---------------------------------------------------------------------------

def placed(o):
    if not isinstance(o, dict):
        return o  # reference
    o = copy.deepcopy(o)
    out = {"feature": feature(o["feature"]), "placement": generic(o.get("placement", []))}
    return out


# ---------------------------------------------------------------------------
# Carvers
# ---------------------------------------------------------------------------

def carver(o):
    o = copy.deepcopy(o)
    cfg = o.pop("config", {})
    t = short(o["type"])
    for k in ("debug_settings", "lava_level", "replaceable", "aquifers_enabled"):
        cfg.pop(k, None)
    out = {"type": ns(o["type"])}
    if t == "cave" or t == "nether_cave":
        y_scale = cfg.pop("yScale")
        out.update(cfg)
        # Hard-coded in 1.21.8 CaveWorldCarver, data-driven in 26.3.
        out.setdefault("count", {"type": MC + "very_biased_to_bottom", "max_inclusive": 14, "min_inclusive": 0})
        out.setdefault("thickness", {"type": MC + "trapezoid", "max": 3.0, "min": 0.0, "plateau": 1.0})
        out.setdefault("weird_thickness_bias", True)
        out["room_vertical_radius_multiplier"] = y_scale
    elif t == "canyon":
        y_scale = cfg.pop("yScale")
        out.update(cfg)
        out["shape"] = {**out["shape"], "y_scale": y_scale}
    else:
        raise ValueError("unknown carver type " + t)
    return generic(out)


# ---------------------------------------------------------------------------
# Noises
# ---------------------------------------------------------------------------

def noise(o):
    return noise_params(o)


# ---------------------------------------------------------------------------
# Density functions
# ---------------------------------------------------------------------------

DF_BINARY = {"add", "mul", "min", "max"}
DF_UNARY = {"abs", "square", "cube", "half_negative", "quarter_negative", "squeeze"}


def density(o):
    """1.21.8 density function -> 26.3 density function.

    Rules from diffing Lithosphere 1.9's base data with its overlay_26.3 (the
    same author's own port) and the 26.3 DensityFunctions codecs.
    """
    if isinstance(o, list):
        return [density(x) for x in o]
    if not isinstance(o, dict):
        return o
    if "type" not in o:
        return {k: density(v) for k, v in o.items()}
    t = short(o["type"])
    o = dict(o)
    if t in DF_BINARY:
        return {"type": o["type"], "left": density(o["argument1"]), "right": density(o["argument2"])}
    if t in DF_UNARY:
        return {"type": o["type"], "input": density(o["argument"])}
    if t in ("flat_cache", "cache_2d", "cache_once", "cache_all_in_cell"):
        inner = density(o["argument"])
        # flat_cache(cache_2d(x)) and friends all become a single "cache".
        if isinstance(inner, dict) and short(inner.get("type")) == "cache":
            return inner
        return {"type": MC + "cache", "input": inner}
    if t == "interpolated":
        raise ValueError("interpolated needs cell sizes; port by hand")
    if t == "spline":
        return {"type": o["type"], "spline": spline(o["spline"])}
    if t == "clamp":
        return {"type": o["type"], "input": density(o["input"]), "min": o["min"], "max": o["max"]}
    if t == "range_choice":
        return {
            "type": o["type"], "input": density(o["input"]),
            "min_inclusive": o["min_inclusive"], "max_exclusive": o["max_exclusive"],
            "when_in_range": density(o["when_in_range"]), "when_out_of_range": density(o["when_out_of_range"]),
        }
    if t == "noise":
        return o
    if t == "constant":
        return o["argument"]
    if not C_is_vanilla(o["type"]):
        # Modded density functions (e.g. moredfs:z) are left alone; rebase.py
        # replaces the ones Still Life uses.
        return o
    raise ValueError("density function type not handled: " + str(o["type"]))


def C_is_vanilla(t):
    return ns(t).startswith(MC)


def spline(s):
    if not isinstance(s, dict):
        return s
    return {
        "coordinate": density(s["coordinate"]),
        "points": [{**p, "value": spline(p["value"])} for p in s["points"]],
    }


# ---------------------------------------------------------------------------
# Biomes
# ---------------------------------------------------------------------------

def hexcolor(v):
    return "#%06x" % (v & 0xFFFFFF)


DEFAULT_OVERWORLD_MUSIC = {
    "creative": {"max_delay": 24000, "min_delay": 12000, "sound": MC + "music.creative"},
    "default": {"max_delay": 24000, "min_delay": 12000, "sound": MC + "music.game"},
}
UNDERWATER_MUSIC = {"max_delay": 24000, "min_delay": 12000, "sound": MC + "music.under_water"}
DEFAULT_MOOD = {"block_search_extent": 8, "offset": 2.0, "sound": MC + "ambient.cave", "tick_delay": 6000}


def biome(o, tags=frozenset()):
    """Convert a 1.21.8 biome. `tags` is the set of removed vanilla biome tags
    (has_closer_water_fog, increased_fire_burnout, plays_underwater_music,
    snow_golem_melts, without_patrol_spawns) the biome belonged to in 1.21.8;
    26.3 replaced those tags with environment attributes on the biome."""
    o = copy.deepcopy(o)
    e = o.pop("effects", {})
    attrs = {}

    music = e.pop("music", None)
    if music:
        if len(music) != 1:
            raise ValueError("weighted biome music with >1 entry is not supported")
        m = dict(music[0]["data"])
        m.pop("replace_current_music", None)
        bg = {"default": m}
    else:
        bg = None
    if "plays_underwater_music" in tags:
        bg = dict(bg) if bg else copy.deepcopy(DEFAULT_OVERWORLD_MUSIC)
        bg["underwater"] = dict(UNDERWATER_MUSIC)
    if music == [] and bg is None:
        bg = {}
    if bg is not None:
        attrs[MC + "audio/background_music"] = bg

    amb = {}
    mood = e.pop("mood_sound", None)
    if "ambient_sound" in e:
        amb["loop"] = e.pop("ambient_sound")
    if "additions_sound" in e:
        amb["additions"] = e.pop("additions_sound")
    if mood is not None and (amb or mood != DEFAULT_MOOD):
        amb["mood"] = mood
    if amb:
        attrs[MC + "audio/ambient_sounds"] = amb

    vol = e.pop("music_volume", 1.0)
    if vol != 1.0:
        attrs[MC + "audio/music_volume"] = vol

    if "creature_spawn_probability" in o:
        attrs[MC + "gameplay/creature_world_gen_spawn_probability"] = o.pop("creature_spawn_probability")
    if "increased_fire_burnout" in tags:
        attrs[MC + "gameplay/increased_fire_burnout"] = True
    attrs[MC + "gameplay/natural_mob_spawns"] = {
        "argument": {"spawn_costs": o.pop("spawn_costs", {}), "spawns_by_category": spawners(o.pop("spawners", {}))},
        "modifier": "overlay",
    }
    if "snow_golem_melts" in tags:
        attrs[MC + "gameplay/snow_golem_melts"] = True
    if "without_patrol_spawns" in tags:
        attrs[MC + "gameplay/can_pillager_patrol_spawn"] = False

    if "particle" in e:
        p = e.pop("particle")
        attrs[MC + "visual/ambient_particles"] = {
            "argument": [{"particle": p["options"], "probability": p["probability"]}], "modifier": "append"}
    # Overworld defaults now live on the overworld dimension type; vanilla
    # omits biome attributes that equal them, and so do we.
    # (#c0d8ff is the overworld dimension type's fog colour, #050533 the
    # attribute's built-in water fog default.)
    fog = e.pop("fog_color", None)
    if fog is not None and fog != 0xC0D8FF:
        attrs[MC + "visual/fog_color"] = hexcolor(fog)
    if "sky_color" in e:
        attrs[MC + "visual/sky_color"] = hexcolor(e.pop("sky_color"))
    wfog = e.pop("water_fog_color", None)
    if wfog is not None and wfog != 0x050533:
        attrs[MC + "visual/water_fog_color"] = hexcolor(wfog)
    if "has_closer_water_fog" in tags:
        attrs[MC + "visual/water_fog_end_distance"] = {"argument": 0.85, "modifier": "multiply"}

    eff = {}
    for k in ("dry_foliage_color", "foliage_color", "grass_color", "water_color"):
        if k in e:
            eff[k] = hexcolor(e.pop(k))
    if "grass_color_modifier" in e:
        eff["grass_color_modifier"] = e.pop("grass_color_modifier")
    if e:
        raise ValueError("unconverted biome effects: %s" % sorted(e))

    out = {"attributes": dict(sorted(attrs.items()))}
    out.update(o)
    out["effects"] = dict(sorted(eff.items()))
    return dict(sorted(out.items()))


def spawners(by_cat):
    """{"minCount", "maxCount"} -> "count" (int or uniform); empty categories dropped."""
    out = {}
    for cat, entries in by_cat.items():
        conv = []
        for x in entries:
            lo, hi = x["minCount"], x["maxCount"]
            count = lo if lo == hi else {"type": MC + "uniform", "max_inclusive": hi, "min_inclusive": lo}
            conv.append({"type": x["type"], "count": count, "weight": x["weight"]})
        if conv:
            out[cat] = conv
    return out


REMOVED_BIOME_TAGS = (
    "has_closer_water_fog", "increased_fire_burnout", "plays_underwater_music",
    "snow_golem_melts", "without_patrol_spawns",
)


# ---------------------------------------------------------------------------
# Noise settings pieces
# ---------------------------------------------------------------------------

def material_rule(o):
    """1.21.8 surface rule -> 26.3 material rule (only block states changed)."""
    return generic(o)
