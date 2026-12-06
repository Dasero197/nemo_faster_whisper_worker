# Changelog

All notable changes to the Nemo faster-whisper worker are documented here.

## [0.1.0] - Unreleased

First public release candidate line for Nemo's private faster-whisper worker.

### Added

- Standalone external worker bundle dedicated to Nemo; the source repository is
  public for auditing, reproducible builds and release distribution.
- Versioned JSON request and JSONL lifecycle/progress protocol. Transcript text
  is written to a Whisper-compatible JSON result file, not streamed in events.
- Private CPython runtime and native dependency packaging for the four
  supported targets: Linux x86-64 (glibc), Windows x86-64, macOS Intel x86-64,
  and macOS Apple Silicon ARM64.
- Runtime diagnostics, compatibility preflight, bounded input handling,
  private rotating logs, and regression tests for native dependency boundaries.
- Cross-platform Rust launcher and Python/Rust quality gates.

### Fixed

- Compile `normalize_worker_exit_code` in production only on Windows, where it
  is used, while keeping its pure mapping logic testable on every host. Unix
  launchers replace themselves with CPython via `exec` and do not need to
  normalize a child process status.
- Align the Python package, Rust launcher and Cargo lock metadata at version
  `0.1.0`.

### Release qualification

This source change does not by itself certify release bundles. Before tagging,
regenerate and review `uv.lock` with `uv lock --upgrade`, run the full quality
