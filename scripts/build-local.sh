#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

layout_only=false
for argument in "$@"; do
  if [[ "$argument" == "--layout-only" ]]; then
    layout_only=true
    break
  fi
done

if [[ "$layout_only" == true ]]; then
  command -v python3 >/dev/null 2>&1 || {
    printf 'error: Python 3.11+ is required for layout-only packaging\n' >&2
    exit 127
  }
  exec python3 scripts/build_local.py "$@"
fi

sync_dev
uv run --locked python scripts/build_local.py "$@"
