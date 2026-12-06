#!/usr/bin/env bash
set -Eeuo pipefail

WORKER_ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"

fail() {
  printf 'error: %s\n' "$*" >&2
  exit 1
}

usage() {
  cat <<'EOF'
Usage: scripts/install-from-source.sh

Installs this worker checkout into Nemo's private faster-whisper runtime
directory, using uv.lock. Nemo will discover it without a PATH override.
EOF
}

case "${1:-}" in
  "")
    ;;
  -h|--help)
    usage
    exit 0
    ;;
  *)
    usage >&2
    fail "unknown argument: $1"
    ;;
esac

[[ "$(uname -s)" == "Linux" ]] || fail "this installer currently supports Linux only"
command -v uv >/dev/null 2>&1 || fail "uv is required; install it before running this script"
[[ -f "$WORKER_ROOT/pyproject.toml" ]] || fail "worker pyproject.toml is missing"
[[ -s "$WORKER_ROOT/uv.lock" ]] || fail "uv.lock is missing; run scripts/setup-dev.sh first"

if [[ -n "${XDG_DATA_HOME:-}" ]]; then
  [[ "$XDG_DATA_HOME" == /* ]] || fail "XDG_DATA_HOME must be an absolute path"
  NEMO_DATA_DIR="$XDG_DATA_HOME/nemo"
else
  [[ -n "${HOME:-}" && "$HOME" == /* ]] || fail "HOME must be an absolute path"
  NEMO_DATA_DIR="$HOME/.local/share/nemo"
fi

INSTALL_DIR="$NEMO_DATA_DIR/runtime/asr/faster-whisper/current"
INSTALL_MARKER="$INSTALL_DIR/.nemo-worker-source-install"
WORKER_BIN="$INSTALL_DIR/bin/nemo-faster-whisper-worker"
unset VIRTUAL_ENV

if [[ -e "$INSTALL_DIR" || -L "$INSTALL_DIR" ]]; then
  [[ -d "$INSTALL_DIR" && ! -L "$INSTALL_DIR" ]] \
    || fail "refusing to replace non-directory or symbolic-link runtime: $INSTALL_DIR"
  [[ -f "$INSTALL_MARKER" && ! -L "$INSTALL_MARKER" ]] \
    || fail "runtime already exists and is not managed by this source installer: $INSTALL_DIR"
  if [[ ! -x "$INSTALL_DIR/bin/python" && ! -x "$INSTALL_DIR/bin/python3" ]]; then
    uv venv --python 3.13 --clear --force "$INSTALL_DIR"
  fi
else
  mkdir -p -- "$(dirname -- "$INSTALL_DIR")"
  uv venv --python 3.13 "$INSTALL_DIR"
fi
if [[ ! -f "$INSTALL_MARKER" ]]; then
  printf 'Managed by nemo-faster-whisper-worker/scripts/install-from-source.sh\n' > "$INSTALL_MARKER"
fi

printf 'Installing worker source into Nemo runtime: %s\n' "$INSTALL_DIR"
# The worker is installed from a local source tree. Its package version can
# remain unchanged while its source code changes, so force uv to rebuild and
# reinstall this project on every source installation.
UV_PROJECT_ENVIRONMENT="$INSTALL_DIR" \
  uv sync --project "$WORKER_ROOT" --locked --no-dev --no-editable \
    --reinstall-package nemo-faster-whisper-worker

[[ -f "$WORKER_BIN" && -x "$WORKER_BIN" && ! -L "$WORKER_BIN" ]] \
  || fail "uv did not create an executable worker at $WORKER_BIN"
"$WORKER_BIN" --version
"$WORKER_BIN" --capabilities --json >/dev/null \
  || fail "worker capabilities check failed"
DIAGNOSTICS_JSON="$("$WORKER_BIN" --diagnostics --json)" \
  || fail "worker diagnostics failed"
RUNTIME_PYTHON="$INSTALL_DIR/bin/python"
if [[ ! -x "$RUNTIME_PYTHON" ]]; then
  RUNTIME_PYTHON="$INSTALL_DIR/bin/python3"
fi
[[ -x "$RUNTIME_PYTHON" ]] || fail "runtime Python executable is missing"
if ! printf '%s\n' "$DIAGNOSTICS_JSON" | "$RUNTIME_PYTHON" -c '
import json
import sys

try:
    report = json.load(sys.stdin)
except (json.JSONDecodeError, TypeError) as exc:
    print(f"invalid worker diagnostics JSON: {type(exc).__name__}", file=sys.stderr)
    raise SystemExit(1)

expected_modules = ("faster_whisper", "ctranslate2", "av", "orjson", "pydantic")
imports = report.get("imports")
if report.get("ok") is not True or not isinstance(imports, dict):
    print("worker diagnostics report an unhealthy runtime", file=sys.stderr)
    raise SystemExit(1)

failed = [
    name for name in expected_modules
    if not isinstance(imports.get(name), dict)
    or imports[name].get("ok") is not True
]
if failed:
    print("worker diagnostics are missing healthy Python imports: " + ", ".join(failed), file=sys.stderr)
    raise SystemExit(1)
' ; then
  fail "worker diagnostics do not satisfy the import-name contract expected by Nemo"
fi

printf 'Worker source installed and validated. Nemo will discover it at %s\n' "$WORKER_BIN"
