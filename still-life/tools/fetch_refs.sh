#!/usr/bin/env bash
# Download and extract the reference data the port is built from into
# build/refs/ (git-ignored):
#   mc1218/, mc263/   data/ from the vanilla 1.21.8 and 26.3 client jars
#   reports/          26.3 server data-generator reports (blocks, registries)
#   l17/, l19/        Lithosphere 1.7 (MC 1.21.6-8) and 1.9 (MC 26.3) jars, unzipped
#   mods/             26.3 Fabric test-server mods (Fabric API, Lithostitched, Lithosphere)
# Needs curl, unzip, python3 and docker (for the data generator).
set -euo pipefail
cd "$(dirname "$0")/.."
R=build/refs
mkdir -p "$R"
UA="still-life-port/1.0 (local build script)"

fetch() { [[ -s "$2" ]] || curl -fsSL -A "$UA" -o "$2" "$1"; }

fetch https://piston-meta.mojang.com/mc/game/version_manifest_v2.json "$R/manifest.json"
for v in 1.21.8 26.3; do
  url=$(python3 -I -c 'import json,sys; print([x["url"] for x in json.load(open(sys.argv[1]))["versions"] if x["id"] == sys.argv[2]][0])' "$R/manifest.json" "$v")
  fetch "$url" "$R/$v.json"
  for side in client server; do
    jar=$(python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1]))["downloads"][sys.argv[2]]["url"])' "$R/$v.json" "$side")
    fetch "$jar" "$R/$side-$v.jar"
  done
done
for v in 1.21.8 26.3; do
  d="$R/mc${v//./}"
  [[ -d "$d/data" ]] || (mkdir -p "$d" && unzip -qo "$R/client-$v.jar" 'data/*' version.json -d "$d")
done

if [[ ! -f "$R/reports/registries.json" ]]; then
  mkdir -p "$R/gen" && cp "$R/server-26.3.jar" "$R/gen/server.jar"
  docker run --rm --name stilllife-port-reports -m 3g --user "$(id -u):$(id -g)" \
    -v "$PWD/$R/gen:/w" -w /w --entrypoint java itzg/minecraft-server:2026.11.1-java25 \
    -Xmx2g -DbundlerMainClass=net.minecraft.data.Main -jar server.jar --reports --output /w/out >/dev/null
  mkdir -p "$R/reports" && cp "$R/gen/out/reports/"*.json "$R/reports/"
fi

# Lithosphere: 1.7 (what Still Life 0.3 was built against) and 1.9 (26.3).
fetch https://cdn.modrinth.com/data/iv9jp2k9/versions/4iufoixX/lithosphere-1.7.jar "$R/lithosphere-1.7.jar"
fetch https://cdn.modrinth.com/data/iv9jp2k9/versions/U5WCfdKO/lithosphere-1.9.jar "$R/lithosphere-1.9.jar"
[[ -d "$R/l17/data" ]] || (mkdir -p "$R/l17" && unzip -qo "$R/lithosphere-1.7.jar" -d "$R/l17")
[[ -d "$R/l19/data" ]] || (mkdir -p "$R/l19" && unzip -qo "$R/lithosphere-1.9.jar" -d "$R/l19")

mkdir -p "$R/mods"
fetch "https://cdn.modrinth.com/data/P7dR8mSH/versions/nhe4QKNC/fabric-api-0.169.0%2B26.3.jar" "$R/mods/fabric-api.jar"
fetch "https://cdn.modrinth.com/data/XaDC71GB/versions/bP80o08Y/lithostitched-2.0.8-fabric-26.3.jar" "$R/mods/lithostitched.jar"
cp "$R/lithosphere-1.9.jar" "$R/mods/lithosphere.jar"
echo "refs ready in $R"
