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
# (Re)start the flagsmith service with the given compose files and wait until it answers.
flagsmith() {
  local args=(); for f in "$@"; do args+=(-f "$f"); done
  docker compose -p driftsmith "${args[@]}" up -d --no-deps flagsmith >/dev/null 2>&1
  for _ in $(seq 1 60); do curl -sf http://localhost:8000/health/liveness/ >/dev/null && return; sleep 2; done
  echo "flagsmith did not come back"; return 1
}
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

  note "6. Flagsmith caches the environment document (CACHE_ENVIRONMENT_DOCUMENT_SECONDS=60)"
  trap 'flagsmith demo/docker-compose.yml' EXIT  # always back to the normal settings
  flagsmith demo/docker-compose.yml demo/docker-compose.cache.yml
  echo "# a colleague edits production after plan; the cached document still shows the old value"
  $PY demo/seed.py | head -1
  ds plan staging production "${opts[@]}" -o "$tmp/plan.json"
  $PY demo/admin.py set-value production checkout_button_text "Colleague edit"
  ds apply "$tmp/plan.json" --yes
  $PY demo/admin.py get-value production checkout_button_text
  echo "# no edit: apply writes, verifies past the cache, and says the document lags"
  $PY demo/seed.py | head -1
  ds plan staging production "${opts[@]}" -o "$tmp/plan.json"
  ds apply "$tmp/plan.json" --yes
} 2>&1 | sed "s|$tmp|<tmp>|g" > "$OUT"

rm -rf "$tmp"
echo "wrote $OUT"
