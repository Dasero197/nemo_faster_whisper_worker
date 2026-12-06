#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
DOWNLOADS_DIR="${XDG_DOWNLOAD_DIR:-}"

if [[ -z "$DOWNLOADS_DIR" ]] && command -v xdg-user-dir >/dev/null 2>&1; then
    DOWNLOADS_DIR="$(xdg-user-dir DOWNLOAD)"
fi
DOWNLOADS_DIR="${DOWNLOADS_DIR:-$HOME/Downloads}"

mkdir -p -- "$DOWNLOADS_DIR"
DOWNLOADS_DIR="$(cd -- "$DOWNLOADS_DIR" && pwd)"
archive_name="nemo-faster-whisper-worker_$(date +%Y%m%d_%H%M%S).tar.gz"
archive_path="$DOWNLOADS_DIR/$archive_name"
file_list="$(mktemp)"
trap 'rm -f -- "$file_list"' EXIT

cd "$ROOT_DIR"
git ls-files --cached --others --exclude-standard -z > "$file_list"

files=()
while IFS= read -r -d '' path; do
    [[ -f "$path" ]] || continue

    case "$path" in
        .venv/*|*/.venv/*|__pycache__/*|*/__pycache__/*|\
        .pytest_cache/*|*/.pytest_cache/*|.ruff_cache/*|*/.ruff_cache/*|\
        .mypy_cache/*|*/.mypy_cache/*|.tox/*|*/.tox/*|.nox/*|*/.nox/*|\
        node_modules/*|*/node_modules/*|build/*|*/build/*|dist/*|*/dist/*|\
        target/*|*/target/*|tmp/*|*/tmp/*|temp/*|*/temp/*|\
        *.pyc|*.pyo|*.tmp|*.temp|*.swp|*~|.DS_Store|*/.DS_Store|\
        nemo-faster-whisper-worker_*.tar.gz|*/nemo-faster-whisper-worker_*.tar.gz)
            continue
            ;;
    esac

    files+=("$path")
done < "$file_list"

if ((${#files[@]} == 0)); then
    printf 'Aucun fichier de dépôt à archiver.\n' >&2
    exit 1
fi

tar -czf "$archive_path" -- "${files[@]}"
printf 'Archive créée : %s (%d fichiers)\n' "$archive_path" "${#files[@]}"
