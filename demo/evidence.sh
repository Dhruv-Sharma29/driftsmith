#!/usr/bin/env bash
# Regenerates docs/evidence/live-run.txt: the whole story against the local self-hosted
# instance, unedited. Needs Flagsmith running (demo/docker-compose.yml) and .env from
# demo/bootstrap.py. Each run seeds fresh orgs, so it never touches earlier data.
set -euo pipefail
cd "$(dirname "$0")/.."
DS=.venv/bin/driftsmith PY=.venv/bin/python
OUT=docs/evidence/live-run.txt
tmp=$(mktemp -d)
opts=(--project Shop --config demo/.driftsmith.toml)
mkdir -p docs/evidence

note() { printf '\n## %s\n' "$*"; }
ds()   { printf '\n$ driftsmith %s\n' "$*"; set +e; $DS "$@" 2>&1; echo "[exit $?]"; set -e; }

{
  echo "# driftsmith live run, $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "# Flagsmith: $(grep -m1 -o 'flagsmith/flagsmith:[0-9.]*' demo/docker-compose.yml) (self-hosted, demo/docker-compose.yml)"
  echo "# Regenerate: bash demo/evidence.sh"

  note "1. Unversioned (v1) production: seed drift, diff"
  $PY demo/seed.py | head -1
  ds diff staging production "${opts[@]}" --show-ignored

  note "2. Plan, then someone edits production before apply -> stale plan refused"
  ds plan staging production "${opts[@]}" -o "$tmp/plan.json"
  $PY demo/admin.py set-value production checkout_button_text "Buy today"
  ds apply "$tmp/plan.json" --yes

  note "3. Re-plan and apply -> verified by re-reading production"
  ds plan staging production "${opts[@]}" -o "$tmp/plan.json"
  ds apply "$tmp/plan.json" --yes
  ds diff staging production "${opts[@]}"

  note "4. Roll back from the backup apply took"
  backup=$(ls -t .driftsmith/backups/production-*.json | head -1)
  ds plan production --from-snapshot "$backup" "${opts[@]}" -o "$tmp/rollback.json"
  ds apply "$tmp/rollback.json" --yes
  ds diff staging production "${opts[@]}"

  note "5. Versioned (v2) production: one published version per planned feature"
  $PY demo/seed.py | head -1
  $PY demo/admin.py enable-v2 production
  $PY demo/admin.py versions production
  ds plan staging production "${opts[@]}" -o "$tmp/plan.json"
  ds apply "$tmp/plan.json" --yes
  ds diff staging production "${opts[@]}"
  $PY demo/admin.py versions production
} 2>&1 | sed "s|$tmp|<tmp>|g" > "$OUT"

rm -rf "$tmp"
echo "wrote $OUT"
