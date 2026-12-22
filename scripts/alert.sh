#!/usr/bin/env bash
# Open (or comment on) a GitHub issue so the owner gets an email. Usage: alert.sh "<title>" "<body>"
set -euo pipefail
TITLE="$1"; BODY="$2"
N=$(gh issue list --state open --search "\"$TITLE\" in:title" --json number,title --jq ".[] | select(.title==\"$TITLE\") | .number" | head -1 || true)
RUN="${GITHUB_SERVER_URL:-https://github.com}/${GITHUB_REPOSITORY:-}/actions/runs/${GITHUB_RUN_ID:-}"
if [ -n "$N" ]; then
  gh issue comment "$N" --body "$BODY"$'\n\n'"Run: $RUN"
else
  gh issue create --title "$TITLE" --body "$BODY"$'\n\n'"Run: $RUN"
fi
