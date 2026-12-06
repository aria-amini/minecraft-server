#!/usr/bin/env bash
# Boot a headless 26.3 Fabric server with Lithosphere + the port, run a set of
# console commands over RCON, save the full log, and remove the container.
#
# Usage: tools/validate.sh datapack|jar <artifact> <mods dir> [workdir]
#   datapack: <artifact> (zip) goes into world/datapacks/
#   jar:      <artifact> (mod jar) goes into mods/
#   <mods dir> holds fabric-api, lithostitched and lithosphere jars for 26.3.
#
# Outputs <workdir>/server.log and <workdir>/commands.log, then prints a summary.
# The container binds no ports; only `docker exec rcon-cli` talks to it.
set -euo pipefail

MODE=${1:?datapack|jar}
ART=$(realpath "${2:?artifact}")
MODS=$(realpath "${3:?mods dir}")
WORK=$(realpath -m "${4:-build/server-$MODE}")
NAME=${CONTAINER_NAME:-stilllife-port-test}
IMAGE=${IMAGE:-itzg/minecraft-server:2026.11.1-java25}
SEED=${SEED:-20261206}
HERE=$(dirname "$(realpath "$0")")

# One run at a time (the VM is memory-limited and the container name is fixed).
exec 9>"${TMPDIR:-/tmp}/stilllife-port-validate.lock"
flock -n 9 || { echo "another validate.sh run is active" >&2; exit 75; }

docker rm -f "$NAME" >/dev/null 2>&1 || true
rm -rf "$WORK"
mkdir -p "$WORK/data/mods" "$WORK/data/world/datapacks"
cp "$MODS"/*.jar "$WORK/data/mods/"
case "$MODE" in
  datapack) cp "$ART" "$WORK/data/world/datapacks/" ;;
  jar) cp "$ART" "$WORK/data/mods/" ;;
  *) echo "mode must be datapack or jar" >&2; exit 2 ;;
esac

CID=
cleanup() {
  [[ -n "$CID" ]] || return 0
  docker logs "$CID" >"$WORK/server.log" 2>&1 || true
  docker rm -f "$CID" >/dev/null 2>&1 || true
  CID=
}
trap cleanup EXIT

CID=$(docker run -d --name "$NAME" -m 3584m \
  -e EULA=TRUE -e TYPE=FABRIC -e VERSION=26.3 -e MEMORY=3G \
  -e UID="$(id -u)" -e GID="$(id -g)" \
  -e ONLINE_MODE=FALSE -e SEED="$SEED" -e RCON_PASSWORD=stilllife-local \
  -e VIEW_DISTANCE=4 -e SIMULATION_DISTANCE=4 -e MAX_TICK_TIME=-1 \
  -v "$WORK/data:/data" "$IMAGE")

echo "waiting for server start..."
for _ in $(seq 1 180); do
  if docker logs "$CID" 2>&1 | grep 'Done (' >/dev/null; then break; fi
  if [[ "$(docker inspect -f '{{.State.Running}}' "$CID" 2>/dev/null)" != true ]]; then echo "container exited" >&2; exit 1; fi
  sleep 5
done
docker logs "$CID" 2>&1 | grep 'Done (' >/dev/null || { echo "server did not start" >&2; exit 1; }

: >"$WORK/commands.log"
# All command files are piped through one rcon-cli session (much faster than
# one docker exec per command). Lines starting with # are skipped.
IFS=: read -r -a CMDFILES <<<"${COMMANDS:-$HERE/validate-commands.txt}"
for f in "${CMDFILES[@]}"; do
  grep -v -e '^#' -e '^[[:space:]]*$' "$f" | tee -a "$WORK/commands.sent" |
    docker exec -i "$CID" rcon-cli >>"$WORK/commands.log" 2>&1 || true
done
# Let force-loaded chunks finish generating before stopping.
sleep "${SETTLE:-90}"
docker exec "$CID" rcon-cli "save-all flush" >/dev/null 2>&1 || true
sleep 5
docker exec "$CID" rcon-cli stop >/dev/null 2>&1 || true
sleep 10
cleanup
trap - EXIT

echo "== datapacks"; grep -E 'data pack|datapack' "$WORK/server.log" | tail -3 || true
echo "== log summary"; python3 -I "$HERE/summarize_log.py" "$WORK/server.log"
echo "== commands"; cat "$WORK/commands.log"
