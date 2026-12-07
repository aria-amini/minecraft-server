#!/usr/bin/env bash
# Regenerate datapack/ from upstream/still-life-0.3 and build dist/.
#   tools/port.sh             mechanical conversion + Lithosphere rebase + checks + build
#   tools/port.sh --mechanical  only the format conversion (no rebase, no build)
set -euo pipefail
cd "$(dirname "$0")/.."
R=build/refs
[[ -f "$R/reports/registries.json" ]] || tools/fetch_refs.sh

python3 -I tools/test_spread.py
python3 -I tools/migrate.py --src upstream/still-life-0.3 --old "$R/mc1218" --new "$R/mc263" --out datapack
[[ "${1:-}" == "--mechanical" ]] && exit 0
python3 -I tools/rebase.py --src upstream/still-life-0.3 --litho17 "$R/l17" --litho19 "$R/l19" --out datapack
python3 -I tools/contain.py datapack
python3 -I tools/check_refs.py datapack "$R/mc263" "$R/reports" "$R/l19" "$R/l19/overlay_26.3"
python3 -I tools/build.py
