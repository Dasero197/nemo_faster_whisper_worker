#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"
sync_dev
uv run --locked python scripts/build_local.py "$@"
