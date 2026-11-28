#!/usr/bin/env bash
# Fails unless docs/evidence/live-run.txt shows every result docs/04-evaluation.md claims.
# CI runs it right after demo/evidence.sh.   bash demo/check-evidence.sh [FILE]
set -euo pipefail
f=${1:-docs/evidence/live-run.txt}
fail=0
has()   { if grep -qF -- "$2" "$f"; then echo "ok    $1"; else echo "FAIL  $1: missing '$2'"; fail=1; fi; }
like()  { if grep -qE -- "$2" "$f"; then echo "ok    $1"; else echo "FAIL  $1: nothing like '$2'"; fail=1; fi; }
times() { local n; n=$(grep -cF -- "$2" "$f" || true)
          if [ "$n" -eq "$3" ]; then echo "ok    $1 ($n)"; else echo "FAIL  $1: '$2' $n times, expected $3"; fail=1; fi; }

has   "§1 diff finds the 6 planted drifts, 1 ignored"   "6 differences (1 ignored)"
has   "§2 a plan gone stale is refused"                 "REFUSED: target 'production' changed since this plan was made"
times "§3-5, §6 applies verified by re-reading"         "VERIFIED: production now matches the plan" 4
times "§3, §5 no drift left after apply"                "No drift (1 ignored)" 2
like  "§4 rollback brings back the dashboard edit"      'checkout_button_text +value +changed +"Pay now" +"Buy today"'
times "§5 v2: one new version per planned feature"      "2 version(s)" 5
times "§5 v2: the unplanned feature keeps its version"  "api_base_url           1 version(s)" 2
has   "§6 a cached document is caught and refused"      "doesn't match its live feature states (checkout_button_text)"
has   "§6 the colleague's edit survives"                "checkout_button_text = 'Colleague edit' (live)"
has   "§6 verify reads past the cache"                  "note: the environment document still shows the old state"
times "nothing failed or mismatched"                    "MISMATCH" 0
exit $fail
