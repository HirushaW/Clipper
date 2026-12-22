#!/usr/bin/env bash
# Keep the autopilot ledger on its own branch so every scheduled run sees what earlier runs did.
#   scripts/state.sh pull   -> ./autopilot_state (creates the branch the first time)
#   scripts/state.sh push   -> commit and push any change
set -euo pipefail
URL="https://x-access-token:${GITHUB_TOKEN}@github.com/${GITHUB_REPOSITORY}.git"
BRANCH=autopilot-state
case "${1:-}" in
  pull)
    rm -rf autopilot_state
    if git ls-remote --exit-code --heads "$URL" "$BRANCH" >/dev/null 2>&1; then
      git clone --quiet --depth 1 --branch "$BRANCH" "$URL" autopilot_state
    else
      mkdir autopilot_state && git -C autopilot_state init --quiet -b "$BRANCH" && git -C autopilot_state remote add origin "$URL"
    fi
    git -C autopilot_state config user.name "clutchclipz-autopilot"
    git -C autopilot_state config user.email "autopilot@users.noreply.github.com"
    ;;
  push)
    cd autopilot_state
    git add -A
    git diff --cached --quiet && { echo "ledger unchanged"; exit 0; }
    git commit --quiet -m "autopilot: update ledger $(date -u +%FT%TZ)"
    for i in 1 2 3; do
      git push --quiet origin "$BRANCH" && exit 0
      git pull --quiet --rebase origin "$BRANCH" || true
    done
    echo "could not push ledger" >&2; exit 1
    ;;
  *) echo "usage: $0 pull|push" >&2; exit 2 ;;
esac
