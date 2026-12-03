#!/usr/bin/env bash
set -euo pipefail

WORKER_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$WORKER_ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "error: uv is required; see https://docs.astral.sh/uv/getting-started/installation/" >&2
  exit 127
fi

if [[ ! -s uv.lock ]]; then
  echo "No uv.lock found; resolving dependencies and creating the lockfile..."
  uv lock
fi

uv sync --locked --group dev
printf '\nDevelopment environment ready. Run ./scripts/test.sh or ./scripts/check.sh.\n'
