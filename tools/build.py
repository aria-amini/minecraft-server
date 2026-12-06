"""Reproducible build of the datapack zip and the Fabric mod jar.

Usage: python3 -I tools/build.py [--pack datapack] [--dist dist]

Both archives have entries sorted by path, a fixed timestamp
(SOURCE_DATE_EPOCH, default 2026-01-01 00:00:00 UTC), fixed permissions and
deflate level 9, so the same input always produces byte-identical output.

* dist/StillLife-26.3-port.zip   world datapack (pack.mcmeta + pack.png + data/)
* dist/still-life-26.3-port.jar  Fabric mod: the same files plus fabric.mod.json,
                                 loaded automatically like Still Life's "+mod" builds.
"""

import argparse
import hashlib
import json
import os
import time
import zipfile

MOD_JSON = {
    "schemaVersion": 1,
    "id": "still_life_port",
    "version": "0.3+26.3-port",
    "name": "Still Life (26.3 port)",
    "description": "Jayzet's Still Life worldgen, ported to Minecraft 26.3. Requires Lithosphere.",
    "authors": ["Jayzet"],
    "contact": {"homepage": "https://modrinth.com/datapack/still-life"},
    "license": "LicenseRef-All-Rights-Reserved",
    "icon": "pack.png",
    "environment": "*",
    "depends": {
        "minecraft": "~26.3",
        "fabricloader": ">=0.16.0",
        "fabric-resource-loader-v0": "*",
        # Lithosphere's Fabric mod id. Depending on it also makes Fabric order
        # this mod's data after Lithosphere's, so Still Life's overrides win.
        "mr_lithosphere": ">=1.9",
    },
}


def files_under(root):
    out = []
    for dp, dns, fs in os.walk(root):
        dns.sort()
        for f in fs:
            p = os.path.join(dp, f)
            out.append((os.path.relpath(p, root).replace(os.sep, "/"), p))
    return sorted(out)


def write_zip(dest, entries, epoch):
    stamp = time.gmtime(max(epoch, 315532800))[:6]  # zip can't go below 1980
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    tmp = dest + ".tmp"
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for name, data in sorted(entries, key=lambda e: e[0]):
            zi = zipfile.ZipInfo(name, date_time=stamp)
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = 0o644 << 16
            zi.create_system = 3
            z.writestr(zi, data, compresslevel=9)
    os.replace(tmp, dest)
    h = hashlib.sha256(open(dest, "rb").read()).hexdigest()
    print("%s  %s" % (h, dest))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pack", default="datapack")
    ap.add_argument("--dist", default="dist")
    a = ap.parse_args()
    epoch = int(os.environ.get("SOURCE_DATE_EPOCH", "1767225600"))

    entries = []
    for rel, p in files_under(a.pack):
        with open(p, "rb") as f:
            entries.append((rel, f.read()))
    write_zip(os.path.join(a.dist, "StillLife-26.3-port.zip"), entries, epoch)

    mod = json.dumps(MOD_JSON, indent=2).encode() + b"\n"
    write_zip(os.path.join(a.dist, "still-life-26.3-port.jar"), entries + [("fabric.mod.json", mod)], epoch)


if __name__ == "__main__":
    main()
