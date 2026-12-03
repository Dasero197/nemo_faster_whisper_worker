#!/usr/bin/env bash
set -euo pipefail

WORKER_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$WORKER_ROOT"

require_uv() {
  if ! command -v uv >/dev/null 2>&1; then
    echo "error: uv is required for worker development; install uv first" >&2
    exit 127
  fi
}

require_lock() {
  if [[ ! -s uv.lock ]]; then
    echo "error: uv.lock is missing; run ./scripts/setup-dev.sh to resolve and create it" >&2
    exit 2
  fi
}

sync_dev() {
  require_uv
  require_lock
  uv sync --locked --group dev
}
