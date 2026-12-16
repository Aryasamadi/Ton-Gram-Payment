#!/usr/bin/env bash
# Update to a new release: backup first, then rebuild and restart (migrations run automatically).
# shellcheck source=lib.sh
source "$(dirname "$0")/lib.sh"
need_env
"$(dirname "$0")/backup.sh"
if git rev-parse --is-inside-work-tree >/dev/null 2>&1; then
  # A failed pull (local changes, diverged history, no network) must stop the update instead of silently
  # rebuilding the old code and reporting success.
  git pull --ff-only || die "git pull failed; resolve it (git status) and run ./scripts/update.sh again"
else
  log "not a git checkout; copy the new release files into this folder before running this script"
fi
"${DC[@]}" build
"$(dirname "$0")/start.sh"
