#!/usr/bin/env bash
# Walks the docs/09-demo.md shot list, pausing between shots so you can talk over each one.
# Needs: Flagsmith running (demo/docker-compose.yml), .env from demo/bootstrap.py.
# Usage: bash demo/record.sh
set -uo pipefail
cd "$(dirname "$0")/.."
ds() { .venv/bin/driftsmith "$@"; }
pause() { printf '\n\033[2m[%s - press Enter]\033[0m' "$1"; read -r; clear 2>/dev/null || true; }
opts=(--project Shop --config demo/.driftsmith.toml)

python3 demo/seed.py >/dev/null && { clear 2>/dev/null || true; }
pause "Shot 1: show the dashboard Compare page and issue #542"

printf '$ driftsmith diff staging production\n'; ds diff staging production "${opts[@]}" --show-ignored
pause "Shot 2: every difference, override order included"

printf '$ driftsmith plan -i staging production -o plan.json\n'; ds plan -i staging production "${opts[@]}" -o plan.json
pause "Shot 3: untick a row, press Enter, open plan.json. Next: EDIT PRODUCTION IN THE DASHBOARD (a flag you kept)"

printf '$ driftsmith apply plan.json\n'; ds apply plan.json --yes
pause "Shot 4: refused, because production changed after review (if not refused, the dashboard edit was missed)"

printf '$ driftsmith plan staging production -o plan.json && driftsmith apply plan.json\n'
ds plan staging production "${opts[@]}" -o plan.json >/dev/null && ds apply plan.json --yes
pause "Shot 5: VERIFIED by re-reading production. Show the dashboard matches"

printf '$ driftsmith diff staging production\n'; ds diff staging production "${opts[@]}"
printf '\nShot 6: show the GitHub Actions run (job summary). Shot 7: README and install line.\n'
rm -f plan.json
