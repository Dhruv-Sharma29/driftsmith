#!/usr/bin/env bash
# Regenerates the README images in docs/img/ from REAL driftsmith output on the local
# self-hosted instance. Needs Flagsmith running, .env from demo/bootstrap.py, and `expect`
# (for the interactive screen). Runs in a temp dir holding only .env and the ignore rules, so
# commands read as a user would type them; an org key sees one project, so no --project.
set -euo pipefail
cd "$(dirname "$0")/.."
REPO=$PWD DS=$PWD/.venv/bin/driftsmith PY=$PWD/.venv/bin/python
IMG=docs/img W=$(mktemp -d) T=$(mktemp -d)
trap 'rm -rf "${W:?}" "${T:?}"' EXIT
mkdir -p "$IMG"

$PY demo/seed.py >/dev/null
cp .env "$W/.env"; cp demo/.driftsmith.toml "$W/.driftsmith.toml"
clean() { tr -d '\r' | sed 's/\x1b\[[0-9;]*[A-Za-z]//g'; }
show()  { printf '$ driftsmith %s\n' "$*"; (cd "$W" && "$DS" "$@" 2>&1) || true; }

# 1. diff
show diff staging production --show-ignored > "$T/diff.txt"

# 2. plan -i: untick rows 2 and 5, press Enter (driven by expect in a real terminal)
(cd "$W" && expect -c "
  set timeout 30
  log_user 1
  spawn $DS plan -i staging production -o plan.json
  expect \"q = quit: \"; send \"2 5\r\"
  expect \"q = quit: \"; send \"\r\"
  expect eof") | clean > "$T/raw-i.txt"
{
  echo '$ driftsmith plan -i staging production -o plan.json'
  echo '  …   (all 5 rows start ticked; typed: 2 5)'
  awk '/^ *1 \[/{n++} n==2' "$T/raw-i.txt" | awk '/selected\./{print; exit} {print}'
  echo 'Toggle numbers (e.g. 2 4), a = all, n = none, Enter = write plan, q = quit: ⏎'
  grep '^plan:' "$T/raw-i.txt"
} > "$T/interactive.txt"

# 3. stale plan refused (production edited after the plan was made)
(cd "$W" && "$DS" plan staging production -o plan.json >/dev/null)
$PY demo/admin.py set-value production checkout_button_text "Buy today" >/dev/null
{ echo '# (someone edits production in the dashboard after the plan was reviewed)'; show apply plan.json --yes; } > "$T/refused.txt"

# 4. re-plan, apply, verify
(cd "$W" && "$DS" plan staging production -o plan.json >/dev/null)
{ show apply plan.json --yes; echo; show diff staging production; } > "$T/verified.txt"

for n in diff:"driftsmith diff" interactive:"driftsmith plan -i" refused:"driftsmith apply — stale plan" verified:"driftsmith apply — verified"; do
  $PY demo/term2svg.py "$T/${n%%:*}.txt" "$IMG/${n%%:*}.svg" --title "${n#*:}"
done
ls -1 "$IMG"
