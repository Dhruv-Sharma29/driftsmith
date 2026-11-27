#!/usr/bin/env bash
# Posts or updates driftsmith's PR comment. Called by action.yml; needs GH_TOKEN, PR, REPO, DRIFT.
#   bash .github/pr-comment.sh REPORT.md
set -euo pipefail
MARK="<!-- driftsmith -->"
body="$MARK"$'\n'"$(cat "$1")"
id=$(gh api "repos/$REPO/issues/$PR/comments" --paginate \
       --jq ".[] | select(.user.login == \"github-actions[bot]\" and (.body | startswith(\"$MARK\"))) | .id" | tail -n1)
if [ -n "$id" ]; then
  gh api -X PATCH "repos/$REPO/issues/comments/$id" -f body="$body" >/dev/null && echo "updated comment $id"
elif [ "$DRIFT" = "true" ]; then
  gh api "repos/$REPO/issues/$PR/comments" -f body="$body" >/dev/null && echo "posted comment"
else
  echo "no drift and no earlier comment; nothing to post"
fi
